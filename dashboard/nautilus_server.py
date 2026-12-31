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
import os
import sys
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional, Set

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn
import websockets

from dashboard.database import Database, TradeRecord as DBTradeRecord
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
from nautilus_engine.features.streaming import FeatureSnapshot
from nautilus_engine.live.alpaca_executor import AlpacaBrokerClient, AlpacaLiveExecutor
from nautilus_engine.live.binance_executor import BinanceLiveExecutor, BinanceTestnetClient
from nautilus_engine.live.node import PaperExecutionLedger
from nautilus_engine.strategies.adaptive_regime_strategy import AdaptiveRegimeConfig, AdaptiveRegimeStrategy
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


# =============================================================================
# SHARED MARKET ENGINE STATE
# =============================================================================

@dataclass
class SymbolFeedState:
    symbol: str
    candles: Deque[Dict[str, Any]] = field(default_factory=lambda: deque(maxlen=300))
    current_price: float = 0.0
    price_change_pct: float = 0.0
    open_price_ref: float = 0.0
    last_signal: Dict[str, Any] = field(
        default_factory=lambda: {"direction": 0, "confidence": 0.0, "reason": "Warming up", "regime": "warmup"}
    )
    indicators: Dict[str, Any] = field(default_factory=dict)


def _evaluate_adaptive_snapshot(snap: FeatureSnapshot, cfg: AdaptiveRegimeConfig) -> SignalDecision:
    """Stateless wrapper sharing exact AdaptiveRegimeStrategy decision logic."""
    # Reuse exact strategy decision rules without needing a full TradingNode actor
    strat = AdaptiveRegimeStrategy.__new__(AdaptiveRegimeStrategy)
    strat.cfg = cfg
    return AdaptiveRegimeStrategy.evaluate_signal(strat, snap)


class UnifiedMarketHub:
    """
    Manages both Crypto (Binance live WS) and US Equities (Alpaca/Finnhub/Yahoo)
    simultaneously inside one process with unified risk guardrails & persistence.
    """

    def __init__(self):
        self.settings = get_settings()
        self.catalog = MarketDataCatalog()
        self.db = Database(db_path=str(self.settings.database_path))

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

        self.crypto_clients: Set[WebSocket] = set()
        self.stock_clients: Set[WebSocket] = set()

        self._strategy_cfg = AdaptiveRegimeConfig(
            instrument_id="BTCUSDT.BINANCE",
            bar_type="BTCUSDT.BINANCE-1-MINUTE-LAST-EXTERNAL",
        )
        self._tasks: List[asyncio.Task] = []
        self._crypto_ws: Optional[Any] = None
        self._running = False
        self._started_at = datetime.now(timezone.utc)

    def get_ledger(self, market: str) -> PaperExecutionLedger:
        return self.stocks_ledger if market == "stocks" else self.crypto_ledger

    def get_symbols_map(self, market: str) -> Dict[str, SymbolFeedState]:
        return self.stock_symbols if market == "stocks" else self.crypto_symbols

    async def start(self) -> None:
        self._running = True
        self._tasks.append(asyncio.create_task(self._preload_and_stream_crypto()))
        self._tasks.append(asyncio.create_task(self._preload_and_poll_stocks()))
        self._tasks.append(asyncio.create_task(self._broadcast_loop()))
        logger.info("UnifiedMarketHub background feeds started")

    async def stop(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    def _ingest_bar(
        self,
        market: str,
        symbol: str,
        o: float,
        h: float,
        l: float,
        c: float,
        v: float,
        ts_ns: int,
        allow_trading: bool = True,
    ) -> None:
        ledger = self.get_ledger(market)
        sym_map = self.get_symbols_map(market)
        sym = symbol.upper()
        if sym not in sym_map:
            sym_map[sym] = SymbolFeedState(symbol=sym)
        state = sym_map[sym]

        eval_fn = (lambda s: _evaluate_adaptive_snapshot(s, self._strategy_cfg)) if allow_trading else None
        prev_trade_count = len(ledger.trades)
        res = ledger.on_bar(sym, o, h, l, c, v, ts_ns, evaluate_fn=eval_fn)
        snap: FeatureSnapshot = res["snapshot"]
        decision: SignalDecision = res["decision"]

        # Persist any newly completed trade to SQLite
        if len(ledger.trades) > prev_trade_count:
            for tr in ledger.trades[prev_trade_count:]:
                try:
                    self.db.insert_trade(
                        DBTradeRecord(
                            trade_id=tr.id,
                            symbol=tr.symbol,
                            side=tr.side,
                            entry_price=tr.entry_price,
                            exit_price=tr.exit_price,
                            size=tr.qty,
                            pnl=tr.net_pnl,
                            fees=tr.fees,
                            reason=tr.reason,
                            entry_time=tr.timestamp,
                            exit_time=tr.timestamp,
                        )
                    )
                except Exception as exc:
                    logger.debug("SQLite trade persist skipped: %s", exc)

        if state.open_price_ref <= 0:
            state.open_price_ref = o
        state.current_price = c
        state.price_change_pct = ((c - state.open_price_ref) / max(state.open_price_ref, 1e-9)) * 100.0
        ind = snap.to_dashboard_dict()
        state.indicators = ind
        state.last_signal = {
            "direction": decision.direction,
            "confidence": round(decision.confidence, 3),
            "reason": decision.reason or f"Regime: {snap.regime.value}",
            "regime": snap.regime.value,
        }

        ts_sec = int(ts_ns // 1_000_000_000) if ts_ns > 0 else int(datetime.now(timezone.utc).timestamp())
        dt_str = datetime.fromtimestamp(ts_sec, tz=timezone.utc).strftime("%H:%M:%S")
        candle_payload = {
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
        }
        if state.candles and state.candles[-1].get("timestamp") == ts_sec:
            state.candles[-1] = candle_payload
        else:
            state.candles.append(candle_payload)

    async def _preload_and_stream_crypto(self) -> None:
        """Preload historical 1m klines then connect to free Binance public WebSocket."""
        loop = asyncio.get_running_loop()
        for sym in list(self.crypto_symbols.keys()):
            try:
                df = await loop.run_in_executor(
                    None,
                    lambda s=sym: fetch_binance_klines(s, timeframe="1m", limit=180),
                )
                for ts, row in df.iterrows():
                    self._ingest_bar(
                        "crypto",
                        sym,
                        float(row["open"]),
                        float(row["high"]),
                        float(row["low"]),
                        float(row["close"]),
                        float(row["volume"]),
                        int(ts.value),
                        allow_trading=False,  # Warmup only; don't back-fill fake historical orders
                    )
                logger.info("Preloaded %d 1m crypto bars for %s", len(df), sym)
            except Exception as exc:
                logger.warning("Crypto preload failed for %s: %s", sym, exc)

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
                        data = msg.get("data", msg)
                        k = data.get("k")
                        if not k:
                            continue
                        sym = str(k["s"]).upper()
                        self._ingest_bar(
                            "crypto",
                            sym,
                            float(k["o"]),
                            float(k["h"]),
                            float(k["l"]),
                            float(k["c"]),
                            float(k["v"]),
                            int(k["t"]) * 1_000_000,
                            allow_trading=bool(k.get("x", False)),  # Trade on closed 1m bar
                        )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Binance WS reconnecting in 3s (%s)", exc)
                await asyncio.sleep(3)
            finally:
                self._crypto_ws = None

    async def add_symbol(self, market: str, symbol: str) -> str:
        """Dynamically add a crypto pair or US equity ticker and preload its historical bars."""
        sym = symbol.strip().upper()
        if market == "crypto" and not sym.endswith("USDT"):
            sym = f"{sym}USDT"
        sym_map = self.get_symbols_map(market)
        if sym not in sym_map:
            sym_map[sym] = SymbolFeedState(symbol=sym)

        loop = asyncio.get_running_loop()
        try:
            if market == "crypto":
                df = await loop.run_in_executor(
                    None, lambda s=sym: fetch_binance_klines(s, timeframe="1m", limit=180)
                )
            else:
                df = await loop.run_in_executor(
                    None, lambda s=sym: fetch_equity_bars(s, timeframe="5m", days=5)
                )
                df = df.tail(180)
            for ts, row in df.iterrows():
                self._ingest_bar(
                    market,
                    sym,
                    float(row["open"]),
                    float(row["high"]),
                    float(row["low"]),
                    float(row["close"]),
                    float(row["volume"]),
                    int(ts.value),
                    allow_trading=False,
                )
            logger.info("Dynamically preloaded %d bars for %s (%s)", len(df), sym, market)
        except Exception as exc:
            logger.warning("Dynamic preload failed for %s (%s): %s", sym, market, exc)

        if market == "stocks":
            self.active_stock_symbol = sym
        else:
            self.active_crypto_symbol = sym
            # Trigger Binance combined stream reconnect so live klines include the new pair
            if self._crypto_ws is not None:
                try:
                    await self._crypto_ws.close()
                except Exception:
                    pass
        return sym

    def remove_symbol(self, market: str, symbol: str) -> None:
        sym = symbol.strip().upper()
        sym_map = self.get_symbols_map(market)
        if len(sym_map) <= 1 or sym not in sym_map:
            return
        del sym_map[sym]
        if market == "stocks" and self.active_stock_symbol == sym:
            self.active_stock_symbol = next(iter(sym_map.keys()))
        elif market != "stocks" and self.active_crypto_symbol == sym:
            self.active_crypto_symbol = next(iter(sym_map.keys()))

    async def _preload_and_poll_stocks(self) -> None:
        """Load US Equities bars (Alpaca free IEX or Yahoo Finance) and refresh periodically."""
        loop = asyncio.get_running_loop()
        first_run = True
        while self._running:
            for sym in list(self.stock_symbols.keys()):
                try:
                    df = await loop.run_in_executor(
                        None,
                        lambda s=sym: fetch_equity_bars(s, timeframe="5m", days=5),
                    )
                    if first_run:
                        for ts, row in df.tail(180).iterrows():
                            self._ingest_bar(
                                "stocks",
                                sym,
                                float(row["open"]),
                                float(row["high"]),
                                float(row["low"]),
                                float(row["close"]),
                                float(row["volume"]),
                                int(ts.value),
                                allow_trading=False,
                            )
                    elif not df.empty:
                        ts = df.index[-1]
                        row = df.iloc[-1]
                        self._ingest_bar(
                            "stocks",
                            sym,
                            float(row["open"]),
                            float(row["high"]),
                            float(row["low"]),
                            float(row["close"]),
                            float(row["volume"]),
                            int(ts.value),
                            allow_trading=True,
                        )
                except Exception as exc:
                    logger.debug("Stock feed refresh skipped for %s: %s", sym, exc)
            first_run = False
            await asyncio.sleep(60)

    def build_payload(self, market: str) -> Dict[str, Any]:
        """Build unified WebSocket state payload backward-compatible with React dashboard."""
        ledger = self.get_ledger(market)
        sym_map = self.get_symbols_map(market)
        stats = ledger.stats_dict()
        active_sym = self.active_stock_symbol if market == "stocks" else self.active_crypto_symbol

        coins_payload: Dict[str, Any] = {}
        for sym, st in sym_map.items():
            pos = ledger.positions.get(sym)
            sig_dir_num = st.last_signal.get("direction", 0)
            sig_dir_str = "BUY" if sig_dir_num > 0 else ("SELL" if sig_dir_num < 0 else "HOLD")
            coins_payload[sym] = {
                "symbol": sym,
                "price": round(st.current_price, 6),
                "change_pct": round(st.price_change_pct, 2),
                "price_change_pct": round(st.price_change_pct, 2),
                "candles": list(st.candles),
                "indicators": st.indicators,
                "signal": st.last_signal,
                "signal_direction": sig_dir_str,
                "signal_confidence": st.last_signal.get("confidence", 0.0),
                "positions": [pos.to_dict()] if pos else [],
                "auto_trade_enabled": ledger.auto_trade_enabled and not ledger.kill_switch_active,
            }

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "connected": True,
            "engine": "NautilusTrader-Hybrid",
            "market_type": market,
            "market_open": True,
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
            "can_trade": not stats["kill_switch_active"],
            "next_trade_in": 0,
            "equity_curve": ledger.equity_curve[-200:],
            "coins": coins_payload,
            "trades": [t.to_dict() for t in ledger.trades[-50:]][::-1],
        }

    async def _broadcast_loop(self) -> None:
        while self._running:
            for market, clients in (("crypto", self.crypto_clients), ("stocks", self.stock_clients)):
                if not clients:
                    continue
                payload = json.dumps(self.build_payload(market))
                dead = []
                for ws in list(clients):
                    try:
                        await ws.send_text(payload)
                    except Exception:
                        dead.append(ws)
                for ws in dead:
                    clients.discard(ws)
            await asyncio.sleep(1.0)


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


@app.get("/api/status")
async def get_status():
    return {
        "status": "online",
        "engine": "NautilusTrader-Hybrid",
        "uptime_seconds": int((datetime.now(timezone.utc) - hub._started_at).total_seconds()),
        "crypto": hub.crypto_ledger.stats_dict(),
        "stocks": hub.stocks_ledger.stats_dict(),
        "indicators_count": 32,
    }


@app.get("/api/indicators")
async def list_indicators():
    """Return all unlimited free O(1) NautilusTrader indicators available to strategies & UI."""
    return {
        "provider": "NautilusTrader Compiled O(1) Indicators (Unlimited & Free)",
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
        ],
        "oscillators": ["rsi_14", "macd", "macd_signal", "macd_hist", "stoch_k", "stoch_d", "cci_20", "roc_10", "atr_14", "efficiency_ratio", "vol_ratio", "return_zscore_20", "volume_zscore_20", "bar_imbalance"],
    }


@app.post("/api/kill-switch")
async def kill_switch(req: KillSwitchRequest):
    targets = ["crypto", "stocks"] if req.market == "all" else [req.market]
    closed_count = 0
    for m in targets:
        ledger = hub.get_ledger(m)
        if req.action == "trigger":
            closed = ledger.trigger_kill_switch(req.reason)
            closed_count += len(closed)
        else:
            ledger.reset_kill_switch()
            ledger.auto_trade_enabled = True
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
    snap = ledger.last_snapshots.get(sym)
    if snap is None:
        raise HTTPException(status_code=400, detail=f"No market data loaded yet for {sym}")
    decision = SignalDecision(
        direction=1 if req.side == "LONG" else -1,
        confidence=1.0,
        stop_atr_mult=2.0,
        tp_atr_mult=3.5,
        reason="MANUAL_EXECUTION",
    )
    pos = ledger.open_position(sym, decision, snap)
    if pos is None:
        raise HTTPException(status_code=400, detail="Order blocked by risk guardrails or open position already exists")
    return {"ok": True, "position": pos.to_dict()}


@app.post("/api/positions/{market}/{symbol}/close")
async def close_position(market: str, symbol: str):
    ledger = hub.get_ledger(market)
    sym = symbol.upper()
    px = ledger.last_prices.get(sym)
    if px is None:
        raise HTTPException(status_code=404, detail=f"No price found for {sym}")
    tr = ledger.close_position(sym, px, reason="MANUAL_CLOSE")
    if tr is None:
        raise HTTPException(status_code=404, detail=f"No open position for {sym}")
    return {"ok": True, "trade": tr.to_dict()}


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
    clients.add(websocket)
    try:
        await websocket.send_text(json.dumps(hub.build_payload(market)))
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
            elif action == "toggle_auto_trade":
                ledger = hub.get_ledger(market)
                if not ledger.kill_switch_active:
                    ledger.auto_trade_enabled = not ledger.auto_trade_enabled
            elif action == "kill_switch":
                hub.get_ledger(market).trigger_kill_switch(msg.get("reason", "Dashboard WS Kill Switch"))
            elif action == "reset_kill_switch":
                ledger = hub.get_ledger(market)
                ledger.reset_kill_switch()
                ledger.auto_trade_enabled = True
            elif action == "close_position" and msg.get("symbol"):
                sym = str(msg["symbol"]).upper()
                ledger = hub.get_ledger(market)
                px = ledger.last_prices.get(sym, 0.0)
                if px > 0:
                    ledger.close_position(sym, px, reason="MANUAL_CLOSE")
            await websocket.send_text(json.dumps(hub.build_payload(market)))
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(websocket)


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
