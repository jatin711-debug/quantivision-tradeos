"""
Alpaca Paper & Live execution for US equities and spot crypto.

`AlpacaBrokerClient` is the REST client, `AlpacaLiveExecutor` the portfolio
reconciler built on it. The live endpoint moves real money and additionally
requires TRADING_MODE=live for rebalances.

Coins are written as pairs ("BTC/USD"), which is how this module tells them from
stocks. Equity strategies leave coins in the account alone. To trade them as
well, use `AlpacaMultiAssetClient`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Collection, Dict, List, Optional, Union
from urllib.parse import quote

import requests

from nautilus_engine.config import AssetClassType, get_settings
from nautilus_engine.live.broker import (
    BrokerError,
    BrokerUnreachable,
    Holding,
    OrderIntent,
    Quote,
    SymbolRules,
    plain,
    wait_until,
)
from nautilus_engine.live.reconcile import PortfolioReconciler

NOT_CONFIGURED = "Alpaca credentials are not configured"
MAX_LISTED_ORDERS = 500

# Coins trade around the clock, so Alpaca has no "day" orders for them
CRYPTO_TIME_IN_FORCE = "gtc"

# Entries are sized in whole shares. Fractional holdings can still be closed in full.
EQUITY_RULES = SymbolRules(
    tick_size=Decimal("0.01"), qty_step=Decimal(1), min_notional=1.0, fractional_close=True,
)
# Dry runs only. Live runs ask Alpaca for each coin's own increments.
OFFLINE_CRYPTO_RULES = SymbolRules(
    tick_size=Decimal("0.01"), qty_step=Decimal("0.0001"), min_qty=Decimal("0.0001"),
    min_notional=1.0, fractional_close=True,
)


class AlpacaBrokerClient:
    """REST client for the Alpaca trading and market data APIs."""

    broker = "alpaca"
    asset_class = AssetClassType.EQUITIES
    supports_shorting = True
    supports_reversal = False       # Alpaca rejects an order larger than the position it closes

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        paper: Optional[bool] = None,
        timeout: float = 10.0,
    ):
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.alpaca_api_key
        self.api_secret = api_secret if api_secret is not None else settings.alpaca_api_secret
        self.paper = settings.alpaca_paper if paper is None else paper
        self.data_feed = settings.alpaca_data_feed
        self.timeout = timeout

        self.trading_url = (
            "https://paper-api.alpaca.markets" if self.paper else "https://api.alpaca.markets"
        )
        self.data_url = "https://data.alpaca.markets"

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_secret)

    @property
    def is_real_money(self) -> bool:
        return not self.paper

    @property
    def mode(self) -> str:
        return "paper" if self.paper else "live"

    # ------------------------------------------------------------------
    # Account state
    # ------------------------------------------------------------------

    def get_account(self) -> Dict[str, Any]:
        if not self.is_configured:
            return {"connected": False, "mode": self.mode, "reason": NOT_CONFIGURED}
        d = self._trading("GET", "/v2/account")
        equity = float(d.get("equity", 0.0))
        last_equity = float(d.get("last_equity", equity) or equity)
        day_pnl = equity - last_equity
        return {
            "connected": True,
            "mode": self.mode,
            "account_number": d.get("account_number", ""),
            "status": d.get("status", ""),
            "equity": round(equity, 2),
            "day_start_equity": last_equity,
            "cash": round(float(d.get("cash", 0.0)), 2),
            "buying_power": round(float(d.get("buying_power", 0.0)), 2),
            "day_pnl": round(day_pnl, 2),
            "day_pnl_pct": round((day_pnl / max(last_equity, 1e-9)) * 100.0, 2),
            "trading_blocked": bool(d.get("trading_blocked", False)),
        }

    def list_positions(self) -> Dict[str, Dict[str, Any]]:
        if not self.is_configured:
            return {}
        return {
            str(p["symbol"]).upper(): {
                "symbol": str(p["symbol"]).upper(),
                "asset_class": p.get("asset_class", "us_equity"),
                "qty": float(p["qty"]),
                "side": str(p["side"]).upper(),
                "avg_entry_price": float(p["avg_entry_price"]),
                "current_price": float(p["current_price"]),
                "market_value": float(p["market_value"]),
                "unrealized_pl": float(p["unrealized_pl"]),
            }
            for p in self._trading("GET", "/v2/positions")
        }

    def holdings(self) -> Dict[str, Holding]:
        return {
            symbol: Holding(
                symbol, p["qty"], p["current_price"], tradable=p["asset_class"] == "us_equity",
            )
            for symbol, p in self.list_positions().items()
        }

    def symbol_rules(self, symbols: List[str]) -> Dict[str, SymbolRules]:
        return {s: self._crypto_rules(s) if is_pair(s) else EQUITY_RULES for s in symbols}

    def offline_symbol_rules(self, symbols: List[str]) -> Dict[str, SymbolRules]:
        return {s: OFFLINE_CRYPTO_RULES if is_pair(s) else EQUITY_RULES for s in symbols}

    def _crypto_rules(self, pair: str) -> SymbolRules:
        asset = self._trading("GET", f"/v2/assets/{quote(pair, safe='')}")
        if not asset.get("tradable"):
            raise BrokerError(f"{pair} cannot be traded on this account")
        return SymbolRules(
            tick_size=Decimal(str(asset["price_increment"])),
            qty_step=Decimal(str(asset["min_trade_increment"])),
            min_qty=Decimal(str(asset["min_order_size"])),
            min_notional=1.0,
            fractional_close=True,
        )

    # ------------------------------------------------------------------
    # Market data
    # ------------------------------------------------------------------

    def quotes(self, symbols: List[str]) -> Dict[str, Quote]:
        pairs = [s for s in symbols if is_pair(s)]
        found = self.get_latest_quotes([s for s in symbols if not is_pair(s)])
        found.update(self.get_latest_crypto_quotes(pairs))
        return {s: Quote(q["bid"], q["ask"]) for s, q in found.items()}

    def get_latest_quotes(self, symbols: List[str]) -> Dict[str, Dict[str, float]]:
        return self._latest_quotes(
            "/v2/stocks/quotes/latest",
            {"symbols": ",".join(s.upper() for s in symbols), "feed": self.data_feed},
        )

    def get_latest_crypto_quotes(self, symbols: List[str]) -> Dict[str, Dict[str, float]]:
        """Fetch live 24/7 crypto bid/ask quotes from Alpaca Crypto Data API (e.g., 'BTC/USD')."""
        pairs = [_crypto_pair(s) for s in symbols]
        return self._latest_quotes("/v1beta3/crypto/us/latest/quotes", {"symbols": ",".join(pairs)})

    def _latest_quotes(self, path: str, params: Dict[str, str]) -> Dict[str, Dict[str, float]]:
        """Two-sided quotes. A symbol without one is left out, and so is everything on an error."""
        if not self.is_configured or not params["symbols"]:
            return {}
        try:
            payload = self._request("GET", f"{self.data_url}{path}", params=params)
        except BrokerError:
            return {}
        out: Dict[str, Dict[str, float]] = {}
        for symbol, q in (payload.get("quotes") or {}).items():
            bid, ask = float(q.get("bp", 0.0)), float(q.get("ap", 0.0))
            if bid > 0 and ask > 0:
                out[symbol.upper()] = {"bid": bid, "ask": ask, "mid": 0.5 * (bid + ask)}
        return out

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    def list_orders(self, status: str = "open") -> List[Dict[str, Any]]:
        if not self.is_configured:
            return []
        return self._trading("GET", "/v2/orders", params={"status": status, "limit": MAX_LISTED_ORDERS})

    def submit_order(
        self,
        symbol: str,
        side: str,
        qty: Union[float, Decimal],
        order_type: str = "limit",
        limit_price: Optional[Union[float, Decimal]] = None,
        time_in_force: str = "day",
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "symbol": symbol.upper(),
            "qty": plain(round(Decimal(str(qty)), 8)),
            "side": side.lower(),
            "type": order_type.lower(),
            "time_in_force": time_in_force.lower(),
        }
        if order_type.lower() == "limit":
            if limit_price is None or limit_price <= 0:
                raise ValueError("limit_price required for limit order")
            payload["limit_price"] = f"{limit_price:.2f}"
        return self._trading("POST", "/v2/orders", json=payload)

    def place(self, order: OrderIntent) -> str:
        result = self.submit_order(
            symbol=order.symbol,
            side=order.side,
            qty=order.qty,
            order_type=order.order_type,
            limit_price=order.limit_price,
            time_in_force=CRYPTO_TIME_IN_FORCE if is_pair(order.symbol) else "day",
        )
        return str(result.get("id", ""))

    def cancel_open_orders(self, symbols: Collection[str]) -> None:
        def open_orders() -> List[Dict[str, Any]]:
            return [o for o in self.list_orders() if _listed_symbol(o) in symbols]

        for order in open_orders():
            try:
                self._trading("DELETE", f"/v2/orders/{order['id']}")
            except BrokerUnreachable:
                raise
            except BrokerError:
                pass    # Filled or already being cancelled. The check below decides.
        if not wait_until(lambda: not open_orders()):
            left = sorted({_listed_symbol(o) for o in open_orders()})
            raise BrokerError(f"Orders are still open after cancelling: {', '.join(left)}")

    def close_position(self, symbol: str) -> Dict[str, Any]:
        """Immediately liquidate a single open position (and cancel its open orders)."""
        if not self.is_configured:
            return {"ok": False, "reason": NOT_CONFIGURED}
        return self._trading("DELETE", f"/v2/positions/{symbol.upper().replace('/', '')}")

    def emergency_flatten_all(self) -> Dict[str, Any]:
        """
        Cancel every order and close every position.

        `ok` means Alpaca accepted every request. `flat` means no position is
        left, which can take until the market opens.
        """
        if not self.is_configured:
            return {"ok": False, "configured": False, "reason": NOT_CONFIGURED}
        failed: Dict[str, str] = {}
        for label, path, params in (
            ("orders", "/v2/orders", None),
            ("positions", "/v2/positions", {"cancel_orders": "true"}),
        ):
            try:
                results = self._trading("DELETE", path, params=params) or []
                failed.update(_multi_status_failures(results))
            except BrokerError as exc:
                failed[label] = str(exc)
        try:
            wait_until(lambda: not self.list_positions(), attempts=4)
            remaining = sorted(self.list_positions())
        except BrokerError as exc:
            failed["verification"] = str(exc)
            remaining = None
        return {
            "ok": not failed,
            "configured": True,
            "flat": remaining == [],
            "failed": failed,
            "remaining": remaining,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    def _trading(self, method: str, path: str, **kwargs: Any) -> Any:
        return self._request(method, f"{self.trading_url}{path}", **kwargs)

    def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        headers = {"APCA-API-KEY-ID": self.api_key, "APCA-API-SECRET-KEY": self.api_secret}
        try:
            resp = requests.request(method, url, headers=headers, timeout=self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise BrokerUnreachable(f"Alpaca did not answer ({type(exc).__name__})") from exc
        if resp.status_code >= 500:
            raise BrokerUnreachable(f"Alpaca server error {resp.status_code}")
        if not resp.ok:
            raise BrokerError(f"Alpaca {resp.status_code}: {_error_message(resp)}")
        return resp.json() if resp.content else None


class AlpacaMultiAssetClient(AlpacaBrokerClient):
    """Also places orders in coins. Alpaca holds them unleveraged and long only."""

    supports_shorting = False

    def holdings(self) -> Dict[str, Holding]:
        return {
            _listed_symbol(p): Holding(
                _listed_symbol(p), p["qty"], p["current_price"], tradable=p["asset_class"] in ("us_equity", "crypto"),
            )
            for p in self.list_positions().values()
        }


class AlpacaLiveExecutor(PortfolioReconciler):
    """Reconciles an Alpaca account with the cross-sectional equity strategy."""

    def __init__(self, client: Optional[AlpacaBrokerClient] = None, **kwargs: Any):
        super().__init__(client or AlpacaBrokerClient(), **kwargs)


def is_pair(symbol: str) -> bool:
    return "/" in symbol


def _listed_symbol(item: Dict[str, Any]) -> str:
    """Symbol of a position or order. Alpaca reports coins as BTC/USD or, in older formats, BTCUSD."""
    symbol = str(item["symbol"]).upper()
    return _crypto_pair(symbol) if item.get("asset_class") == "crypto" else symbol


def _crypto_pair(symbol: str) -> str:
    sym = symbol.upper()
    return f"{sym[:-3]}/USD" if "/" not in sym and sym.endswith("USD") else sym


def _error_message(resp: requests.Response) -> str:
    try:
        return str(resp.json().get("message") or resp.reason)
    except (ValueError, AttributeError):
        return str(resp.reason)


def _multi_status_failures(results: List[Dict[str, Any]]) -> Dict[str, str]:
    """Bulk requests answer 207 with one status per item, so each has to be checked."""
    failures = {}
    for item in results:
        status = int(item.get("status", 200))
        if status >= 400:
            body = item.get("body")
            message = body.get("message", "") if isinstance(body, dict) else ""
            failures[str(item.get("symbol") or item.get("id"))] = f"{status} {message}".strip()
    return failures
