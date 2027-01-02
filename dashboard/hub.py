"""
Market state behind the dashboard: live feeds, indicators and paper ledgers.

One `UnifiedMarketHub` serves crypto and US equities. It has no broker
connection, and persists paper trades and positions to SQLite.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional, Set
from uuid import uuid4

import websockets

from dashboard.automation import NATIVE_SECONDS, NS, PaperAutomation
from dashboard.candles import build_candle_payload
from dashboard.database import Database, PositionRecord as DBPositionRecord, TradeRecord as DBTradeRecord
from dashboard.stream import FeedClient
from nautilus_engine.config import (
    AssetClassType,
    CRYPTO_FUTURES_COSTS,
    US_EQUITIES_COSTS,
    get_settings,
)
from nautilus_engine.data.catalog import MarketDataCatalog, fetch_binance_klines, fetch_equity_bars
from nautilus_engine.live.paper import PaperExecutionLedger, PaperPosition, PaperTrade
from nautilus_engine.strategies.adaptive_regime_strategy import AdaptiveRegimeConfig
from nautilus_engine.trading import BracketState

logger = logging.getLogger(__name__)

# Closed bars loaded per symbol at startup, enough for EMA-200 to settle
PRELOAD_BARS = 260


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
        bracket = pos.bracket
        best_long = bracket.best_price if pos.direction > 0 else pos.entry_price
        best_short = bracket.best_price if pos.direction < 0 else pos.entry_price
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
                    highest_price=best_long,
                    lowest_price=best_short,
                    initial_stop_loss=pos.entry_price - pos.direction * bracket.initial_risk,
                    trailing_active=bracket.trailing_active,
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
                monitor = ledger.equity_monitor
                monitor.peak_equity = max(monitor.peak_equity, ledger.cash)
                monitor.day_start_equity = ledger.cash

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
                direction = 1 if str(prec.side).upper() == "LONG" else -1
                entry_price = float(prec.entry_price)
                best_price = prec.highest_price if direction > 0 else prec.lowest_price
                ledger.positions[sym] = PaperPosition(
                    id=pos_id,
                    symbol=sym,
                    qty=float(prec.size),
                    bracket=BracketState(
                        direction=direction,
                        entry_price=entry_price,
                        stop_price=float(prec.stop_loss),
                        target_price=float(prec.take_profit),
                        initial_risk=max(abs(entry_price - float(prec.initial_stop_loss or prec.stop_loss)), 1e-6),
                        best_price=float(best_price or entry_price),
                        bars_held=prec.bars_held,
                        trailing_active=bool(prec.trailing_active),
                    ),
                    entry_time=str(prec.entry_time),
                    entry_fee=prec.entry_fee,
                    reason=prec.entry_reason or "Restored position",
                    source=prec.source,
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
            from nautilus_engine.ml.foundation_models import (
                CHRONOS3_MODELS,
                TIMESFM_MODELS,
                get_foundation_manager,
            )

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
                    mgr.load_chronos3(hw.recommended_chronos_size)
                    hf_id = CHRONOS3_MODELS[hw.recommended_chronos_size]["hf_id"]
                    alloc_mb, total_mb = self._read_vram_mb()
                    self.gpu_boot.update({
                        "chronos3_loaded": True,
                        "chronos3_id": hf_id,
                        "vram_allocated_mb": alloc_mb,
                        "vram_total_mb": total_mb,
                        "progress": 65,
                        "message": f"Loaded {hf_id} ({alloc_mb:.0f} MB VRAM)",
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
                    mgr.load_timesfm(hw.recommended_timesfm_version)
                    hf_id = TIMESFM_MODELS[hw.recommended_timesfm_version]["hf_id"]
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
            candle = build_candle_payload(o, h, l, c, v, ts_ns, state.indicators)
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
        limit = max(PRELOAD_BARS, 60 * auto.interval // auto.native)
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
            "automation": {
                **auto.config(),
                "native_timeframe": f"{auto.native // 60}m",
                "max_holding_bars": ledger.exit_policy.max_holding_bars,
            },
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
