"""
Local paper trading ledger for crypto and US equities.

Simulates fills with half-spread crossing and fees, tracks cash and exposure,
and enforces the same sizing, exit and circuit-breaker rules as the Nautilus
strategies (see `nautilus_engine.trading`). It has no broker connection.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

from nautilus_engine.config import (
    AssetClassType,
    CRYPTO_FUTURES_COSTS,
    ExecutionCostProfile,
    RiskGuardrailConfig,
    US_EQUITIES_COSTS,
)
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.timeframes import NANOS_PER_SECOND
from nautilus_engine.trading.costs import clears_costs, reward_bps, round_trip_cost_bps
from nautilus_engine.trading.exits import BracketState, ExitPolicy, ExitReason
from nautilus_engine.trading.risk import EquityMonitor, loss_cooldown_bars
from nautilus_engine.trading.signals import SignalDecision
from nautilus_engine.trading.sizing import entry_bracket, risk_sized_quantity

MAX_EQUITY_POINTS = 500


@dataclass
class PaperPosition:
    id: str
    symbol: str
    qty: float
    bracket: BracketState
    entry_time: str
    entry_fee: float
    unrealized_pnl: float = 0.0
    reason: str = ""
    source: str = "unknown"
    entry_bar_ns: int = 0

    @property
    def direction(self) -> int:
        return self.bracket.direction

    @property
    def side(self) -> str:
        return "LONG" if self.direction > 0 else "SHORT"

    @property
    def entry_price(self) -> float:
        return self.bracket.entry_price

    @property
    def stop_loss(self) -> float:
        return self.bracket.stop_price

    @property
    def take_profit(self) -> float:
        return self.bracket.target_price

    @property
    def bars_held(self) -> int:
        return self.bracket.bars_held

    def pnl_at(self, price: float) -> float:
        return (price - self.entry_price) * self.qty * self.direction

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "side": self.side,
            "entry_price": round(self.entry_price, 6),
            "size": round(self.qty, 6),
            "stop_loss": round(self.stop_loss, 6),
            "take_profit": round(self.take_profit, 6),
            "entry_time": self.entry_time,
            "unrealized_pnl": round(self.unrealized_pnl, 2),
            "trailing_active": self.bracket.trailing_active,
            "reason": self.reason,
            "source": self.source,
            "bars_held": self.bars_held,
        }


@dataclass
class PaperTrade:
    id: str
    symbol: str
    side: str
    entry_price: float
    exit_price: float
    qty: float
    gross_pnl: float
    fees: float
    net_pnl: float
    reason: str
    timestamp: str
    entry_time: str = ""
    entry_reason: str = ""
    source: str = "unknown"
    bars_held: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "side": self.side,
            "entry_price": round(self.entry_price, 6),
            "exit_price": round(self.exit_price, 6),
            "size": round(self.qty, 6),
            "gross_pnl": round(self.gross_pnl, 2),
            "fees": round(self.fees, 2),
            "pnl": round(self.net_pnl, 2),
            "reason": self.reason,
            "time": self.timestamp,
            "exit_time": self.timestamp,
            "entry_time": self.entry_time,
            "entry_reason": self.entry_reason,
            "source": self.source,
            "bars_held": self.bars_held,
        }


class PaperExecutionLedger:
    """
    One simulated account holding at most one net position per symbol.

    `on_bar` takes completed candles and may open positions. `on_quote` takes
    intrabar prices and can only protect positions that are already open.
    """

    def __init__(
        self,
        asset_class: AssetClassType,
        initial_capital: float = 100_000.0,
        risk: Optional[RiskGuardrailConfig] = None,
        costs: Optional[ExecutionCostProfile] = None,
        allow_shorting: bool = True,
        exit_policy: Optional[ExitPolicy] = None,
    ):
        self.asset_class = asset_class
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.risk = risk or RiskGuardrailConfig()
        self.exit_policy = exit_policy or ExitPolicy()
        self.equity_monitor = EquityMonitor(
            self.risk.max_drawdown_pct, self.risk.max_daily_loss_pct, equity=initial_capital,
        )
        self.equity_monitor.day = _utc_day()
        self.auto_risk_per_trade_pct = self.risk.risk_per_trade_pct
        self.costs = costs or (CRYPTO_FUTURES_COSTS if asset_class == AssetClassType.CRYPTO else US_EQUITIES_COSTS)
        self.round_trip_bps = round_trip_cost_bps(self.costs)
        self.allow_shorting = allow_shorting

        self.positions: Dict[str, PaperPosition] = {}   # 1 net position per symbol
        self.trades: List[PaperTrade] = []
        self.feature_engines: Dict[str, StreamingFeatureEngine] = {}
        self.last_snapshots: Dict[str, FeatureSnapshot] = {}
        self.last_prices: Dict[str, float] = {}
        self.equity_curve: List[Dict[str, Any]] = []

        self.total_fees: float = 0.0
        self.realized_pnl: float = 0.0
        self.consecutive_losses: int = 0
        self.cooldown_bars: Dict[str, int] = {}
        self.kill_switch_active: bool = False
        self.kill_switch_reason: str = ""
        self.auto_trade_enabled: bool = False
        self.last_quote_ns: Dict[str, int] = {}
        self.last_exit_ns: Dict[str, int] = {}
        self.last_block: Dict[str, str] = {}

    def get_engine(self, symbol: str) -> StreamingFeatureEngine:
        sym = symbol.upper()
        if sym not in self.feature_engines:
            self.feature_engines[sym] = StreamingFeatureEngine(warmup_bars=55)
        return self.feature_engines[sym]

    def total_unrealized_pnl(self) -> float:
        return sum(p.unrealized_pnl for p in self.positions.values())

    def total_equity(self) -> float:
        return self.cash + self.total_unrealized_pnl()

    def gross_exposure(self) -> float:
        return sum(p.qty * self.last_prices.get(p.symbol, p.entry_price) for p in self.positions.values())

    def drawdown_pct(self) -> float:
        return self.equity_monitor.drawdown(self.total_equity())

    def daily_pnl_pct(self) -> float:
        return -self.equity_monitor.daily_loss(self.total_equity())

    def trigger_kill_switch(self, reason: str = "Manual Kill Switch") -> List[PaperTrade]:
        self.kill_switch_active = True
        self.kill_switch_reason = reason
        self.auto_trade_enabled = False
        closed: List[PaperTrade] = []
        for sym in list(self.positions.keys()):
            px = self.last_prices.get(sym, self.positions[sym].entry_price)
            tr = self.close_position(sym, px, reason=f"KILL_SWITCH: {reason}")
            if tr is not None:
                closed.append(tr)
        return closed

    def reset_kill_switch(self) -> None:
        """Resume from the current equity. Losses are measured afresh from here."""
        self.equity_monitor.rebase(self.total_equity())
        self.kill_switch_active = False
        self.kill_switch_reason = ""
        self.auto_trade_enabled = False
        self.consecutive_losses = 0
        self.cooldown_bars.clear()

    def _fill_price(self, mid_price: float, side: str) -> float:
        """Apply realistic half-spread crossing (buy at ask, sell at bid)."""
        spread_mult = self.costs.half_spread_bps / 10_000.0
        return mid_price * (1.0 + spread_mult) if side == "BUY" else mid_price * (1.0 - spread_mult)

    def _check_risk_guardrails(self) -> None:
        breach = self.equity_monitor.update(self.total_equity(), _utc_day())
        if breach is not None and not self.kill_switch_active:
            self.trigger_kill_switch(breach.message)

    def on_quote(self, symbol: str, price: float, ts_ns: int) -> bool:
        """Mark positions and protect them intrabar without committing a candle.

        An exchange's cumulative high/low can predate a manual entry or a
        trailing stop. Use the current price here and the range on bar close.
        """
        sym = symbol.upper()
        last = self.last_snapshots.get(sym)
        if (last and ts_ns <= last.ts_ns) or ts_ns < self.last_quote_ns.get(sym, 0):
            return False
        self.last_quote_ns[sym] = ts_ns
        self.last_prices[sym] = price
        if sym in self.positions:
            atr = last.atr_14 if last else price * 0.001
            self._manage_open_position(sym, price, price, price, atr, completed=False)
            self._check_risk_guardrails()
        return True

    def on_bar(
        self,
        symbol: str,
        open_: float,
        high: float,
        low: float,
        close: float,
        volume: float,
        ts_ns: int,
        evaluate_fn: Optional[Callable[[FeatureSnapshot], SignalDecision]] = None,
        *,
        history_only: bool = False,
        signal_snapshot: Optional[FeatureSnapshot] = None,
    ) -> Dict[str, Any]:
        """Commit a completed candle exactly once. History only seeds indicators."""
        sym = symbol.upper()
        last = self.last_snapshots.get(sym)
        decision = SignalDecision(direction=0, confidence=0.0, stop_atr_mult=2.0, tp_atr_mult=3.0)
        if (last and ts_ns <= last.ts_ns) or ts_ns < self.last_quote_ns.get(sym, 0):
            return {"symbol": sym, "snapshot": last, "decision": decision, "ignored": True}

        snap = self.get_engine(sym).update_ohlcv(open_, high, low, close, volume, ts_ns)
        self.last_snapshots[sym] = snap
        self.last_prices[sym] = close
        self.last_quote_ns[sym] = ts_ns
        if history_only:
            return {"symbol": sym, "snapshot": snap, "decision": decision,
                    "equity": self.total_equity(), "status": "history"}

        pos = self.positions.get(sym)
        if pos:
            # The first partial candle of a manual entry can include prices
            # from before the fill. Do not apply those extremes retroactively.
            partial = ts_ns <= pos.entry_bar_ns
            self._manage_open_position(
                sym, close, close if partial else high, close if partial else low,
                snap.atr_14, completed=not partial,
            )
        self._check_risk_guardrails()

        # A loss starts a full cooldown *after* the exit candle. Keep ticking
        # on distinct native closes even when entries are paused.
        exited = self.last_exit_ns.get(sym) == ts_ns
        cd = self.cooldown_bars.get(sym, 0)
        if cd and not exited:
            self.cooldown_bars[sym] = cd - 1
        candidate = signal_snapshot or snap
        if self.kill_switch_active:
            status, reason = "halted", self.kill_switch_reason
        elif exited:
            status, reason = "closed", "Position closed on this candle"
        elif sym in self.positions:
            status, reason = "holding", "Managing open position"
        elif not self.auto_trade_enabled:
            status, reason = "paused", "Automatic entries paused"
        elif cd:
            status, reason = "cooldown", f"Post-loss cooldown · {cd - 1} bars left"
        elif evaluate_fn is None:
            status, reason = "waiting", "Waiting for a completed signal candle"
        elif not candidate.initialized:
            status, reason = "warming", "Warming up indicators"
        else:
            decision = evaluate_fn(candidate)
            if not decision.direction:
                status, reason = "waiting", decision.reason or "No setup"
            elif self.open_position(sym, decision, candidate, source="auto") is None:
                status, reason = "blocked", self.last_block[sym]
            else:
                status, reason = "entered", decision.reason

        eq = round(self.total_equity(), 2)
        ts_sec = int(ts_ns // NANOS_PER_SECOND) if ts_ns > 0 else int(datetime.now(timezone.utc).timestamp())
        self.equity_curve.append({"time": ts_sec, "equity": eq, "drawdown_pct": round(self.drawdown_pct() * 100.0, 3)})
        self.equity_curve = self.equity_curve[-MAX_EQUITY_POINTS:]

        return {
            "symbol": sym, "snapshot": snap, "decision": decision, "equity": eq,
            "status": status, "reason": reason,
        }

    def open_position(
        self,
        symbol: str,
        decision: SignalDecision,
        snap: FeatureSnapshot,
        *,
        source: str = "manual",
    ) -> Optional[PaperPosition]:
        sym = symbol.upper()
        self.last_block.pop(sym, None)
        if sym in self.positions or self.kill_switch_active:
            self.last_block[sym] = "Kill switch active" if self.kill_switch_active else "Position already open"
            return None
        if decision.direction == -1 and not self.allow_shorting:
            self.last_block[sym] = "Short entries disabled"
            return None

        eq = self.total_equity()
        if eq <= 0:
            self.last_block[sym] = "No available equity"
            return None

        # Gross exposure cap
        if self.gross_exposure() >= eq * self.risk.max_total_exposure_pct:
            self.last_block[sym] = "Gross exposure limit reached"
            return None

        bracket = entry_bracket(snap.atr_14, snap.close, decision.stop_atr_mult, decision.tp_atr_mult)
        min_ratio = self.risk.min_reward_to_cost_ratio
        if not clears_costs(bracket.target_distance, snap.close, self.round_trip_bps, min_ratio):
            self.last_block[sym] = (
                f"Target {reward_bps(bracket.target_distance, snap.close):.1f} bps below cost threshold "
                f"{self.round_trip_bps * min_ratio:.1f} bps"
            )
            return None

        qty = risk_sized_quantity(
            equity=eq,
            price=snap.close,
            stop_distance=bracket.stop_distance,
            risk_pct=self.auto_risk_per_trade_pct if source == "auto" else self.risk.risk_per_trade_pct,
            size_scale=decision.size_scale,
            max_notional=min(
                eq * self.risk.max_position_notional_pct,
                eq * self.risk.max_total_exposure_pct - self.gross_exposure(),
            ),
        )
        if self.asset_class == AssetClassType.EQUITIES:
            qty = float(int(qty))
        if qty <= 0:
            self.last_block[sym] = "Size below one tradable unit"
            return None

        fill_px = self._fill_price(snap.close, "BUY" if decision.direction == 1 else "SELL")
        entry_fee = fill_px * qty * self.costs.taker_fee
        self.cash -= entry_fee
        self.total_fees += entry_fee

        pos = PaperPosition(
            id=f"{sym}-{uuid4().hex}",
            symbol=sym,
            qty=qty,
            bracket=BracketState.open(decision.direction, fill_px, bracket),
            entry_time=datetime.now(timezone.utc).isoformat(),
            entry_fee=entry_fee,
            reason=decision.reason,
            source=source,
            entry_bar_ns=self.last_quote_ns.get(sym, snap.ts_ns),
        )
        self.positions[sym] = pos
        return pos

    def _manage_open_position(
        self, sym: str, close: float, high: float, low: float, atr: float, *, completed: bool,
    ) -> None:
        pos = self.positions.get(sym)
        if pos is None:
            return
        pos.unrealized_pnl = pos.pnl_at(close)
        exit_reason = pos.bracket.advance(
            high=high,
            low=low,
            close=close,
            atr=atr,
            policy=self.exit_policy,
            round_trip_bps=self.round_trip_bps,
            completed=completed,
        )
        if exit_reason is not None:
            self.close_position(sym, _exit_price(pos, exit_reason, close), reason=exit_reason.value)

    def close_position(self, symbol: str, market_price: float, reason: str = "MANUAL") -> Optional[PaperTrade]:
        sym = symbol.upper()
        pos = self.positions.pop(sym, None)
        if pos is None:
            return None

        exit_px = self._fill_price(market_price, "SELL" if pos.side == "LONG" else "BUY")
        gross = pos.pnl_at(exit_px)
        exit_fee = exit_px * pos.qty * self.costs.taker_fee
        self.cash += gross - exit_fee
        self.total_fees += exit_fee

        total_trade_fees = pos.entry_fee + exit_fee
        net = gross - total_trade_fees
        self.realized_pnl += net
        self.last_exit_ns[sym] = self.last_quote_ns.get(sym, 0)

        if net < 0:
            self.consecutive_losses += 1
            self.cooldown_bars[sym] = loss_cooldown_bars(self.consecutive_losses, self.risk)
        else:
            self.consecutive_losses = 0

        tr = PaperTrade(
            id=pos.id,
            symbol=sym,
            side=pos.side,
            entry_price=pos.entry_price,
            exit_price=exit_px,
            qty=pos.qty,
            gross_pnl=gross,
            fees=total_trade_fees,
            net_pnl=net,
            reason=reason,
            timestamp=datetime.now(timezone.utc).isoformat(),
            entry_time=pos.entry_time,
            source=pos.source,
            entry_reason=pos.reason,
            bars_held=pos.bars_held,
        )
        self.trades.append(tr)
        return tr

    def stats_dict(self) -> Dict[str, Any]:
        eq = self.total_equity()
        wins = [t for t in self.trades if t.net_pnl > 0]
        losses = [t for t in self.trades if t.net_pnl < 0]
        n = len(self.trades)
        win_rate = (len(wins) / n * 100.0) if n > 0 else 0.0
        gp = sum(t.net_pnl for t in wins)
        gl = abs(sum(t.net_pnl for t in losses))
        pf = (gp / gl) if gl > 1e-9 else (gp if gp > 0 else 0.0)

        return {
            "capital": round(eq, 2),
            "cash": round(self.cash, 2),
            "initial_capital": round(self.initial_capital, 2),
            "total_pnl": round(eq - self.initial_capital, 2),
            "realized_pnl": round(self.realized_pnl, 2),
            "unrealized_pnl": round(self.total_unrealized_pnl(), 2),
            "total_fees": round(self.total_fees, 2),
            "gross_exposure": round(self.gross_exposure(), 2),
            "drawdown_pct": round(self.drawdown_pct() * 100.0, 2),
            "daily_pnl_pct": round(self.daily_pnl_pct() * 100.0, 2),
            "total_trades": n,
            "win_rate": round(win_rate, 1),
            "profit_factor": round(pf, 2),
            "open_positions": len(self.positions),
            "auto_trade_enabled": self.auto_trade_enabled,
            "kill_switch_active": self.kill_switch_active,
            "kill_switch_reason": self.kill_switch_reason,
            "max_drawdown_limit_pct": round(self.risk.max_drawdown_pct * 100.0, 1),
            "max_daily_loss_limit_pct": round(self.risk.max_daily_loss_pct * 100.0, 1),
        }


def _utc_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _exit_price(pos: PaperPosition, reason: ExitReason, close: float) -> float:
    """Stops slip to the market when it has gapped through. Targets fill at least at their price."""
    if reason is ExitReason.STOP_LOSS:
        return min(close, pos.stop_loss) if pos.direction > 0 else max(close, pos.stop_loss)
    if reason is ExitReason.TAKE_PROFIT:
        return max(close, pos.take_profit) if pos.direction > 0 else min(close, pos.take_profit)
    return close
