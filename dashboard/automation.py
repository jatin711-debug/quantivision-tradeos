"""Local simulation controls and per-symbol decision telemetry. No broker routes."""
from __future__ import annotations

from collections import deque
from dataclasses import replace
import json
import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from dashboard.database import Database
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.live.paper import PaperExecutionLedger
from nautilus_engine.strategies.adaptive_regime_strategy import AdaptiveRegimeConfig, evaluate_adaptive
from nautilus_engine.strategies.base import SignalDecision

logger = logging.getLogger(__name__)
NATIVE_SECONDS = {"crypto": 60, "stocks": 300}
FILTERS = {"trend": ("trending_up", "trending_down"), "range": ("ranging",), "breakout": ("high_vol",)}
NS = 1_000_000_000


class AutomationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    market: Literal["crypto", "stocks"]
    enabled: StrictBool | None = None
    strategy: Literal["adaptive", "trend", "range", "breakout"] | None = None
    timeframe: Literal["1m", "5m", "15m"] | None = None
    risk_pct: float | None = Field(default=None, gt=0, le=1, strict=True)


class SignalWindow:
    """Fold contiguous native candles into UTC-aligned signal candles."""

    def __init__(self, native: int, interval: int):
        self.native = native
        self.interval = interval
        self.engine = StreamingFeatureEngine(warmup_bars=55)
        self.rows = []

    def push(self, ts: int, o: float, h: float, l: float, c: float, v: float) -> FeatureSnapshot | None:
        if ts % self.interval == 0:
            self.rows.clear()
        elif not self.rows or self.rows[-1][0] + self.native != ts:
            self.rows.clear()
            return None
        self.rows.append((ts, o, h, l, c, v))
        if len(self.rows) * self.native != self.interval:
            return None
        rows, self.rows = self.rows, []
        return self.engine.update_ohlcv(
            rows[0][1], max(r[2] for r in rows), min(r[3] for r in rows),
            c, sum(r[5] for r in rows), rows[0][0] * NS,
        )


class PaperAutomation:
    """Per-market settings, with one independent indicator stream per symbol."""

    def __init__(self, market: str, ledger: PaperExecutionLedger, db: Database):
        self.market = market
        self.ledger = ledger
        self.db = db
        self.native = NATIVE_SECONDS[market]
        self.interval = self.native
        self.strategy = "adaptive"
        self.windows: dict[str, SignalWindow] = {}
        self.latest: dict[str, dict] = {}
        self.history = deque(maxlen=24)
        self.key = f"paper.{market}.v1"
        self._saved = db.get_setting(self.key)
        if self._saved:
            try:
                saved = json.loads(self._saved)
                request = AutomationRequest(market=market, **saved["config"])
                self.validate(request)
                self._apply(request)
                ledger.kill_switch_active = bool(saved.get("halted"))
                ledger.kill_switch_reason = saved.get("halt_reason", "")
                ledger.cooldown_bars = saved.get("cooldowns", {})
                # The saved peak wins over one rebuilt from old trades: an operator
                # reset may have deliberately started a new, lower baseline.
                monitor = ledger.equity_monitor
                monitor.peak_equity = max(saved.get("peak_equity", 0), ledger.total_equity())
                if saved.get("day") == monitor.day:
                    monitor.day_start_equity = saved["day_start_equity"]
                if ledger.kill_switch_active:
                    ledger.auto_trade_enabled = False
            except (ValueError, TypeError, KeyError):
                ledger.auto_trade_enabled = False
                logger.exception("Invalid saved settings. Paused %s simulation", market)

    def config(self) -> dict:
        return {
            "enabled": self.ledger.auto_trade_enabled,
            "strategy": self.strategy,
            "timeframe": f"{self.interval // 60}m",
            "risk_pct": round(self.ledger.auto_risk_per_trade_pct * 100, 6),
        }

    def save(self) -> bool:
        ledger = self.ledger
        value = json.dumps({
            "config": self.config(), "halted": ledger.kill_switch_active,
            "halt_reason": ledger.kill_switch_reason, "cooldowns": ledger.cooldown_bars,
            "peak_equity": ledger.equity_monitor.peak_equity,
            "day_start_equity": ledger.equity_monitor.day_start_equity,
            "day": ledger.equity_monitor.day,
        })
        if value != self._saved:
            if not self.db.set_setting(self.key, value):
                ledger.auto_trade_enabled = False
                return False
            self._saved = value
        return True

    def validate(self, request: AutomationRequest) -> None:
        if request.market != self.market:
            raise ValueError("Wrong market for automation settings")
        if request.timeframe and int(request.timeframe[:-1]) * 60 < self.native:
            raise ValueError("Stock signals require 5m or 15m candles")
        if request.risk_pct is not None and request.risk_pct > self.ledger.risk.risk_per_trade_pct * 100:
            raise ValueError("Risk cannot exceed the configured paper limit")
        if request.enabled and self.ledger.kill_switch_active:
            raise ValueError("Reset the local kill switch before enabling entries")

    def _apply(self, request: AutomationRequest) -> None:
        if request.timeframe:
            self.interval = int(request.timeframe[:-1]) * 60
        if request.strategy:
            self.strategy = request.strategy
        if request.risk_pct is not None:
            self.ledger.auto_risk_per_trade_pct = request.risk_pct / 100
        if request.enabled is not None:
            self.ledger.auto_trade_enabled = request.enabled

    def configure(self, request: AutomationRequest, symbols: dict) -> None:
        self.validate(request)
        changing = any(v is not None for v in (request.timeframe, request.strategy, request.risk_pct))
        if changing and (self.ledger.auto_trade_enabled or request.enabled):
            raise ValueError("Pause automatic entries before editing settings")
        old_interval = self.interval
        self._apply(request)
        if self.interval != old_interval:
            self.windows.clear()
            if self.interval != self.native:
                for sym, state in symbols.items():
                    for bar in state.candles:
                        if bar["closed"]:
                            self.aggregate(sym, bar["timestamp"], bar["open"], bar["high"],
                                           bar["low"], bar["close"], bar["volume"])
        if changing:
            self.latest.clear()
        if changing or request.enabled is not None:
            for state in symbols.values():
                state.last_signal = {"direction": 0, "confidence": 0.0, "reason": "Settings updated"}
        if not self.save():
            raise ValueError("Settings could not be saved. Automatic entries paused")

    def aggregate(self, sym, ts, o, h, l, c, v) -> FeatureSnapshot | None:
        if self.interval == self.native:
            return None
        if sym not in self.windows:
            self.windows[sym] = SignalWindow(self.native, self.interval)
        return self.windows[sym].push(ts, o, h, l, c, v)

    def evaluate(self, snap: FeatureSnapshot, cfg: AdaptiveRegimeConfig, checks: dict) -> SignalDecision:
        if self.strategy in FILTERS:
            checks[f"{self.strategy.title()} regime"] = snap.regime.value in FILTERS[self.strategy]
            if not all(checks.values()):
                return SignalDecision(0, 0.0, 2.0, 3.0, reason=f"{self.strategy.title()} filter · {snap.regime.value}")
        decision = evaluate_adaptive(snap, cfg, checks)
        if not decision.direction:
            failed = [label for label, passed in checks.items() if not passed]
            if failed:
                return replace(decision, reason="Waiting for " + ", ".join(failed))
        return decision

    def event(self, sym: str, at: int, status: str, reason: str) -> None:
        self.history.appendleft({"symbol": sym, "at": at, "status": status, "reason": reason})

    def record(self, sym: str, at: int, result: dict, snap: FeatureSnapshot, checks: dict) -> None:
        status, reason = result["status"], result["reason"]
        if status == "entered":
            status = self.ledger.positions[sym].side.lower()
        self.latest[sym] = {
            "status": status, "reason": reason, "last_evaluation": at,
            "checks": checks, "regime": snap.regime.value,
        }
        if status not in ("paused", "halted", "holding", "closed", "warming"):
            self.event(sym, at, status, reason)

    def describe(self, sym: str, now: int) -> dict:
        ledger = self.ledger
        window = self.windows.get(sym)
        engine = window.engine if window else ledger.feature_engines.get(sym)
        count = engine.count if engine else 0
        warmup = engine.warmup_bars if engine else 55
        latest = self.latest.get(sym, {})
        close = ledger.last_snapshots.get(sym)
        end = close.ts_ns // NS + self.native if close else 0
        stale = not end or now - end > self.native + (75 if self.market == "stocks" else 10)
        due = (end // self.interval + 1) * self.interval
        cd = ledger.cooldown_bars.get(sym, 0)
        pos = ledger.positions.get(sym)
        status = latest.get("status", "waiting")
        reason = latest.get("reason", "Waiting for the next completed candle")
        if ledger.kill_switch_active:
            status, reason = "halted", ledger.kill_switch_reason
        elif not ledger.auto_trade_enabled:
            status, reason = "paused", "Automatic entries paused"
        elif not close:
            status, reason = "warming", "Waiting for market data"
        elif stale:
            status, reason = "stale", "No recent close · waiting for fresh data"
        elif pos:
            status, reason = pos.side.lower(), pos.reason or "Managing open position"
        elif cd:
            status, reason = "cooldown", f"Post-loss cooldown · {cd} native bars left"
        elif count < warmup:
            status, reason = "warming", f"Warming up · {count}/{warmup} closed bars"
        elif status in ("long", "short", "paused", "holding", "closed", "halted", "cooldown", "warming"):
            status, reason = "waiting", "Waiting for the next completed candle"
        return {
            **latest, "status": status, "reason": reason, "bars": count, "warmup": warmup,
            "cooldown": cd, "stale": stale,
            "next_evaluation": due if ledger.auto_trade_enabled and not stale and not pos and not cd else None,
        }
