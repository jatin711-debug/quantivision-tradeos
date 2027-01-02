"""
Binance Testnet & mainnet execution for crypto portfolios.

`BinanceTestnetClient` signs requests for USDT-M futures (default) or spot,
`BinanceLiveExecutor` is the portfolio reconciler built on it. Testnet is the
default. Mainnet moves real money and additionally requires TRADING_MODE=live
for rebalances.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Collection, Dict, List, Optional
from urllib.parse import urlencode

import requests

from nautilus_engine.config import AssetClassType, get_settings
from nautilus_engine.instruments import CRYPTO_SPECS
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

logger = logging.getLogger(__name__)

NOT_CONFIGURED = "Binance credentials are not configured"
QUOTE_ASSET = "USDT"
# Counted in equity but not as market exposure
STABLE_ASSETS = frozenset({QUOTE_ASSET, "USDC", "FDUSD", "TUSD", "DAI", "USDP"})
OFFLINE_MIN_NOTIONAL = 10.0


class BinanceTestnetClient:
    """HMAC-SHA256 signed client for Binance futures and spot, testnet and mainnet."""

    broker = "binance"
    asset_class = AssetClassType.CRYPTO
    supports_reversal = True

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_secret: Optional[str] = None,
        testnet: Optional[bool] = None,
        futures: bool = True,
        timeout: float = 10.0,
    ):
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.binance_api_key
        self.api_secret = api_secret if api_secret is not None else settings.binance_api_secret
        self.testnet = settings.binance_testnet if testnet is None else testnet
        self.futures = futures
        self.timeout = timeout

        if futures:
            self.base_url = (
                "https://testnet.binancefuture.com" if self.testnet else "https://fapi.binance.com"
            )
            self.prefix = "/fapi/v1"
        else:
            self.base_url = (
                "https://testnet.binance.vision" if self.testnet else "https://api.binance.com"
            )
            self.prefix = "/api/v3"

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_secret)

    @property
    def is_real_money(self) -> bool:
        return not self.testnet

    @property
    def supports_shorting(self) -> bool:
        return self.futures

    @property
    def mode(self) -> str:
        return f"{'testnet' if self.testnet else 'mainnet'}-{'futures' if self.futures else 'spot'}"

    # ------------------------------------------------------------------
    # Account state
    # ------------------------------------------------------------------

    def get_account(self) -> Dict[str, Any]:
        info = {
            "mode": "testnet" if self.testnet else "mainnet",
            "venue": "binance_futures" if self.futures else "binance_spot",
        }
        if not self.is_configured:
            return {"connected": False, **info, "reason": NOT_CONFIGURED}
        if self.futures:
            data = self._signed("GET", "/fapi/v2/account")
            return {
                "connected": True,
                **info,
                "equity": round(float(data.get("totalMarginBalance", 0.0)), 2),
                "available_balance": round(float(data.get("availableBalance", 0.0)), 2),
                "unrealized_pnl": round(float(data.get("totalUnrealizedProfit", 0.0)), 2),
            }
        balances = self._spot_balances()
        prices = self._spot_prices(balances)
        return {
            "connected": True,
            **info,
            "equity": round(sum(qty * prices[asset] for asset, qty in balances.items() if asset in prices), 2),
            "available_balance": round(balances.get(QUOTE_ASSET, 0.0), 2),
        }

    def holdings(self) -> Dict[str, Holding]:
        if self.futures:
            out = {}
            for row in self._futures_positions():
                if row["positionSide"] != "BOTH":
                    raise BrokerError("Hedge mode is not supported. Switch the account to one-way mode")
                out[row["symbol"]] = Holding(row["symbol"], row["qty"], row["mark_price"])
            return out
        balances = {a: q for a, q in self._spot_balances().items() if a not in STABLE_ASSETS}
        prices = self._spot_prices(balances)
        return {
            f"{asset}{QUOTE_ASSET}": Holding(f"{asset}{QUOTE_ASSET}", qty, prices[asset])
            for asset, qty in balances.items()
            if asset in prices
        }

    def _futures_positions(self) -> List[Dict[str, Any]]:
        rows = [
            {
                "symbol": str(r["symbol"]).upper(),
                "qty": float(r["positionAmt"]),
                "mark_price": float(r.get("markPrice", 0.0)),
                "positionSide": r.get("positionSide", "BOTH"),
            }
            for r in self._signed("GET", "/fapi/v2/positionRisk")
        ]
        return [row for row in rows if row["qty"] != 0]

    def _spot_balances(self) -> Dict[str, float]:
        """Free plus locked balance per asset, zero balances left out."""
        balances = {
            b["asset"]: float(b["free"]) + float(b["locked"])
            for b in self._signed("GET", "/api/v3/account")["balances"]
        }
        return {asset: qty for asset, qty in balances.items() if qty > 0}

    def _spot_prices(self, assets: Collection[str]) -> Dict[str, float]:
        """USDT prices. Assets without a USDT market are left out."""
        wanted = {f"{asset}{QUOTE_ASSET}": asset for asset in assets if asset != QUOTE_ASSET}
        prices = {QUOTE_ASSET: 1.0}
        if wanted:
            for row in self._public("/api/v3/ticker/price"):
                if row["symbol"] in wanted:
                    prices[wanted[row["symbol"]]] = float(row["price"])
        return prices

    # ------------------------------------------------------------------
    # Market data
    # ------------------------------------------------------------------

    def quotes(self, symbols: List[str]) -> Dict[str, Quote]:
        """Best bid and ask. Raises when one is missing: orders are never priced blind."""
        out = {}
        for symbol in symbols:
            row = self._public(f"{self.prefix}/ticker/bookTicker", {"symbol": symbol})
            quote = Quote(float(row["bidPrice"]), float(row["askPrice"]))
            if quote.bid <= 0 or quote.ask <= 0:
                raise BrokerError(f"No two-sided market for {symbol}")
            out[symbol] = quote
        return out

    def symbol_rules(self, symbols: List[str]) -> Dict[str, SymbolRules]:
        listed = {
            row["symbol"]: row
            for row in self._public(f"{self.prefix}/exchangeInfo")["symbols"]
            if row["symbol"] in symbols
        }
        unavailable = [s for s in symbols if listed.get(s, {}).get("status") != "TRADING"]
        if unavailable:
            raise BrokerError(f"Not open for trading on Binance: {', '.join(unavailable)}")
        return {symbol: self._parse_rules(row["filters"]) for symbol, row in listed.items()}

    def offline_symbol_rules(self, symbols: List[str]) -> Dict[str, SymbolRules]:
        out = {}
        for symbol in symbols:
            price_precision, size_precision, _ = CRYPTO_SPECS.get(symbol, (2, 4, ""))
            out[symbol] = SymbolRules(
                tick_size=Decimal(1).scaleb(-price_precision),
                qty_step=Decimal(1).scaleb(-size_precision),
                min_notional=OFFLINE_MIN_NOTIONAL,
            )
        return out

    def _parse_rules(self, raw_filters: List[Dict[str, Any]]) -> SymbolRules:
        filters = {f["filterType"]: f for f in raw_filters}
        notional = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
        return SymbolRules(
            tick_size=Decimal(filters["PRICE_FILTER"]["tickSize"]),
            qty_step=Decimal(filters["LOT_SIZE"]["stepSize"]),
            min_qty=Decimal(filters["LOT_SIZE"]["minQty"]),
            # Futures call the field "notional", spot "minNotional"
            min_notional=float(notional.get("notional") or notional.get("minNotional") or 0.0),
            reductions_exempt_from_min_notional=self.futures,
        )

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    def place(self, order: OrderIntent) -> str:
        params: Dict[str, Any] = {
            "symbol": order.symbol,
            "side": order.side.upper(),
            "quantity": plain(order.qty),
        }
        if order.limit_price is None:
            params["type"] = "MARKET"
        else:
            params["price"] = plain(order.limit_price)
            # Post-only on both venues: the order is rejected if it would take liquidity
            params.update({"type": "LIMIT", "timeInForce": "GTX"} if self.futures else {"type": "LIMIT_MAKER"})
        if self.futures and order.reduce_only:
            params["reduceOnly"] = "true"
        return str(self._signed("POST", f"{self.prefix}/order", params).get("orderId", ""))

    def cancel_open_orders(self, symbols: Collection[str]) -> None:
        for symbol in sorted(self._symbols_with_open_orders() & set(symbols)):
            self._signed("DELETE", self._cancel_all_path, {"symbol": symbol})
        if not wait_until(lambda: not self._symbols_with_open_orders() & set(symbols)):
            left = sorted(self._symbols_with_open_orders() & set(symbols))
            raise BrokerError(f"Orders are still open after cancelling: {', '.join(left)}")

    def emergency_flatten_all(self, symbols: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Cancel open orders and close positions at market.

        Futures: everything on the account. Spot: only the coins named in
        `symbols`, because a spot wallet can hold coins this system never bought.
        """
        if not self.is_configured:
            return {"ok": False, "configured": False, "reason": NOT_CONFIGURED}
        if not self.futures and not symbols:
            return {"ok": False, "configured": True, "reason": "Name the spot symbols to sell"}

        scope = {s.upper() for s in symbols} if symbols else None
        failed: Dict[str, str] = {}
        flattened = []
        try:
            in_scope = self._symbols_with_open_orders()
            for symbol in sorted(in_scope if scope is None else in_scope & scope):
                self._signed("DELETE", self._cancel_all_path, {"symbol": symbol})
        except BrokerError as exc:
            # Closing positions matters more than tidy orders, so carry on
            failed["orders"] = str(exc)
        try:
            for symbol, params in self._closing_orders(scope):
                try:
                    self._signed("POST", f"{self.prefix}/order", params)
                    flattened.append(symbol)
                except BrokerError as exc:
                    failed[symbol] = str(exc)
                    logger.error("Emergency flatten failed for %s: %s", symbol, exc)
            wait_until(lambda: not self._closing_orders(scope), attempts=4)
            remaining = sorted({symbol for symbol, _ in self._closing_orders(scope)})
        except BrokerError as exc:
            failed["positions"] = str(exc)
            remaining = None
        return {
            "ok": not failed,
            "configured": True,
            "flat": remaining == [],
            "flattened": flattened,
            "failed": failed,
            "remaining": remaining,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @property
    def _cancel_all_path(self) -> str:
        return f"{self.prefix}/{'allOpenOrders' if self.futures else 'openOrders'}"

    def _symbols_with_open_orders(self) -> set:
        return {row["symbol"] for row in self._signed("GET", f"{self.prefix}/openOrders")}

    def _closing_orders(self, scope: Optional[Collection[str]]) -> List[tuple]:
        """(symbol, order parameters) pairs that close every open position in scope."""
        if self.futures:
            return [
                (row["symbol"], _futures_close(row))
                for row in self._futures_positions()
                if scope is None or row["symbol"] in scope
            ]
        held = {s: h for s, h in self.holdings().items() if s in scope}
        rules = self.symbol_rules(sorted(held)) if held else {}
        orders = []
        for symbol, holding in held.items():
            qty = rules[symbol].floor_qty(holding.qty)
            # Less than one tradable lot is dust and cannot be sold
            if qty >= rules[symbol].min_qty and float(qty) * holding.price >= rules[symbol].min_notional:
                orders.append(
                    (symbol, {"symbol": symbol, "side": "SELL", "type": "MARKET", "quantity": plain(qty)})
                )
        return orders

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    def _public(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        return self._send("GET", path, urlencode(params or {}))

    def _signed(self, method: str, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        query = urlencode({**(params or {}), "recvWindow": 5000, "timestamp": int(time.time() * 1000)})
        signature = hmac.new(self.api_secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        return self._send(method, path, f"{query}&signature={signature}")

    def _send(self, method: str, path: str, query: str) -> Any:
        """Errors name the path only. The query string carries the request signature."""
        headers = {"X-MBX-APIKEY": self.api_key} if self.api_key else {}
        try:
            resp = requests.request(
                method, f"{self.base_url}{path}?{query}", headers=headers, timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise BrokerUnreachable(f"Binance did not answer {path} ({type(exc).__name__})") from None
        if resp.status_code >= 500:
            raise BrokerUnreachable(f"Binance server error {resp.status_code} on {path}")
        if not resp.ok:
            raise BrokerError(f"Binance {resp.status_code} on {path}: {_error_message(resp)}")
        return resp.json()


class BinanceLiveExecutor(PortfolioReconciler):
    """Reconciles a Binance account with the cross-sectional crypto strategy."""

    def __init__(self, client: Optional[BinanceTestnetClient] = None, **kwargs: Any):
        super().__init__(client or BinanceTestnetClient(), **kwargs)


def _futures_close(row: Dict[str, Any]) -> Dict[str, Any]:
    params = {
        "symbol": row["symbol"],
        "side": "SELL" if row["qty"] > 0 else "BUY",
        "type": "MARKET",
        "quantity": plain(abs(Decimal(str(row["qty"])))),
    }
    # Hedge-mode legs are addressed by side, and Binance then rejects reduceOnly
    if row["positionSide"] == "BOTH":
        params["reduceOnly"] = "true"
    else:
        params["positionSide"] = row["positionSide"]
    return params


def _error_message(resp: requests.Response) -> str:
    try:
        body = resp.json()
        return f"{body.get('msg', resp.reason)} (code {body.get('code')})"
    except (ValueError, AttributeError):
        return str(resp.reason)
