"""
Binance Testnet & Live Crypto Portfolio Execution Adapter (Maker-First Post-Only).

Supports signed HMAC-SHA256 execution on:
- Binance USDT-M Futures Testnet (`https://testnet.binancefuture.com`) — default
- Binance Spot Testnet (`https://testnet.binance.vision`)
- Mainnet ONLY when explicitly opted in (`testnet=False`)

Uses Post-Only Maker limit orders (`timeInForce=GTX` on Futures / `LIMIT_MAKER` on Spot)
anchored to live `bookTicker` bid/ask touch, plus hard pre-trade risk guardrails,
emergency flatten kill switch, and zero-key Dry-Run mode.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import requests

from nautilus_engine.config import AssetClassType, RiskGuardrailConfig, get_settings
from nautilus_engine.instruments import CRYPTO_SPECS
from nautilus_engine.live.target_weights import compute_live_target_weights

logger = logging.getLogger(__name__)


@dataclass
class CryptoOrderIntent:
    symbol: str
    side: str               # "BUY" | "SELL"
    qty: float
    order_type: str         # "LIMIT_POST_ONLY" | "MARKET"
    limit_price: Optional[float]
    est_notional: float
    status: str             # "DRY_RUN" | "SUBMITTED" | "REJECTED"
    exchange_order_id: str = ""
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class BinanceTestnetClient:
    """Signed HMAC-SHA256 client for Binance Futures/Spot Testnet & Live."""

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
            self.account_path = "/fapi/v2/account"
            self.position_path = "/fapi/v2/positionRisk"
        else:
            self.base_url = (
                "https://testnet.binance.vision" if self.testnet else "https://api.binance.com"
            )
            self.prefix = "/api/v3"
            self.account_path = "/api/v3/account"
            self.position_path = ""

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_secret)

    def _sign(self, params: Dict[str, Any]) -> str:
        params["timestamp"] = int(time.time() * 1000)
        params.setdefault("recvWindow", 5000)
        qs = urlencode(params)
        sig = hmac.new(self.api_secret.encode("utf-8"), qs.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{qs}&signature={sig}"

    def _request(self, method: str, path: str, params: Optional[Dict[str, Any]] = None, signed: bool = True) -> Any:
        headers = {"X-MBX-APIKEY": self.api_key} if self.api_key else {}
        p = dict(params or {})
        if signed:
            qs = self._sign(p)
            url = f"{self.base_url}{path}?{qs}"
            resp = requests.request(method, url, headers=headers, timeout=self.timeout)
        else:
            url = f"{self.base_url}{path}"
            resp = requests.request(method, url, headers=headers, params=p, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_account(self) -> Dict[str, Any]:
        if not self.is_configured:
            return {
                "connected": False,
                "mode": "testnet" if self.testnet else "mainnet",
                "venue": "binance_futures" if self.futures else "binance_spot",
                "reason": "BINANCE_API_KEY / BINANCE_API_SECRET not set in .env",
            }
        data = self._request("GET", self.account_path, signed=True)
        if self.futures:
            eq = float(data.get("totalMarginBalance", 0.0))
            avail = float(data.get("availableBalance", 0.0))
            unrl = float(data.get("totalUnrealizedProfit", 0.0))
            return {
                "connected": True,
                "mode": "testnet" if self.testnet else "mainnet",
                "venue": "binance_futures",
                "equity": round(eq, 2),
                "available_balance": round(avail, 2),
                "unrealized_pnl": round(unrl, 2),
            }
        else:
            usdt_bal = 0.0
            for b in data.get("balances", []):
                if b.get("asset") == "USDT":
                    usdt_bal = float(b.get("free", 0.0)) + float(b.get("locked", 0.0))
            return {
                "connected": True,
                "mode": "testnet" if self.testnet else "mainnet",
                "venue": "binance_spot",
                "equity": round(usdt_bal, 2),
            }

    def list_positions(self) -> Dict[str, Dict[str, Any]]:
        if not self.is_configured or not self.futures:
            return {}
        rows = self._request("GET", self.position_path, signed=True)
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            amt = float(r.get("positionAmt", 0.0))
            if abs(amt) > 0:
                sym = str(r["symbol"]).upper()
                out[sym] = {
                    "symbol": sym,
                    "qty": amt,
                    "entry_price": float(r.get("entryPrice", 0.0)),
                    "mark_price": float(r.get("markPrice", 0.0)),
                    "unrealized_pnl": float(r.get("unRealizedProfit", 0.0)),
                }
        return out

    def get_book_ticker(self, symbol: str) -> Optional[Dict[str, float]]:
        try:
            d = self._request("GET", f"{self.prefix}/ticker/bookTicker", {"symbol": symbol.upper()}, signed=False)
            bp, ap = float(d["bidPrice"]), float(d["askPrice"])
            if bp > 0 and ap > 0:
                return {"bid": bp, "ask": ap, "mid": 0.5 * (bp + ap)}
        except Exception:
            pass
        return None

    def submit_order(
        self,
        symbol: str,
        side: str,
        qty: float,
        post_only: bool = True,
        limit_price: Optional[float] = None,
        reduce_only: bool = False,
    ) -> Dict[str, Any]:
        sym = symbol.upper()
        price_prec, size_prec, _ = CRYPTO_SPECS.get(sym, (2, 4, "BTC"))
        qty_str = f"{qty:.{size_prec}f}"
        params: Dict[str, Any] = {
            "symbol": sym,
            "side": side.upper(),
            "quantity": qty_str,
        }
        if post_only and limit_price is not None:
            params["price"] = f"{limit_price:.{price_prec}f}"
            if self.futures:
                params["type"] = "LIMIT"
                params["timeInForce"] = "GTX"  # Binance Futures Post-Only Maker!
            else:
                params["type"] = "LIMIT_MAKER"
        else:
            params["type"] = "MARKET"

        if self.futures and reduce_only:
            params["reduceOnly"] = "true"

        return self._request("POST", f"{self.prefix}/order", params=params, signed=True)

    def emergency_flatten_all(self, symbols: Optional[List[str]] = None) -> Dict[str, Any]:
        """Exchange-level Kill Switch: cancel all open orders and flatten open futures positions."""
        if not self.is_configured:
            return {"ok": False, "reason": "Binance credentials not configured"}
        positions = self.list_positions()
        target_syms = sorted(set(positions.keys()) | set(s.upper() for s in (symbols or [])))
        flattened = []
        for sym in target_syms:
            try:
                self._request("DELETE", f"{self.prefix}/allOpenOrders", {"symbol": sym}, signed=True)
            except Exception:
                pass
            pos = positions.get(sym)
            if pos and abs(pos["qty"]) > 0:
                close_side = "SELL" if pos["qty"] > 0 else "BUY"
                try:
                    self.submit_order(sym, close_side, abs(pos["qty"]), post_only=False, reduce_only=True)
                    flattened.append(sym)
                except Exception as exc:
                    logger.error("Emergency flatten failed for %s: %s", sym, exc)
        return {"ok": True, "flattened": flattened, "timestamp": datetime.now(timezone.utc).isoformat()}


class BinanceLiveExecutor:
    """
    Production Maker-First portfolio reconciler for Binance Futures/Spot Testnet & Live.
    """

    def __init__(
        self,
        client: Optional[BinanceTestnetClient] = None,
        risk: Optional[RiskGuardrailConfig] = None,
    ):
        self.client = client or BinanceTestnetClient()
        self.risk = risk or get_settings().risk

    def reconcile_portfolio(
        self,
        symbols: List[str],
        timeframe: str = "1d",
        top_k_long: int = 3,
        bottom_k_short: int = 2,
        allow_shorting: bool = True,
        use_ml: bool = True,
        post_only_maker: bool = True,
        min_rebalance_delta_pct: float = 0.04,
        dry_run: bool = True,
        simulated_equity: float = 10_000.0,
        refresh_data: bool = True,
        allow_synthetic_fallback: bool = False,
    ) -> Dict[str, Any]:
        live_mode = (not dry_run) and self.client.is_configured
        account = self.client.get_account() if live_mode else {
            "connected": self.client.is_configured,
            "mode": "dry_run",
            "equity": simulated_equity,
        }
        equity = float(account.get("equity", simulated_equity))

        target_weights, diag = compute_live_target_weights(
            symbols=symbols,
            asset_class=AssetClassType.CRYPTO,
            timeframe=timeframe,
            top_k_long=top_k_long,
            bottom_k_short=bottom_k_short,
            allow_shorting=allow_shorting and self.client.futures,
            use_ml=use_ml,
            refresh_data=refresh_data,
            allow_synthetic_fallback=allow_synthetic_fallback,
        )

        cur_positions = self.client.list_positions() if live_mode else {}
        latest_prices = diag["latest_prices"]
        orders: List[CryptoOrderIntent] = []

        all_syms = sorted(set(target_weights.keys()) | set(cur_positions.keys()))
        for sym in all_syms:
            tgt_w = max(
                -self.risk.max_position_notional_pct,
                min(self.risk.max_position_notional_pct, float(target_weights.get(sym, 0.0))),
            )
            pos = cur_positions.get(sym)
            cur_qty = float(pos["qty"]) if pos else 0.0

            ticker = self.client.get_book_ticker(sym) if live_mode else None
            px = (ticker["mid"] if ticker else None) or latest_prices.get(sym, 0.0)
            if px <= 0:
                continue

            cur_w = (cur_qty * px) / max(equity, 1e-9)
            if tgt_w != 0.0 and abs(tgt_w - cur_w) < min_rebalance_delta_pct:
                continue

            price_prec, size_prec, _ = CRYPTO_SPECS.get(sym, (2, 4, "BTC"))
            target_qty = (tgt_w * equity) / px
            delta_qty = target_qty - cur_qty
            abs_qty = round(abs(delta_qty), size_prec)
            if abs_qty <= 0 or (abs_qty * px) < 10.0:  # Respect Binance $10 min notional
                continue

            side = "BUY" if delta_qty > 0 else "SELL"
            est_notional = abs_qty * px
            order_type = "LIMIT_POST_ONLY" if post_only_maker else "MARKET"

            limit_px: Optional[float] = None
            if post_only_maker:
                if ticker:
                    limit_px = round(ticker["bid"] if side == "BUY" else ticker["ask"], price_prec)
                else:
                    limit_px = round(px * (0.9999 if side == "BUY" else 1.0001), price_prec)

            if live_mode:
                try:
                    res = self.client.submit_order(
                        symbol=sym,
                        side=side,
                        qty=abs_qty,
                        post_only=post_only_maker,
                        limit_price=limit_px,
                    )
                    orders.append(
                        CryptoOrderIntent(
                            symbol=sym,
                            side=side,
                            qty=abs_qty,
                            order_type=order_type,
                            limit_price=limit_px,
                            est_notional=round(est_notional, 2),
                            status="SUBMITTED",
                            exchange_order_id=str(res.get("orderId", "")),
                            reason=f"Target w={tgt_w:+.2%} (cur={cur_w:+.2%})",
                        )
                    )
                except Exception as exc:
                    orders.append(
                        CryptoOrderIntent(
                            symbol=sym,
                            side=side,
                            qty=abs_qty,
                            order_type=order_type,
                            limit_price=limit_px,
                            est_notional=round(est_notional, 2),
                            status="REJECTED",
                            reason=str(exc),
                        )
                    )
            else:
                orders.append(
                    CryptoOrderIntent(
                        symbol=sym,
                        side=side,
                        qty=abs_qty,
                        order_type=order_type,
                        limit_price=limit_px,
                        est_notional=round(est_notional, 2),
                        status="DRY_RUN",
                        reason=f"Target w={tgt_w:+.2%} (cur={cur_w:+.2%})",
                    )
                )

        return {
            "ok": True,
            "broker": "binance",
            "mode": ("testnet" if self.client.testnet else "mainnet") if live_mode else "dry_run",
            "account": account,
            "target_weights": target_weights,
            "diagnostics": diag,
            "orders": [o.to_dict() for o in orders],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
