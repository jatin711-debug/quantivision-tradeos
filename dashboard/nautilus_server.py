"""
Unified Institutional NautilusTrader Dashboard Server (Crypto + US Equities + Backtest Lab).

Replaces the duplicated legacy `server.py` + `stock_server.py` with ONE clean,
high-reliability FastAPI + WebSocket backend backed by:
- NautilusTrader compiled O(1) StreamingFeatureEngine (30+ unlimited free indicators)
- Unified PaperExecutionLedger with bid-ask spread crossing, fees, margin & kill switch
- Free real-time Binance public WebSockets (Crypto, zero API keys needed)
- Free US Equities live data (Alpaca IEX WS / Finnhub WS / Yahoo Finance polling fallback)
- On-demand deterministic NautilusTrader Rust Backtest & Purged Walk-Forward ML Lab API
- SQLite trade/position persistence

Usage:
    python dashboard/nautilus_server.py
    # Runs on http://0.0.0.0:8000 (WebSockets at /ws/crypto, /ws/stocks, and /ws)
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import sys
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional, Set
from uuid import uuid4

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn
import websockets

from dashboard.automation import AutomationRequest, NATIVE_SECONDS, NS, PaperAutomation
from dashboard.database import Database, PositionRecord as DBPositionRecord, TradeRecord as DBTradeRecord
from dashboard.stream import FeedClient
from nautilus_engine.backtest.portfolio_runner import NautilusPortfolioRunner
from nautilus_engine.backtest.runner import NautilusBacktestRunner
from nautilus_engine.config import (
    AssetClassType,
    BacktestSettings,
    CRYPTO_FUTURES_COSTS,
    US_EQUITIES_COSTS,
    get_settings,
)
from nautilus_engine.data.catalog import MarketDataCatalog, fetch_binance_klines, fetch_equity_bars
from nautilus_engine.data.crypto_derivatives import align_derivatives_to_ohlcv, fetch_funding_history
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.live.alpaca_executor import AlpacaBrokerClient, AlpacaLiveExecutor
from nautilus_engine.live.binance_executor import BinanceLiveExecutor, BinanceTestnetClient
from nautilus_engine.live.node import PaperExecutionLedger, PaperPosition, PaperTrade
from nautilus_engine.strategies.adaptive_regime_strategy import AdaptiveRegimeConfig
from nautilus_engine.strategies.base import SignalDecision

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("nautilus_dashboard")


# =============================================================================
# REQUEST SCHEMAS
# =============================================================================

class BacktestRequest(BaseModel):
    asset_class: str = Field(default="crypto", pattern="^(crypto|equities)$")
    symbol: str = Field(default="BTCUSDT")
    timeframe: str = Field(default="15m")
    strategy: str = Field(default="adaptive", pattern="^(adaptive|carry_trend|ml_walkforward)$")
    capital: float = Field(default=100_000.0, gt=100.0)
    bars: int = Field(default=1500, ge=200, le=5000)
    days: int = Field(default=730, ge=30, le=2000)
    folds: int = Field(default=3, ge=2, le=6)
    use_maker_entries: bool = True
    allow_shorting: bool = True
    allow_synthetic: bool = True


class PortfolioBacktestRequest(BaseModel):
    asset_class: str = Field(default="equities", pattern="^(crypto|equities)$")
    symbols: List[str] = Field(
        default_factory=lambda: ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AMD", "JPM", "V", "SPY", "QQQ"]
    )
    timeframe: str = Field(default="1d")
    capital: float = Field(default=100_000.0, gt=100.0)
    bars: int = Field(default=1000, ge=200, le=4000)
    days: int = Field(default=730, ge=90, le=2000)
    top_k_long: int = Field(default=3, ge=1, le=10)
    bottom_k_short: int = Field(default=2, ge=0, le=10)
    rebalance_every_bars: int = Field(default=21, ge=1, le=60)
    use_maker_rebalance: bool = False
    use_ml: bool = False
    walk_forward: bool = False
    ml_blend_weight: float = Field(default=0.45, ge=0.0, le=1.0)
    folds: int = Field(default=3, ge=2, le=5)
    allow_shorting: bool = False
    allow_synthetic: bool = True


class LiveRebalanceRequest(BaseModel):
    broker: str = Field(default="alpaca", pattern="^(alpaca|binance)$")
    symbols: List[str] = Field(default_factory=lambda: ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "SPY"])
    timeframe: str = Field(default="1d")
    top_k_long: int = Field(default=3, ge=1, le=10)
    use_ml: bool = True
    dry_run: bool = True
    allow_synthetic: bool = True


class KillSwitchRequest(BaseModel):
    market: str = Field(default="crypto", pattern="^(crypto|stocks|all)$")
    action: str = Field(default="trigger", pattern="^(trigger|reset)$")
    reason: str = Field(default="Manual Dashboard Kill Switch")


class ManualTradeRequest(BaseModel):
    market: str = Field(default="crypto", pattern="^(crypto|stocks)$")
    symbol: str
    side: str = Field(pattern="^(LONG|SHORT)$")
    execution_mode: str = Field(default="local", pattern="^(local|alpaca_paper)$")
    notional_usd: Optional[float] = Field(default=None, gt=1.0, le=50_000.0)


class ForecastRequest(BaseModel):
    market: str = Field(default="crypto", pattern="^(crypto|stocks)$")
    symbol: str = Field(default="BTCUSDT")
    timeframe: str = Field(default="15m")
    days: int = Field(default=14, ge=1, le=365)
    horizon: int = Field(default=24, ge=4, le=64)
    model: str = Field(default="chronos3", pattern="^(chronos3|timesfm|ensemble)$")
    chronos_size: Optional[str] = Field(default=None, pattern="^(tiny|mini|small|base|large)$")
    timesfm_version: str = Field(default="3.0", pattern="^(3\\.0)$")
    context_note: str = Field(default="", max_length=400)
    allow_synthetic: bool = True


# =============================================================================
# SHARED MARKET ENGINE STATE
# =============================================================================

@dataclass
class SymbolFeedState:
    symbol: str
    backfill_before: int = 0
    stream_id: str = field(default_factory=lambda: uuid4().hex)
    candles: Deque[Dict[str, Any]] = field(default_factory=lambda: deque(maxlen=1500))
    current_price: float = 0.0
    price_change_pct: float = 0.0
    open_price_ref: float = 0.0
    last_signal: Dict[str, Any] = field(
        default_factory=lambda: {"direction": 0, "confidence": 0.0, "reason": "Warming up", "regime": "warmup"}
    )
    indicators: Dict[str, Any] = field(default_factory=dict)


def _build_candle_payload(
    o: float,
    h: float,
    l: float,
    c: float,
    v: float,
    ts_ns: int,
    ind: Dict[str, Any],
) -> Dict[str, Any]:
    """Build unified OHLCV + Nautilus compiled indicator + causal price-action candle payload."""
    ts_sec = int(ts_ns // 1_000_000_000) if ts_ns > 0 else int(datetime.now(timezone.utc).timestamp())
    dt_str = datetime.fromtimestamp(ts_sec, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
    return {
        "time": dt_str,
        "timestamp": ts_sec,
        "open": round(o, 6),
        "high": round(h, 6),
        "low": round(l, 6),
        "close": round(c, 6),
        "volume": round(v, 4),
        # Unlimited compiled Nautilus indicators attached to every bar
        "ema_fast": ind["ema_9"],
        "ema_slow": ind["ema_21"],
        "ema_50": ind["ema_50"],
        "ema_200": ind["ema_200"],
        "hma_20": ind["hma_20"],
        "vwap": ind["vwap"],
        "rsi": ind["rsi_14"],
        "macd": ind["macd"],
        "macd_signal": ind["macd_signal"],
        "bb_upper": ind["bb_upper"],
        "bb_middle": ind["bb_middle"],
        "bb_lower": ind["bb_lower"],
        "kc_upper": ind["kc_upper"],
        "kc_lower": ind["kc_lower"],
        "dc_upper": ind["dc_upper"],
        "dc_lower": ind["dc_lower"],
        "atr": ind["atr_14"],
        # Causal Institutional Price Action (SMC / FVG / Squeeze / Volume Profile)
        "vp_poc": ind.get("vp_poc", 0.0),
        "vp_vah": ind.get("vp_vah", 0.0),
        "vp_val": ind.get("vp_val", 0.0),
        "smc_swing_high": ind.get("smc_swing_high", 0.0),
        "smc_swing_low": ind.get("smc_swing_low", 0.0),
        "smc_trend": ind.get("smc_trend", 0),
        "smc_event": ind.get("smc_event", 0),
        "liquidity_sweep": ind.get("liquidity_sweep", 0),
        "fvg_bull_level": ind.get("fvg_bull_level", 0.0),
        "fvg_bear_level": ind.get("fvg_bear_level", 0.0),
        "squeeze_on": ind.get("squeeze_on", False),
        "squeeze_momentum": ind.get("squeeze_momentum", 0.0),
        "squeeze_release": ind.get("squeeze_release", 0),
    }


def _to_alpaca_symbol(market: str, symbol: str) -> str:
    sym = symbol.strip().upper()
    if market == "crypto":
        if "/" in sym:
            return sym
        if sym.endswith("USDT"):
            return f"{sym[:-4]}/USD"
        if sym.endswith("USD") and len(sym) > 3:
            return f"{sym[:-3]}/USD"
        return f"{sym}/USD"
    return sym


class UnifiedMarketHub:
    """
    Manages both Crypto (Binance live WS) and US Equities (Alpaca/Finnhub/Yahoo)
    simultaneously inside one process with unified risk guardrails & SQLite persistence.
    """

    def __init__(self, db_path: Optional[str] = None):
        self.settings = get_settings()
        self.catalog = MarketDataCatalog()
        self.db = Database(db_path=str(db_path or self.settings.database_path))

        # Two isolated institutional ledgers sharing exact same risk & matching rules
        self.crypto_ledger = PaperExecutionLedger(
            asset_class=AssetClassType.CRYPTO,
            initial_capital=10_000.0,
            risk=self.settings.risk,
            costs=CRYPTO_FUTURES_COSTS,
            allow_shorting=True,
        )
        self.stocks_ledger = PaperExecutionLedger(
            asset_class=AssetClassType.EQUITIES,
            initial_capital=25_000.0,
            risk=self.settings.risk,
            costs=US_EQUITIES_COSTS,
            allow_shorting=True,
        )

        self.crypto_symbols: Dict[str, SymbolFeedState] = {
            s: SymbolFeedState(symbol=s) for s in self.settings.default_crypto_symbols
        }
        self.stock_symbols: Dict[str, SymbolFeedState] = {
            s: SymbolFeedState(symbol=s) for s in self.settings.default_equity_symbols
        }

        self.active_crypto_symbol = self.settings.default_crypto_symbols[0]
        self.active_stock_symbol = self.settings.default_equity_symbols[0]

        self.crypto_clients: Set[FeedClient] = set()
        self.stock_clients: Set[FeedClient] = set()

        self._strategy_cfg = AdaptiveRegimeConfig(
            instrument_id="BTCUSDT.BINANCE",
            bar_type="BTCUSDT.BINANCE-1-MINUTE-LAST-EXTERNAL",
        )
        self._tasks: List[asyncio.Task] = []
        self._crypto_ws: Optional[Any] = None
        self._running = False
        self._started_at = datetime.now(timezone.utc)
        self.gpu_boot: Dict[str, Any] = {
            "stage": "idle",
            "progress": 0,
            "message": "Initializing NautilusTrader core...",
            "chronos3_loaded": False,
            "chronos3_id": "",
            "timesfm3_loaded": False,
            "timesfm3_id": "",
            "vram_allocated_mb": 0.0,
            "vram_total_mb": 0.0,
            "error": "",
            "ready": False,
        }
        self._restore_from_db()
        self.automation = {
            market: PaperAutomation(market, self.get_ledger(market), self.db)
            for market in NATIVE_SECONDS
        }

    def get_ledger(self, market: str) -> PaperExecutionLedger:
        return self.stocks_ledger if market == "stocks" else self.crypto_ledger

    def get_symbols_map(self, market: str) -> Dict[str, SymbolFeedState]:
        return self.stock_symbols if market == "stocks" else self.crypto_symbols

    def persist_trade(self, market: str, tr: PaperTrade) -> None:
        """Persist a completed paper trade cleanly to SQLite."""
        try:
            self.db.save_trade(
                DBTradeRecord(
                    id=tr.id,
                    symbol=tr.symbol,
                    side=tr.side,
                    entry_price=tr.entry_price,
                    exit_price=tr.exit_price,
                    size=tr.qty,
                    gross_pnl=tr.gross_pnl,
                    fee=tr.fees,
                    net_pnl=tr.net_pnl,
                    entry_time=tr.entry_time,
                    exit_time=tr.timestamp,
                    reason=tr.reason,
                    strategy=f"Nautilus-{market}",
                    source=tr.source,
                    entry_reason=tr.entry_reason,
                    bars_held=tr.bars_held,
                ), market=market,
            )
            self.automation[market].event(tr.symbol, int(time.time()), "closed", tr.reason)
            self.automation[market].save()
        except Exception as exc:
            logger.warning("SQLite save_trade failed for %s: %s", tr.id, exc)

    def persist_position(self, market: str, pos: PaperPosition) -> None:
        """Persist an open paper position to SQLite so restarts preserve active positions."""
        try:
            self.db.save_position(
                DBPositionRecord(
                    id=f"{market}:{pos.id}",
                    symbol=pos.symbol,
                    side=pos.side,
                    entry_price=pos.entry_price,
                    size=pos.qty,
                    entry_time=pos.entry_time,
                    stop_loss=pos.stop_loss,
                    take_profit=pos.take_profit,
                    highest_price=pos.peak_price,
                    lowest_price=pos.trough_price,
                    initial_stop_loss=pos.entry_price + (-pos.initial_risk if pos.side == "LONG" else pos.initial_risk),
                    trailing_active=pos.trailing_active,
                    entry_fee=pos.entry_fee,
                    entry_reason=pos.reason,
                    source=pos.source,
                    bars_held=pos.bars_held,
                    entry_bar_ns=pos.entry_bar_ns,
                )
            )
        except Exception as exc:
            logger.warning("SQLite save_position failed for %s: %s", pos.id, exc)

    def delete_persisted_position(self, market: str, pos_id: str) -> None:
        try:
            self.db.delete_position(f"{market}:{pos_id}")
            self.db.delete_position(pos_id)
        except Exception as exc:
            logger.debug("SQLite delete_position skipped: %s", exc)

    def _restore_from_db(self) -> None:
        """Restore persisted trades & open positions from SQLite on server startup."""
        try:
            saved_trades = list(reversed(self.db.load_all_trades(limit=-1)))
            for rec in saved_trades:
                is_stock = (
                    str(rec.strategy).endswith("-stocks")
                    or (not str(rec.strategy).endswith("-crypto") and not str(rec.symbol).upper().endswith("USDT"))
                )
                ledger = self.stocks_ledger if is_stock else self.crypto_ledger
                tr = PaperTrade(
                    id=rec.id,
                    symbol=rec.symbol,
                    side=rec.side,
                    entry_price=float(rec.entry_price),
                    exit_price=float(rec.exit_price),
                    qty=float(rec.size),
                    gross_pnl=float(rec.gross_pnl),
                    fees=float(rec.fee),
                    net_pnl=float(rec.net_pnl),
                    reason=rec.reason or "",
                    timestamp=rec.exit_time or rec.entry_time or "",
                    entry_time=rec.entry_time if rec.source != "unknown" or rec.entry_time != rec.exit_time else "",
                    entry_reason=rec.entry_reason,
                    source=rec.source,
                    bars_held=rec.bars_held,
                )
                ledger.trades.append(tr)
                ledger.realized_pnl += tr.net_pnl
                ledger.total_fees += tr.fees
                ledger.cash += tr.net_pnl
                ledger.peak_equity = max(ledger.peak_equity, ledger.cash)
                ledger.day_start_equity = ledger.cash

            saved_positions = self.db.load_all_positions()
            for prec in saved_positions:
                raw_id = str(prec.id)
                if raw_id.startswith("stocks:"):
                    market = "stocks"
                    pos_id = raw_id.split(":", 1)[1]
                elif raw_id.startswith("crypto:"):
                    market = "crypto"
                    pos_id = raw_id.split(":", 1)[1]
                else:
                    market = "crypto" if str(prec.symbol).upper().endswith("USDT") else "stocks"
                    pos_id = raw_id
                ledger = self.get_ledger(market)
                sym = str(prec.symbol).upper()
                self.get_symbols_map(market).setdefault(sym, SymbolFeedState(sym))
                ledger.positions[sym] = PaperPosition(
                    id=pos_id,
                    symbol=sym,
                    side=str(prec.side).upper(),
                    entry_price=float(prec.entry_price),
                    qty=float(prec.size),
                    stop_loss=float(prec.stop_loss),
                    take_profit=float(prec.take_profit),
                    initial_risk=max(abs(float(prec.entry_price) - float(prec.initial_stop_loss or prec.stop_loss)), 1e-6),
                    entry_time=str(prec.entry_time),
                    entry_fee=prec.entry_fee,
                    peak_price=float(prec.highest_price or prec.entry_price),
                    trough_price=float(prec.lowest_price or prec.entry_price),
                    trailing_active=bool(prec.trailing_active),
                    reason=prec.entry_reason or "Restored position",
                    source=prec.source,
                    bars_held=prec.bars_held,
                    entry_bar_ns=prec.entry_bar_ns,
                )
                ledger.cash -= prec.entry_fee
                ledger.total_fees += prec.entry_fee
            if saved_trades or saved_positions:
                logger.info(
                    "Restored %d trades and %d open positions from SQLite (%s)",
                    len(saved_trades),
                    len(saved_positions),
                    self.db.db_path,
                )
        except Exception as exc:
            logger.warning("SQLite startup restore skipped: %s", exc)

    async def start(self) -> None:
        self._running = True
        self._tasks.append(asyncio.create_task(self._preload_and_stream_crypto()))
        self._tasks.append(asyncio.create_task(self._preload_and_poll_stocks()))
        self._tasks.append(asyncio.create_task(self._broadcast_loop()))
        if os.getenv("DISABLE_GPU_PREWARM", "false").lower() != "true":
            self._tasks.append(asyncio.create_task(self._prewarm_gpu_models()))
        else:
            self.gpu_boot.update({"stage": "ready", "progress": 100, "ready": True, "message": "GPU pre-warm skipped"})
        logger.info("UnifiedMarketHub background feeds started")

    def _read_vram_mb(self) -> tuple[float, float]:
        try:
            import torch

            if torch.cuda.is_available():
                alloc = round(torch.cuda.memory_allocated(0) / (1024 ** 2), 1)
                total = round(torch.cuda.get_device_properties(0).total_memory / (1024 ** 2), 1)
                return alloc, total
        except Exception:
            pass
        return 0.0, 0.0

    async def _prewarm_gpu_models(self) -> None:
        """Pre-load Chronos-3 Base & TimesFM 3.0 onto local CUDA GPU during startup."""
        loop = asyncio.get_running_loop()

        def _warm():
            from nautilus_engine.ml.foundation_models import get_foundation_manager

            self.gpu_boot.update({
                "stage": "detecting",
                "progress": 15,
                "message": "Detecting CUDA hardware & VRAM...",
            })
            mgr = get_foundation_manager()
            hw = mgr.hw
            alloc_mb, total_mb = self._read_vram_mb()
            self.gpu_boot.update({
                "vram_allocated_mb": alloc_mb,
                "vram_total_mb": total_mb,
            })

            if not hw.torch_installed or hw.device == "cpu":
                self.gpu_boot.update({
                    "stage": "ready",
                    "progress": 100,
                    "ready": True,
                    "message": "Running in CPU mode (no CUDA device detected)",
                })
                return

            if hw.chronos_installed:
                try:
                    self.gpu_boot.update({
                        "stage": "loading_chronos3",
                        "progress": 35,
                        "message": f"Loading Amazon Chronos-3 ({hw.recommended_chronos_size}) onto {hw.gpu_name}...",
                    })
                    mgr._load_chronos3(hw.recommended_chronos_size)
                    alloc_mb, total_mb = self._read_vram_mb()
                    self.gpu_boot.update({
                        "chronos3_loaded": True,
                        "chronos3_id": mgr._chronos_loaded_id,
                        "vram_allocated_mb": alloc_mb,
                        "vram_total_mb": total_mb,
                        "progress": 65,
                        "message": f"Loaded {mgr._chronos_loaded_id} ({alloc_mb:.0f} MB VRAM)",
                    })
                except Exception as exc:
                    logger.warning("GPU pre-warm Chronos-3 skipped: %s", exc)
                    self.gpu_boot["error"] = f"Chronos-3: {exc}"

            if hw.timesfm_installed and not hw.low_vram_mode:
                try:
                    self.gpu_boot.update({
                        "stage": "loading_timesfm3",
                        "progress": 75,
                        "message": f"Loading Google TimesFM 3.0 onto {hw.gpu_name}...",
                    })
                    _, hf_id = mgr._load_timesfm(version="3.0")
                    alloc_mb, total_mb = self._read_vram_mb()
                    self.gpu_boot.update({
                        "timesfm3_loaded": True,
                        "timesfm3_id": hf_id,
                        "vram_allocated_mb": alloc_mb,
                        "vram_total_mb": total_mb,
                        "progress": 95,
                        "message": f"Loaded {hf_id} ({alloc_mb:.0f} / {total_mb:.0f} MB VRAM)",
                    })
                except Exception as exc:
                    logger.warning("GPU pre-warm TimesFM 3.0 skipped: %s", exc)
                    prev = self.gpu_boot.get("error", "")
                    self.gpu_boot["error"] = f"{prev}; TimesFM 3.0: {exc}".strip("; ")

            alloc_mb, total_mb = self._read_vram_mb()
            self.gpu_boot.update({
                "stage": "ready",
                "progress": 100,
                "ready": True,
                "vram_allocated_mb": alloc_mb,
                "vram_total_mb": total_mb,
                "message": "GPU foundation models hot in VRAM — ready for instant inference",
            })
            logger.info(
                "GPU pre-warm complete: chronos3=%s timesfm3=%s vram=%.0f/%.0f MB",
                self.gpu_boot["chronos3_loaded"],
                self.gpu_boot["timesfm3_loaded"],
                alloc_mb,
                total_mb,
            )

        try:
            await loop.run_in_executor(None, _warm)
        except Exception as exc:
            logger.warning("GPU pre-warm task failed: %s", exc)
            self.gpu_boot.update({
                "stage": "ready",
                "progress": 100,
                "ready": True,
                "error": str(exc),
                "message": "Terminal ready (GPU models will lazy-load on first forecast)",
            })

    async def stop(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    def _ingest_bar(
        self, market: str, symbol: str, o: float, h: float, l: float, c: float,
        v: float, ts_ns: int, allow_trading: bool = True, *, closed: bool = True,
    ) -> None:
        """Route history, intrabar marks and confirmed closes separately."""
        ledger = self.get_ledger(market)
        auto = self.automation[market]
        sym = symbol.upper()
        sym_map = self.get_symbols_map(market)
        if sym not in sym_map:
            sym_map[sym] = SymbolFeedState(sym)
        state = sym_map[sym]
        ts = ts_ns // NS
        last = ledger.last_snapshots.get(sym)
        if (last and ts_ns <= last.ts_ns) or ts_ns < ledger.last_quote_ns.get(sym, 0):
            return
        if (not all(map(math.isfinite, (o, h, l, c, v))) or v < 0 or l <= 0
                or l > min(o, c) or h < max(o, c)):
            return

        before = len(ledger.trades)
        if closed:
            signal = auto.aggregate(sym, ts, o, h, l, c, v)
            due = auto.interval == auto.native or signal is not None
            checks = {}
            result = ledger.on_bar(
                sym, o, h, l, c, v, ts_ns,
                evaluate_fn=(lambda snap: auto.evaluate(snap, self._strategy_cfg, checks)) if due else None,
                history_only=not allow_trading, signal_snapshot=signal,
            )
            snap = result["snapshot"]
            state.indicators = snap.to_dashboard_dict()
            if allow_trading and due:
                auto.record(sym, ts + auto.native, result, signal or snap, checks)
            if due or not allow_trading:
                decision = result["decision"]
                state.last_signal = {
                    "direction": decision.direction if result["status"] == "entered" else 0,
                    "confidence": round(decision.confidence, 3) if result["status"] == "entered" else 0.0,
                    "reason": result.get("reason", "History loaded"),
                    "regime": (signal or snap).regime.value,
                }
        elif allow_trading:
            if not ledger.on_quote(sym, c, ts_ns):
                return
        else:
            # An unfinished preload candle is useful on the chart, but must
            # never trigger a stop against a position restored from SQLite.
            ledger.last_prices[sym] = c
            ledger.last_quote_ns[sym] = ts_ns

        if allow_trading:
            for trade in ledger.trades[before:]:
                self.persist_trade(market, trade)
            if closed and sym in ledger.positions:
                self.persist_position(market, ledger.positions[sym])
            if closed or len(ledger.trades) > before:
                auto.save()

        if state.open_price_ref <= 0:
            state.open_price_ref = o
        state.current_price = c
        state.price_change_pct = (c / state.open_price_ref - 1.0) * 100.0
        if state.indicators:
            candle = _build_candle_payload(o, h, l, c, v, ts_ns, state.indicators)
        else:
            candle = {"timestamp": ts, "time": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M"),
                      "open": o, "high": h, "low": l, "close": c, "volume": v}
        candle["closed"] = closed
        if state.candles and state.candles[-1]["timestamp"] == ts:
            state.candles[-1] = candle
        else:
            state.candles.append(candle)

    def _ingest_frame(self, market: str, sym: str, frame, *, preload: bool, now_ns: int | None = None) -> None:
        """Only a newly completed, fresh candle can generate an entry.

        Providers timestamp candle opens. Polls frequently include the next
        forming candle and an unchanged previous close, including overnight.
        """
        if frame.empty or sym not in self.get_symbols_map(market):
            return
        now = time.time_ns() if now_ns is None else now_ns
        step = NATIVE_SECONDS[market] * NS
        ledger = self.get_ledger(market)
        last = ledger.last_snapshots.get(sym)
        if last:
            after = datetime.fromtimestamp(last.ts_ns / NS, timezone.utc)
            frame = frame.iloc[frame.index.searchsorted(after, side="right"):]
        for row in frame.tail(1500).itertuples():
            ts = int(row.Index.value)
            if ts > now:
                continue
            closed = ts + step <= now
            fresh = ts + (2 if closed else 1) * step > now
            self._ingest_bar(
                market, sym, row.open, row.high, row.low, row.close, row.volume, ts,
                allow_trading=not preload and fresh, closed=closed,
            )

    async def _preload_and_stream_crypto(self) -> None:
        """Seed completed klines, then subscribe to public 1m updates."""
        for sym in list(self.crypto_symbols):
            await self._load_symbol("crypto", sym)

        # Free Binance combined kline WebSocket stream (rebuilds stream URL if symbols change)
        ws_bases = [
            "wss://data-stream.binance.vision/stream?streams=",
            "wss://stream.binance.com:9443/stream?streams=",
        ]
        idx = 0
        while self._running:
            streams = "/".join(f"{s.lower()}@kline_1m" for s in list(self.crypto_symbols.keys()))
            url = ws_bases[idx % len(ws_bases)] + streams
            idx += 1
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
                    self._crypto_ws = ws
                    logger.info("Connected to free Binance live stream: %s", url)
                    async for raw in ws:
                        if not self._running:
                            break
                        msg = json.loads(raw)
                        k = msg.get("data", msg).get("k")
                        if not k:
                            continue
                        sym = str(k["s"]).upper()
                        if sym not in self.crypto_symbols:
                            continue
                        ts_ns = int(k["t"]) * 1_000_000
                        last = self.crypto_ledger.last_snapshots.get(sym)
                        if last and ts_ns - last.ts_ns > 60 * NS:
                            # Seed any closes missed during a reconnect. Never
                            # execute a signal retroactively during catch-up.
                            state = self.crypto_symbols[sym]
                            if state.backfill_before != ts_ns:
                                state.backfill_before = ts_ns
                                await self._load_symbol("crypto", sym, before_ns=ts_ns)
                            if sym not in self.crypto_symbols:
                                continue
                        closed = bool(k.get("x", False))
                        age_ns = time.time_ns() - ts_ns
                        if age_ns < -5 * NS:
                            continue
                        self._ingest_bar(
                            "crypto", sym, float(k["o"]), float(k["h"]), float(k["l"]),
                            float(k["c"]), float(k["v"]), ts_ns, closed=closed,
                            allow_trading=age_ns < (120 if closed else 60) * NS,
                        )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Binance WS reconnecting in 3s (%s)", exc)
                await asyncio.sleep(3)
            finally:
                self._crypto_ws = None

    async def _load_symbol(self, market: str, sym: str, *, before_ns: int | None = None) -> None:
        """Preload indicators only. Never replay position management on history."""
        auto = self.automation[market]
        limit = max(180, 60 * auto.interval // auto.native)
        try:
            if market == "crypto":
                frame = await asyncio.to_thread(fetch_binance_klines, sym, timeframe="1m", limit=limit)
            else:
                frame = await asyncio.to_thread(fetch_equity_bars, sym, timeframe="5m", days=5)
            if before_ns is not None:
                cutoff = datetime.fromtimestamp(before_ns / NS, timezone.utc)
                frame = frame[frame.index < cutoff]
            self._ingest_frame(market, sym, frame.tail(limit), preload=True)
        except Exception as exc:
            logger.warning("Preload failed for %s (%s): %s", sym, market, exc)

    async def add_symbol(self, market: str, symbol: str) -> str:
        sym = symbol.strip().upper()
        if market == "crypto" and not sym.endswith("USDT"):
            sym = f"{sym}USDT"
        symbols = self.get_symbols_map(market)
        added = sym not in symbols
        if added:
            symbols[sym] = SymbolFeedState(sym)
            await self._load_symbol(market, sym)
        if market == "stocks":
            self.active_stock_symbol = sym
        else:
            self.active_crypto_symbol = sym
            if added and self._crypto_ws is not None:
                await self._crypto_ws.close()
        return sym

    def remove_symbol(self, market: str, symbol: str) -> None:
        sym = symbol.strip().upper()
        symbols = self.get_symbols_map(market)
        ledger = self.get_ledger(market)
        if len(symbols) <= 1 or sym not in symbols or sym in ledger.positions:
            return
        del symbols[sym]
        auto = self.automation[market]
        for mapping in (ledger.feature_engines, ledger.last_snapshots, ledger.last_prices,
                        ledger.last_quote_ns, auto.windows, auto.latest):
            mapping.pop(sym, None)
        if market == "stocks" and self.active_stock_symbol == sym:
            self.active_stock_symbol = next(iter(symbols))
        elif market == "crypto" and self.active_crypto_symbol == sym:
            self.active_crypto_symbol = next(iter(symbols))

    async def _preload_and_poll_stocks(self) -> None:
        """Poll 5m bars. Evaluate only fresh, distinct, completed candles."""
        while self._running:
            started = time.monotonic()
            for sym in list(self.stock_symbols):
                if sym not in self.stocks_ledger.last_snapshots:
                    await self._load_symbol("stocks", sym)
                    continue
                try:
                    frame = await asyncio.to_thread(fetch_equity_bars, sym, timeframe="5m", days=1)
                    self._ingest_frame("stocks", sym, frame, preload=False)
                except Exception as exc:
                    logger.warning("Stock refresh failed for %s: %s", sym, exc)
            await asyncio.sleep(max(1, 60 - (time.monotonic() - started)))

    def build_payload(self, market: str) -> Dict[str, Any]:
        """Build unified WebSocket state payload backward-compatible with React dashboard."""
        ledger = self.get_ledger(market)
        sym_map = self.get_symbols_map(market)
        stats = ledger.stats_dict()
        auto = self.automation[market]
        now = int(time.time())
        active_sym = self.active_stock_symbol if market == "stocks" else self.active_crypto_symbol

        coins_payload: Dict[str, Any] = {}
        for sym, st in sym_map.items():
            pos = ledger.positions.get(sym)
            info = auto.describe(sym, now)
            signal = st.last_signal
            if info["stale"] or not ledger.auto_trade_enabled or not pos:
                signal = {**signal, "direction": 0, "confidence": 0.0, "reason": info["reason"]}
            sig_dir_num = signal.get("direction", 0)
            sig_dir_str = "BUY" if sig_dir_num > 0 else ("SELL" if sig_dir_num < 0 else "HOLD")
            coins_payload[sym] = {
                "symbol": sym,
                "stream_id": st.stream_id,
                "price": round(st.current_price, 6),
                "change_pct": round(st.price_change_pct, 2),
                "price_change_pct": round(st.price_change_pct, 2),
                "candles": list(st.candles),
                "indicators": st.indicators,
                "signal": signal,
                "automation": info,
                "signal_direction": sig_dir_str,
                "signal_confidence": signal.get("confidence", 0.0),
                "positions": [pos.to_dict()] if pos else [],
                "auto_trade_enabled": ledger.auto_trade_enabled and not ledger.kill_switch_active,
            }

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "connected": True,
            "engine": "NautilusTrader-Hybrid",
            "market_type": market,
            "market_open": any(not q["automation"]["stale"] for q in coins_payload.values()),
            "server_time": now,
            "automation": {**auto.config(), "native_timeframe": f"{auto.native // 60}m"},
            "decisions": list(auto.history),
            "active_symbol": active_sym,
            "capital": stats["capital"],
            "initial_capital": stats["initial_capital"],
            "total_pnl": stats["total_pnl"],
            "realized_pnl": stats["realized_pnl"],
            "unrealized_pnl": stats["unrealized_pnl"],
            "total_fees": stats["total_fees"],
            "net_pnl": stats["total_pnl"],
            "win_rate": stats["win_rate"],
            "profit_factor": stats["profit_factor"],
            "total_trades": stats["total_trades"],
            "open_positions": stats["open_positions"],
            "gross_exposure": stats["gross_exposure"],
            "drawdown_pct": stats["drawdown_pct"],
            "daily_pnl_pct": stats["daily_pnl_pct"],
            "max_drawdown_limit_pct": stats["max_drawdown_limit_pct"],
            "max_daily_loss_limit_pct": stats["max_daily_loss_limit_pct"],
            "kill_switch_active": stats["kill_switch_active"],
            "kill_switch_reason": stats["kill_switch_reason"],
            "auto_trade_enabled": stats["auto_trade_enabled"],
            "trades_in_window": 0,
            "can_trade": stats["auto_trade_enabled"] and not stats["kill_switch_active"]
                         and any(q["automation"]["status"] == "waiting" for q in coins_payload.values()),
            "next_trade_in": None,
            "equity_curve": ledger.equity_curve[-200:],
            "coins": coins_payload,
            "trades": [t.to_dict() for t in ledger.trades[-50:]][::-1],
        }

    async def _broadcast_loop(self) -> None:
        while self._running:
            started = time.monotonic()
            sends = []
            for market, clients in (("crypto", self.crypto_clients), ("stocks", self.stock_clients)):
                if not clients:
                    continue
                payload = self.build_payload(market)
                for client in list(clients):
                    if not client.lock.locked():
                        sends.append(self._send_feed(client, clients, payload))
            if sends:
                await asyncio.gather(*sends)
            await asyncio.sleep(max(0, 1 - (time.monotonic() - started)))

    @staticmethod
    async def _send_feed(client, clients, payload) -> None:
        try:
            await client.send(lambda: payload)
        except Exception:
            clients.discard(client)
            try:
                await client.socket.close(code=1011)
            except Exception:
                pass


hub = UnifiedMarketHub()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("DISABLE_LIVE_FEEDS", "false").lower() != "true":
        await hub.start()
    yield
    await hub.stop()


app = FastAPI(
    title="Institutional NautilusTrader Hybrid Engine API",
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/boot/status")
async def get_boot_status():
    """Return live startup progress across market data feeds and GPU foundation models."""
    from nautilus_engine.ml.foundation_models import get_foundation_manager

    mgr = get_foundation_manager()
    crypto_loaded = sum(1 for st in hub.crypto_symbols.values() if len(st.candles) > 0)
    crypto_total = max(len(hub.crypto_symbols), 1)
    stocks_loaded = sum(1 for st in hub.stock_symbols.values() if len(st.candles) > 0)
    stocks_total = max(len(hub.stock_symbols), 1)

    feeds_ready = crypto_loaded > 0
    gpu_ready = bool(hub.gpu_boot.get("ready", False))
    # Overall weighted progress: 25% market feeds + 75% GPU model warmup
    feed_pct = min(100, int((crypto_loaded / crypto_total) * 100))
    gpu_pct = int(hub.gpu_boot.get("progress", 0))
    overall_pct = min(100, int(0.25 * feed_pct + 0.75 * gpu_pct))
    if feeds_ready and gpu_ready:
        overall_pct = 100

    return {
        "ok": True,
        "ready": feeds_ready and gpu_ready,
        "overall_progress": overall_pct,
        "feeds": {
            "crypto_loaded": crypto_loaded,
            "crypto_total": crypto_total,
            "stocks_loaded": stocks_loaded,
            "stocks_total": stocks_total,
            "ready": feeds_ready,
        },
        "gpu": hub.gpu_boot,
        "hardware": mgr.hw.to_dict(),
    }


@app.get("/api/status")
async def get_status():
    return {
        "status": "online",
        "engine": "NautilusTrader-Hybrid",
        "uptime_seconds": int((datetime.now(timezone.utc) - hub._started_at).total_seconds()),
        "crypto": hub.crypto_ledger.stats_dict(),
        "stocks": hub.stocks_ledger.stats_dict(),
        "indicators_count": 50,
        "db_path": str(hub.db.db_path),
    }


@app.get("/api/indicators")
async def list_indicators():
    """Return all unlimited free O(1) NautilusTrader + causal price-action indicators."""
    return {
        "provider": "NautilusTrader Compiled O(1) + Causal SMC/FVG/Volume-Profile (Unlimited & Free)",
        "overlays": [
            {"key": "ema_fast", "label": "EMA 9", "color": "#22d3ee"},
            {"key": "ema_slow", "label": "EMA 21", "color": "#f59e0b"},
            {"key": "ema_50", "label": "EMA 50", "color": "#a855f7"},
            {"key": "ema_200", "label": "EMA 200", "color": "#ef4444"},
            {"key": "hma_20", "label": "HMA 20", "color": "#10b981"},
            {"key": "vwap", "label": "VWAP", "color": "#ec4899"},
            {"key": "bb", "label": "Bollinger Bands (20,2)", "color": "#60a5fa"},
            {"key": "kc", "label": "Keltner Channel (20,1.5)", "color": "#fbbf24"},
            {"key": "dc", "label": "Donchian Channel (20)", "color": "#34d399"},
            {"key": "vp", "label": "Volume Profile (POC/VAH/VAL)", "color": "#f97316"},
            {"key": "smc", "label": "Causal SMC Swing Structure", "color": "#06b6d4"},
            {"key": "fvg", "label": "Unmitigated Fair Value Gaps", "color": "#8b5cf6"},
        ],
        "oscillators": [
            "rsi_14", "macd", "macd_signal", "macd_hist", "stoch_k", "stoch_d",
            "cci_20", "roc_10", "atr_14", "efficiency_ratio", "vol_ratio",
            "return_zscore_20", "volume_zscore_20", "bar_imbalance",
            "squeeze_momentum", "smc_trend", "fvg_imbalance_score", "price_vs_poc_atr",
        ],
    }


@app.get("/api/candles/{market}/{symbol}")
async def get_historical_candles(
    market: str,
    symbol: str,
    timeframe: str = "15m",
    days: int = 7,
    max_bars: int = 1500,
    refresh: bool = False,
    allow_synthetic: bool = True,
):
    """
    Fetch configurable X-days multi-timeframe OHLCV + all 50 compiled Nautilus &
    causal SMC/FVG/Squeeze/Volume-Profile indicators for any crypto or equity symbol.
    """
    if market not in ("crypto", "stocks"):
        raise HTTPException(status_code=400, detail="market must be 'crypto' or 'stocks'")
    tf = timeframe.lower()
    valid_tfs = {"1m", "5m", "15m", "1h", "4h", "1d"}
    if tf not in valid_tfs:
        raise HTTPException(status_code=400, detail=f"Unsupported timeframe '{timeframe}'. Use one of {sorted(valid_tfs)}")

    clamped_days = max(1, min(365, int(days)))
    clamped_max_bars = max(100, min(3000, int(max_bars)))
    sym = symbol.strip().upper()
    if market == "crypto" and not sym.endswith("USDT") and "/" not in sym:
        sym = f"{sym}USDT"

    loop = asyncio.get_running_loop()

    def _load_and_compute():
        asset = AssetClassType.EQUITIES if market == "stocks" else AssetClassType.CRYPTO
        bars_per_day = {"1m": 1440, "5m": 288, "15m": 96, "1h": 24, "4h": 6, "1d": 1}[tf]
        warmup_pad = 65
        if asset == AssetClassType.CRYPTO:
            req_limit = min(clamped_max_bars + warmup_pad, max(160, clamped_days * bars_per_day + warmup_pad))
            fetch_days = clamped_days
        else:
            req_limit = clamped_max_bars + warmup_pad
            fetch_days = max(clamped_days + 12, 15) if tf != "1d" else max(clamped_days + 90, 120)

        df = hub.catalog.load_ohlcv(
            asset_class=asset,
            symbol=sym,
            timeframe=tf,
            limit=req_limit,
            days=fetch_days,
            refresh=refresh,
            allow_synthetic_fallback=allow_synthetic,
        )
        if df is None or df.empty:
            raise ValueError(f"No historical OHLCV bars available for {sym} ({tf}, {clamped_days}d)")

        engine = StreamingFeatureEngine(warmup_bars=55)
        all_candles: List[Dict[str, Any]] = []
        last_ind: Dict[str, Any] = {}
        for ts, row in df.iterrows():
            ts_ns = int(ts.value) if hasattr(ts, "value") else 0
            snap = engine.update_ohlcv(
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
                float(row["volume"]),
                ts_ns=ts_ns,
            )
            last_ind = snap.to_dashboard_dict()
            all_candles.append(
                _build_candle_payload(
                    float(row["open"]),
                    float(row["high"]),
                    float(row["low"]),
                    float(row["close"]),
                    float(row["volume"]),
                    ts_ns,
                    last_ind,
                )
            )

        if all_candles:
            latest_ts = all_candles[-1]["timestamp"]
            cutoff_ts = latest_ts - (clamped_days * 86400)
            sliced = [c for c in all_candles if c["timestamp"] >= cutoff_ts]
            if len(sliced) < 20:
                sliced = all_candles[-min(len(all_candles), clamped_max_bars):]
            elif len(sliced) > clamped_max_bars:
                sliced = sliced[-clamped_max_bars:]
        else:
            sliced = []

        return {
            "ok": True,
            "market": market,
            "symbol": sym,
            "timeframe": tf,
            "days": clamped_days,
            "bar_count": len(sliced),
            "candles": sliced,
            "latest_indicators": last_ind,
        }

    try:
        return await loop.run_in_executor(None, _load_and_compute)
    except Exception as exc:
        logger.warning("Historical candles fetch failed for %s (%s %dd): %s", sym, tf, clamped_days, exc)
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/forecast/status")
async def get_forecast_status():
    """Return local GPU/VRAM hardware profile and Chronos-3 / TimesFM model availability."""
    from nautilus_engine.ml.foundation_models import (
        CHRONOS3_MODELS,
        TIMESFM_MODELS,
        get_foundation_manager,
    )

    mgr = get_foundation_manager()
    return {
        "ok": True,
        "hardware": mgr.hw.to_dict(),
        "chronos3_models": CHRONOS3_MODELS,
        "timesfm_models": TIMESFM_MODELS,
    }


@app.post("/api/forecast")
async def run_foundation_forecast(req: ForecastRequest):
    """
    Generate probabilistic q10/q25/q50/q75/q90 forecast cone + institutional risk/sizing
    metrics using Amazon Chronos-3 (Apache-2.0), Google TimesFM 2.5 (Apache-2.0), or Ensemble.
    """
    tf = req.timeframe.lower()
    valid_tfs = {"1m", "5m", "15m", "1h", "4h", "1d"}
    if tf not in valid_tfs:
        raise HTTPException(status_code=400, detail=f"Unsupported timeframe '{req.timeframe}'")

    sym = req.symbol.strip().upper()
    if req.market == "crypto" and not sym.endswith("USDT") and "/" not in sym:
        sym = f"{sym}USDT"

    loop = asyncio.get_running_loop()

    def _predict():
        from nautilus_engine.ml.foundation_models import get_foundation_manager

        asset = AssetClassType.EQUITIES if req.market == "stocks" else AssetClassType.CRYPTO
        bars_per_day = {"1m": 1440, "5m": 288, "15m": 96, "1h": 24, "4h": 6, "1d": 1}[tf]
        req_limit = min(1500, max(200, req.days * bars_per_day))
        fetch_days = max(req.days + 10, 15) if asset == AssetClassType.EQUITIES else req.days

        df = hub.catalog.load_ohlcv(
            asset_class=asset,
            symbol=sym,
            timeframe=tf,
            limit=req_limit,
            days=fetch_days,
            refresh=False,
            allow_synthetic_fallback=req.allow_synthetic,
        )
        if df is None or len(df) < 20:
            raise ValueError(f"Insufficient historical bars for {sym} ({tf}) forecast")

        mgr = get_foundation_manager()
        res = mgr.forecast(
            symbol=sym,
            df=df,
            timeframe=tf,
            horizon=req.horizon,
            model=req.model,
            chronos_size=req.chronos_size,
            timesfm_version=req.timesfm_version,
            context_note=req.context_note,
        )
        return {
            "ok": True,
            "forecast": res.to_dict(),
            "hardware": mgr.hw.to_dict(),
        }

    try:
        return await loop.run_in_executor(None, _predict)
    except Exception as exc:
        logger.warning("Forecast failed for %s (%s): %s", sym, req.model, exc)
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/live/alpaca/state")
async def get_live_alpaca_state():
    """Return live Alpaca Paper/Live account summary, open positions, and open orders."""
    loop = asyncio.get_running_loop()

    def _fetch():
        client = AlpacaBrokerClient()
        if not client.is_configured:
            return {
                "connected": False,
                "mode": "paper" if client.paper else "live",
                "account": None,
                "positions": [],
                "open_orders": [],
                "reason": "Alpaca credentials not configured",
            }
        account = client.get_account()
        positions = list(client.list_positions().values())
        raw_orders = client.list_orders(status="open")
        open_orders = [
            {
                "id": o.get("id", ""),
                "symbol": o.get("symbol", ""),
                "side": str(o.get("side", "")).upper(),
                "qty": float(o.get("qty") or 0.0),
                "order_type": o.get("type", ""),
                "limit_price": float(o["limit_price"]) if o.get("limit_price") else None,
                "status": o.get("status", ""),
                "created_at": o.get("created_at", ""),
            }
            for o in raw_orders
        ]
        return {
            "connected": True,
            "mode": account.get("mode", "paper"),
            "account": account,
            "positions": positions,
            "open_orders": open_orders,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    try:
        return await loop.run_in_executor(None, _fetch)
    except Exception as exc:
        return {"connected": False, "error": str(exc), "positions": [], "open_orders": []}


@app.post("/api/automation")
async def configure_automation(req: AutomationRequest):
    """Set local paper controls explicitly. This endpoint has no broker target."""
    auto = hub.automation[req.market]
    try:
        auto.configure(req, hub.get_symbols_map(req.market))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "market": req.market, "automation": auto.config()}


@app.post("/api/kill-switch")
async def kill_switch(req: KillSwitchRequest):
    targets = ["crypto", "stocks"] if req.market == "all" else [req.market]
    closed_count = 0
    for m in targets:
        ledger = hub.get_ledger(m)
        if req.action == "trigger":
            closed = ledger.trigger_kill_switch(req.reason)
            for tr in closed:
                hub.persist_trade(m, tr)
            closed_count += len(closed)
        else:
            ledger.reset_kill_switch()
        hub.automation[m].save()
    return {
        "ok": True,
        "action": req.action,
        "market": req.market,
        "positions_closed": closed_count,
        "crypto": hub.crypto_ledger.stats_dict(),
        "stocks": hub.stocks_ledger.stats_dict(),
    }


@app.post("/api/trade/manual")
async def manual_trade(req: ManualTradeRequest):
    ledger = hub.get_ledger(req.market)
    sym = req.symbol.upper()

    # Optional live routing directly to Alpaca Paper / Live broker
    if req.execution_mode == "alpaca_paper":
        loop = asyncio.get_running_loop()

        def _submit_alpaca():
            client = AlpacaBrokerClient(paper=True)
            if not client.is_configured:
                raise ValueError("Alpaca API credentials are not configured in environment/.env")
            if req.market == "crypto" and req.side == "SHORT":
                raise ValueError("Alpaca Crypto is spot-only (LONG only). Use US Equities for SHORT or switch to Local Sim.")

            alpaca_sym = _to_alpaca_symbol(req.market, sym)
            notional = float(req.notional_usd or 2000.0)
            if req.market == "crypto":
                q = client.get_latest_crypto_quotes([alpaca_sym]).get(alpaca_sym)
                px = (q["mid"] if q else 0.0) or ledger.last_prices.get(sym, 0.0)
                if px <= 0:
                    raise ValueError(f"Unable to fetch live price for {alpaca_sym}")
                qty = round(notional / px, 4)
                tif = "gtc"
            else:
                q = client.get_latest_quotes([alpaca_sym]).get(alpaca_sym)
                px = (q["mid"] if q else 0.0) or ledger.last_prices.get(sym, 0.0)
                if px <= 0:
                    raise ValueError(f"Unable to fetch live price for {alpaca_sym}")
                qty = max(1, int(notional / px))
                tif = "day"

            order = client.submit_order(
                symbol=alpaca_sym,
                side="buy" if req.side == "LONG" else "sell",
                qty=qty,
                order_type="market",
                time_in_force=tif,
            )
            return {
                "ok": True,
                "execution_mode": "alpaca_paper",
                "broker": "alpaca",
                "alpaca_order": {
                    "id": order.get("id", ""),
                    "symbol": order.get("symbol", alpaca_sym),
                    "side": str(order.get("side", "")).upper(),
                    "qty": order.get("qty", str(qty)),
                    "status": order.get("status", ""),
                    "filled_avg_price": order.get("filled_avg_price"),
                    "est_price": round(px, 4),
                },
            }

        try:
            return await loop.run_in_executor(None, _submit_alpaca)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # Default: Local simulated PaperExecutionLedger (persisted to SQLite)
    snap = ledger.last_snapshots.get(sym)
    if snap is None:
        raise HTTPException(status_code=400, detail=f"No market data loaded yet for {sym}")
    snap = replace(snap, close=ledger.last_prices[sym])
    decision = SignalDecision(
        direction=1 if req.side == "LONG" else -1,
        confidence=1.0,
        stop_atr_mult=2.0,
        tp_atr_mult=3.5,
        reason="MANUAL_EXECUTION",
    )
    pos = ledger.open_position(sym, decision, snap)
    if pos is None:
        raise HTTPException(
            status_code=400,
            detail=ledger.last_block.get(sym) or "Order blocked by risk guardrails or open position already exists",
        )
    hub.persist_position(req.market, pos)
    return {"ok": True, "execution_mode": "local", "position": pos.to_dict()}


@app.post("/api/positions/{market}/{symbol}/close")
async def close_position(market: str, symbol: str, execution_mode: str = "local"):
    sym = symbol.upper()
    if execution_mode == "alpaca_paper":
        loop = asyncio.get_running_loop()

        def _close_alpaca():
            client = AlpacaBrokerClient(paper=True)
            if not client.is_configured:
                raise ValueError("Alpaca API credentials not configured")
            alpaca_sym = _to_alpaca_symbol(market, sym)
            res = client.close_position(alpaca_sym)
            return {"ok": True, "execution_mode": "alpaca_paper", "alpaca_close": res}

        try:
            return await loop.run_in_executor(None, _close_alpaca)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    ledger = hub.get_ledger(market)
    px = ledger.last_prices.get(sym)
    if px is None:
        raise HTTPException(status_code=404, detail=f"No price found for {sym}")
    tr = ledger.close_position(sym, px, reason="MANUAL_CLOSE")
    if tr is None:
        raise HTTPException(status_code=404, detail=f"No open position for {sym}")
    hub.persist_trade(market, tr)
    return {"ok": True, "execution_mode": "local", "trade": tr.to_dict()}


@app.post("/api/backtest")
async def run_backtest_endpoint(req: BacktestRequest):
    """Run an on-demand deterministic NautilusTrader Rust backtest from the Dashboard UI."""
    loop = asyncio.get_running_loop()

    def _exec():
        asset = AssetClassType(req.asset_class)
        df = hub.catalog.load_ohlcv(
            asset_class=asset,
            symbol=req.symbol,
            timeframe=req.timeframe,
            limit=req.bars,
            days=req.days,
            allow_synthetic_fallback=req.allow_synthetic,
        )
        settings = BacktestSettings(
            initial_capital=req.capital,
            asset_class=asset,
            bar_timeframe=req.timeframe,
            allow_shorting=req.allow_shorting,
            use_maker_entries=req.use_maker_entries,
        )
        runner = NautilusBacktestRunner(settings=settings)
        if req.strategy == "adaptive":
            rep = runner.run_adaptive_regime(
                symbol=req.symbol,
                df=df,
                asset_class=asset,
                timeframe=req.timeframe,
                include_telemetry=True,
            )
            return {"mode": "adaptive", "report": rep.summary_dict(), "telemetry_tail": rep.telemetry[-200:]}
        elif req.strategy == "carry_trend":
            deriv = {}
            if asset == AssetClassType.CRYPTO:
                fdf = fetch_funding_history(req.symbol, days=max(90, req.days))
                deriv = align_derivatives_to_ohlcv(df, fdf)
            rep = runner.run_crypto_carry_trend(
                symbol=req.symbol,
                df=df,
                timeframe=req.timeframe,
                derivatives_lookup=deriv,
                use_maker_entries=req.use_maker_entries,
                include_telemetry=True,
            )
            return {"mode": "carry_trend", "report": rep.summary_dict(), "telemetry_tail": rep.telemetry[-200:]}
        else:
            wf = runner.run_walk_forward_ml(
                symbol=req.symbol,
                df=df,
                asset_class=asset,
                timeframe=req.timeframe,
                n_folds=req.folds,
            )
            return {"mode": "ml_walkforward", "report": wf.__dict__}

    try:
        return await loop.run_in_executor(None, _exec)
    except Exception as exc:
        logger.exception("Backtest endpoint failed")
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/backtest/portfolio")
async def run_portfolio_backtest_endpoint(req: PortfolioBacktestRequest):
    """Run an on-demand Multi-Asset Cross-Sectional Portfolio backtest in ONE Nautilus engine."""
    loop = asyncio.get_running_loop()

    def _exec():
        asset = AssetClassType(req.asset_class)
        data_by_sym = {}
        deriv_by_sym = {}
        for sym in req.symbols:
            try:
                df = hub.catalog.load_ohlcv(
                    asset_class=asset,
                    symbol=sym,
                    timeframe=req.timeframe,
                    limit=req.bars,
                    days=req.days,
                    allow_synthetic_fallback=req.allow_synthetic,
                )
                data_by_sym[sym.upper()] = df
                if asset == AssetClassType.CRYPTO:
                    fdf = fetch_funding_history(sym, days=max(90, req.days))
                    if not fdf.empty:
                        deriv_by_sym[sym.upper()] = align_derivatives_to_ohlcv(df, fdf)
            except Exception as exc:
                logger.warning("Portfolio loader skipped %s: %s", sym, exc)

        settings = BacktestSettings(
            initial_capital=req.capital,
            asset_class=asset,
            bar_timeframe=req.timeframe,
            allow_shorting=req.allow_shorting,
            use_maker_entries=req.use_maker_rebalance,
        )
        runner = NautilusPortfolioRunner(settings=settings)
        if req.use_ml or req.walk_forward:
            wf = runner.run_walk_forward_portfolio(
                data_by_symbol=data_by_sym,
                asset_class=asset,
                timeframe=req.timeframe,
                derivatives_by_symbol=deriv_by_sym,
                n_folds=req.folds,
                top_k_long=req.top_k_long,
                bottom_k_short=req.bottom_k_short,
                rebalance_every_bars=req.rebalance_every_bars,
                use_maker_rebalance=req.use_maker_rebalance,
                allow_shorting=req.allow_shorting,
                ml_blend_weight=req.ml_blend_weight,
            )
            return {"mode": "portfolio_ml_wf", "report": wf}

        rep = runner.run_cross_sectional(
            data_by_symbol=data_by_sym,
            asset_class=asset,
            timeframe=req.timeframe,
            derivatives_by_symbol=deriv_by_sym,
            top_k_long=req.top_k_long,
            bottom_k_short=req.bottom_k_short,
            rebalance_every_bars=req.rebalance_every_bars,
            use_maker_rebalance=req.use_maker_rebalance,
            allow_shorting=req.allow_shorting,
        )
        return {"mode": "portfolio", "report": rep.to_dict()}

    try:
        return await loop.run_in_executor(None, _exec)
    except Exception as exc:
        logger.exception("Portfolio backtest endpoint failed")
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/live/brokers")
async def get_live_brokers_status():
    """Return Alpaca Paper/Live and Binance Testnet/Live connection & account status."""
    loop = asyncio.get_running_loop()

    def _check():
        alpaca = AlpacaBrokerClient()
        binance = BinanceTestnetClient()
        try:
            alp_acc = alpaca.get_account()
        except Exception as exc:
            alp_acc = {"connected": False, "error": str(exc)}
        try:
            bin_acc = binance.get_account()
        except Exception as exc:
            bin_acc = {"connected": False, "error": str(exc)}
        return {"alpaca": alp_acc, "binance": bin_acc}

    return await loop.run_in_executor(None, _check)


@app.post("/api/live/rebalance")
async def trigger_live_rebalance(req: LiveRebalanceRequest):
    """Run Alpaca Paper or Binance Testnet portfolio rebalance (dry-run by default)."""
    loop = asyncio.get_running_loop()

    def _run():
        if req.broker == "alpaca":
            return AlpacaLiveExecutor().reconcile_portfolio(
                symbols=req.symbols,
                timeframe=req.timeframe,
                top_k_long=req.top_k_long,
                use_ml=req.use_ml,
                dry_run=req.dry_run,
                refresh_data=not req.dry_run,
                allow_synthetic_fallback=req.allow_synthetic,
            )
        return BinanceLiveExecutor().reconcile_portfolio(
            symbols=req.symbols,
            timeframe=req.timeframe,
            top_k_long=req.top_k_long,
            use_ml=req.use_ml,
            dry_run=req.dry_run,
            refresh_data=not req.dry_run,
            allow_synthetic_fallback=req.allow_synthetic,
        )

    try:
        return await loop.run_in_executor(None, _run)
    except Exception as exc:
        logger.exception("Live rebalance failed")
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/live/emergency-flatten")
async def live_emergency_flatten():
    """Broker-level Emergency Kill Switch: cancel all orders & flatten live Alpaca & Binance accounts."""
    loop = asyncio.get_running_loop()

    def _flatten():
        return {
            "alpaca": AlpacaBrokerClient().emergency_flatten_all(),
            "binance": BinanceTestnetClient().emergency_flatten_all(),
        }

    return await loop.run_in_executor(None, _flatten)


async def _handle_ws(websocket: WebSocket, market: str):
    await websocket.accept()
    clients = hub.stock_clients if market == "stocks" else hub.crypto_clients
    client = FeedClient(websocket)
    try:
        await client.send(lambda: hub.build_payload(market))
        clients.add(client)
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            action = msg.get("action")
            if action in ("switch_symbol", "set_active") and msg.get("symbol"):
                sym = str(msg["symbol"]).upper()
                sym_map = hub.get_symbols_map(market)
                if sym in sym_map:
                    if market == "stocks":
                        hub.active_stock_symbol = sym
                    else:
                        hub.active_crypto_symbol = sym
            elif action in ("add_coin", "add_stock", "add_symbol") and msg.get("symbol"):
                await hub.add_symbol(market, str(msg["symbol"]))
            elif action == "remove_symbol" and msg.get("symbol"):
                hub.remove_symbol(market, str(msg["symbol"]))
            elif action in ("toggle_auto_trade", "set_auto_trade"):
                ledger = hub.get_ledger(market)
                enabled = not ledger.auto_trade_enabled if action == "toggle_auto_trade" else msg.get("enabled")
                if isinstance(enabled, bool) and not ledger.kill_switch_active:
                    try:
                        hub.automation[market].configure(
                            AutomationRequest(market=market, enabled=enabled), hub.get_symbols_map(market)
                        )
                    except ValueError as exc:
                        logger.warning("Paper automation change failed: %s", exc)
            elif action == "kill_switch":
                await kill_switch(KillSwitchRequest(market=market, reason=msg.get("reason", "Dashboard WS Kill Switch")))
            elif action == "reset_kill_switch":
                await kill_switch(KillSwitchRequest(market=market, action="reset"))
            elif action == "close_position" and msg.get("symbol"):
                sym = str(msg["symbol"]).upper()
                ledger = hub.get_ledger(market)
                px = ledger.last_prices.get(sym, 0.0)
                if px > 0:
                    tr = ledger.close_position(sym, px, reason="MANUAL_CLOSE")
                    if tr is not None:
                        hub.persist_trade(market, tr)
            await client.send(lambda: hub.build_payload(market))
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(client)


@app.websocket("/ws")
async def ws_default(websocket: WebSocket):
    await _handle_ws(websocket, "crypto")


@app.websocket("/ws/crypto")
async def ws_crypto(websocket: WebSocket):
    await _handle_ws(websocket, "crypto")


@app.websocket("/ws/stocks")
async def ws_stocks(websocket: WebSocket):
    await _handle_ws(websocket, "stocks")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
