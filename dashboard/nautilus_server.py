"""
Dashboard API: FastAPI application, paper trading endpoints and live feeds.

- `hub`         market feeds, indicators and paper ledgers
- `research`    chart history, forecasts and backtests
- `broker_api`  endpoints that reach a broker account
- `security`    who may connect

Usage:
    python dashboard/nautilus_server.py
    # http://127.0.0.1:8000, feeds at /ws/crypto and /ws/stocks
"""

from __future__ import annotations

import json
import logging
import os
import sys
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from dashboard import broker_api, research
from dashboard.automation import AutomationRequest
from dashboard.hub import UnifiedMarketHub
from dashboard.schemas import (
    BacktestRequest,
    ChartTimeframe,
    ExecutionMode,
    ForecastRequest,
    KillSwitchRequest,
    ManualTradeRequest,
    Market,
    PortfolioBacktestRequest,
)
from dashboard.security import FEED_PROTOCOL, AccessControl, parse_origins
from dashboard.stream import FeedClient
from nautilus_engine.config import get_settings
from nautilus_engine.trading import SignalDecision

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("nautilus_dashboard")

FRONTEND_BUILD = Path(__file__).resolve().parent / "frontend" / "dist"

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

# The last middleware added runs first. CORS goes outside access control, so it
# can answer preflight requests, which carry no token.
_allowed_origins = parse_origins(get_settings().dashboard_allowed_origins)
app.add_middleware(
    AccessControl, token=get_settings().dashboard_api_token, allowed_origins=_allowed_origins,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(_allowed_origins),
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(broker_api.router)


@contextmanager
def reporting_errors(action: str) -> Iterator[None]:
    """Turn a failed job into a 400 that tells the user what went wrong."""
    try:
        yield
    except Exception as exc:
        logger.exception("%s failed", action)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =============================================================================
# STATUS
# =============================================================================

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


# =============================================================================
# RESEARCH
# =============================================================================

@app.get("/api/candles/{market}/{symbol}")
def get_historical_candles(
    market: Market,
    symbol: str,
    timeframe: ChartTimeframe = "15m",
    days: int = 7,
    max_bars: int = 1500,
    refresh: bool = False,
    allow_synthetic: bool = False,
):
    """Candles for any crypto or equity symbol, with all indicators attached."""
    with reporting_errors(f"Candle history for {symbol}"):
        return research.candle_history(
            hub.catalog,
            market,
            research.normalize_symbol(market, symbol),
            timeframe,
            days=max(1, min(365, days)),
            max_bars=max(100, min(3000, max_bars)),
            refresh=refresh,
            allow_synthetic=allow_synthetic,
        )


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
def run_foundation_forecast(req: ForecastRequest):
    """Quantile forecast and sizing metrics from Chronos-3, TimesFM 3.0 or both."""
    with reporting_errors(f"Forecast for {req.symbol}"):
        return research.forecast(hub.catalog, req)


@app.post("/api/backtest")
def run_backtest_endpoint(req: BacktestRequest):
    """Backtest one symbol on the NautilusTrader engine."""
    with reporting_errors(f"Backtest of {req.symbol}"):
        return research.backtest(hub.catalog, req)


@app.post("/api/backtest/portfolio")
def run_portfolio_backtest_endpoint(req: PortfolioBacktestRequest):
    """Backtest a cross-sectional portfolio in one NautilusTrader engine."""
    with reporting_errors("Portfolio backtest"):
        return research.portfolio_backtest(hub.catalog, req)


# =============================================================================
# PAPER TRADING
# =============================================================================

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
    """Open a position in the local simulation, or on the Alpaca paper account."""
    ledger = hub.get_ledger(req.market)
    sym = req.symbol.upper()

    if req.execution_mode == "alpaca_paper":
        if req.notional_usd is None:
            raise HTTPException(status_code=422, detail="Alpaca orders need an explicit notional_usd")
        with reporting_errors(f"Alpaca order for {sym}"):
            return await run_in_threadpool(
                broker_api.submit_alpaca_paper_order,
                req.market, sym, req.side, req.notional_usd, ledger.last_prices.get(sym, 0.0),
            )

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
async def close_position(market: Market, symbol: str, execution_mode: ExecutionMode = "local"):
    sym = symbol.upper()
    if execution_mode == "alpaca_paper":
        with reporting_errors(f"Alpaca close of {sym}"):
            return await run_in_threadpool(broker_api.close_alpaca_paper_position, market, sym)

    ledger = hub.get_ledger(market)
    px = ledger.last_prices.get(sym)
    if px is None:
        raise HTTPException(status_code=404, detail=f"No price found for {sym}")
    tr = ledger.close_position(sym, px, reason="MANUAL_CLOSE")
    if tr is None:
        raise HTTPException(status_code=404, detail=f"No open position for {sym}")
    hub.persist_trade(market, tr)
    return {"ok": True, "execution_mode": "local", "trade": tr.to_dict()}


# =============================================================================
# LIVE FEEDS
# =============================================================================

async def _handle_ws(websocket: WebSocket, market: str):
    offered = websocket.scope.get("subprotocols", [])
    await websocket.accept(subprotocol=FEED_PROTOCOL if FEED_PROTOCOL in offered else None)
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


# Serve the built web dashboard from the same origin. Mounted last, so that it
# only answers paths no route above has claimed.
if FRONTEND_BUILD.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_BUILD, html=True), name="dashboard")


if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run(app, host=settings.dashboard_host, port=settings.dashboard_port)
