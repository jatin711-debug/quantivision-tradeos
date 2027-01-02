"""
Endpoints that reach a broker account: status, rebalance and emergency flatten.

Paper trading inside the dashboard never goes through this module.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List

from fastapi import APIRouter, HTTPException

from dashboard.schemas import LiveRebalanceRequest
from nautilus_engine.config import get_settings
from nautilus_engine.live.alpaca_executor import NOT_CONFIGURED, AlpacaBrokerClient, AlpacaLiveExecutor
from nautilus_engine.live.binance_executor import BinanceLiveExecutor, BinanceTestnetClient
from nautilus_engine.live.broker import BrokerError
from nautilus_engine.live.planning import RebalanceAborted
from nautilus_engine.live.reconcile import LIVE_GATE, RebalanceRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/live", tags=["live"])

EXECUTORS = {"alpaca": AlpacaLiveExecutor, "binance": BinanceLiveExecutor}


def default_basket(broker: str) -> List[str]:
    settings = get_settings()
    return settings.default_equity_symbols if broker == "alpaca" else settings.default_crypto_symbols


@router.get("/brokers")
def broker_status() -> Dict[str, Any]:
    """Connection and account summary of both brokers."""
    def account(client: Any) -> Dict[str, Any]:
        try:
            return client.get_account()
        except Exception as exc:
            return {"connected": False, "error": str(exc)}

    return {"alpaca": account(AlpacaBrokerClient()), "binance": account(BinanceTestnetClient())}


@router.get("/alpaca/state")
def alpaca_state() -> Dict[str, Any]:
    """Alpaca account summary, open positions and open orders."""
    client = AlpacaBrokerClient()
    disconnected = {"connected": False, "account": None, "positions": [], "open_orders": []}
    if not client.is_configured:
        return {**disconnected, "mode": client.mode, "reason": NOT_CONFIGURED}
    try:
        account = client.get_account()
        return {
            "connected": True,
            "mode": account["mode"],
            "account": account,
            "positions": list(client.list_positions().values()),
            "open_orders": [_order_row(order) for order in client.list_orders(status="open")],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        return {**disconnected, "error": str(exc)}


@router.post("/rebalance")
def rebalance(req: LiveRebalanceRequest) -> Dict[str, Any]:
    """Plan a portfolio rebalance, and send the orders when `dry_run` is false."""
    request = RebalanceRequest(
        symbols=tuple(req.symbols or default_basket(req.broker)),
        timeframe=req.timeframe,
        top_k_long=req.top_k_long,
        bottom_k_short=req.bottom_k_short,
        allow_shorting=req.allow_shorting,
        use_ml=req.use_ml,
        dry_run=req.dry_run,
        refresh_data=not req.dry_run,
        allow_synthetic=req.allow_synthetic,
        liquidate_unlisted=req.liquidate_unlisted,
    )
    try:
        return EXECUTORS[req.broker]().reconcile_portfolio(request)
    except RebalanceAborted as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except BrokerError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Live rebalance failed")
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/emergency-flatten")
def emergency_flatten() -> Dict[str, Any]:
    """
    Cancel all orders and close all positions at every configured broker.

    `ok` is true only when at least one broker is configured and all of them
    accepted everything. One broker failing never stops the other.
    """
    with LIVE_GATE.flatten():
        results = {
            "alpaca": _flatten(lambda: AlpacaBrokerClient().emergency_flatten_all()),
            "binance": _flatten(lambda: BinanceTestnetClient().emergency_flatten_all()),
        }
    configured = [r for r in results.values() if r.get("configured", True)]
    return {"ok": bool(configured) and all(r["ok"] for r in configured), **results}


def submit_alpaca_paper_order(
    market: str, symbol: str, side: str, notional_usd: float, last_price: float,
) -> Dict[str, Any]:
    """Market order on the Alpaca paper account, sized from a dollar amount."""
    client = _paper_client()
    if market == "crypto" and side == "SHORT":
        raise ValueError(
            "Alpaca Crypto is spot-only (LONG only). Use US Equities for SHORT or switch to Local Sim."
        )
    is_crypto = market == "crypto"
    alpaca_symbol = to_alpaca_symbol(market, symbol)
    fetch = client.get_latest_crypto_quotes if is_crypto else client.get_latest_quotes
    quote = fetch([alpaca_symbol]).get(alpaca_symbol)
    price = quote["mid"] if quote else last_price
    if price <= 0:
        raise ValueError(f"Unable to fetch live price for {alpaca_symbol}")
    qty = round(notional_usd / price, 4) if is_crypto else int(notional_usd / price)
    if qty <= 0:
        raise ValueError(f"${notional_usd:,.2f} is less than one tradable unit of {alpaca_symbol} at ${price:,.2f}")

    order = client.submit_order(
        symbol=alpaca_symbol,
        side="buy" if side == "LONG" else "sell",
        qty=qty,
        order_type="market",
        time_in_force="gtc" if is_crypto else "day",
    )
    return {
        "ok": True,
        "execution_mode": "alpaca_paper",
        "broker": "alpaca",
        "alpaca_order": {
            "id": order.get("id", ""),
            "symbol": order.get("symbol", alpaca_symbol),
            "side": str(order.get("side", "")).upper(),
            "qty": order.get("qty", str(qty)),
            "status": order.get("status", ""),
            "filled_avg_price": order.get("filled_avg_price"),
            "est_price": round(price, 4),
        },
    }


def close_alpaca_paper_position(market: str, symbol: str) -> Dict[str, Any]:
    result = _paper_client().close_position(to_alpaca_symbol(market, symbol))
    return {"ok": True, "execution_mode": "alpaca_paper", "alpaca_close": result}


def to_alpaca_symbol(market: str, symbol: str) -> str:
    """Alpaca quotes crypto in dollars: BTCUSDT, BTCUSD and BTC all become BTC/USD."""
    sym = symbol.strip().upper()
    if market != "crypto" or "/" in sym:
        return sym
    for suffix in ("USDT", "USD"):
        if sym.endswith(suffix) and len(sym) > len(suffix):
            return f"{sym[:-len(suffix)]}/USD"
    return f"{sym}/USD"


def _paper_client() -> AlpacaBrokerClient:
    client = AlpacaBrokerClient(paper=True)
    if not client.is_configured:
        raise ValueError(NOT_CONFIGURED)
    return client


def _flatten(close_everything: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    try:
        return close_everything()
    except Exception as exc:
        logger.exception("Emergency flatten failed")
        return {"ok": False, "reason": str(exc)}


def _order_row(order: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": order.get("id", ""),
        "symbol": order.get("symbol", ""),
        "side": str(order.get("side", "")).upper(),
        "qty": float(order.get("qty") or 0.0),
        "order_type": order.get("type", ""),
        "limit_price": float(order["limit_price"]) if order.get("limit_price") else None,
        "status": order.get("status", ""),
        "created_at": order.get("created_at", ""),
    }
