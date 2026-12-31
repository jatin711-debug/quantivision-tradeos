"""
Alpaca Paper & Live Trading Execution Adapter (US Equities).

Connects directly to Alpaca's free Paper Trading API (`paper-api.alpaca.markets`)
or Live Brokerage API (`api.alpaca.markets`) + Alpaca Market Data Quotes:
- Account & Position reconciliation
- Maker-First passive limit orders anchored at live bid/ask touch (or market fallback)
- Hard Pre-Trade Risk Guardrails (max notional, max gross exposure, daily loss halt)
- Broker-Level Emergency Kill Switch (cancel all orders + liquidate all positions)
- Full Dry-Run mode when API keys are absent or dry_run=True
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests

from nautilus_engine.config import AssetClassType, RiskGuardrailConfig, get_settings
from nautilus_engine.live.target_weights import compute_live_target_weights

logger = logging.getLogger(__name__)


@dataclass
class BrokerOrderIntent:
    symbol: str
    side: str               # "buy" | "sell"
    qty: float
    order_type: str         # "limit" | "market"
    limit_price: Optional[float]
    est_notional: float
    status: str             # "DRY_RUN" | "SUBMITTED" | "REJECTED"
    broker_order_id: str = ""
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AlpacaBrokerClient:
    """Lightweight institutional REST client for Alpaca Paper / Live US Equities."""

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

    def _headers(self) -> Dict[str, str]:
        return {
            "APCA-API-KEY-ID": self.api_key,
            "APCA-API-SECRET-KEY": self.api_secret,
            "Content-Type": "application/json",
        }

    def get_account(self) -> Dict[str, Any]:
        if not self.is_configured:
            return {
                "connected": False,
                "mode": "paper" if self.paper else "live",
                "reason": "ALPACA_API_KEY / ALPACA_API_SECRET not set in .env",
            }
        resp = requests.get(f"{self.trading_url}/v2/account", headers=self._headers(), timeout=self.timeout)
        resp.raise_for_status()
        d = resp.json()
        eq = float(d.get("equity", 0.0))
        last_eq = float(d.get("last_equity", eq) or eq)
        day_pnl = eq - last_eq
        return {
            "connected": True,
            "mode": "paper" if self.paper else "live",
            "account_number": d.get("account_number", ""),
            "status": d.get("status", ""),
            "equity": round(eq, 2),
            "cash": round(float(d.get("cash", 0.0)), 2),
            "buying_power": round(float(d.get("buying_power", 0.0)), 2),
            "day_pnl": round(day_pnl, 2),
            "day_pnl_pct": round((day_pnl / max(last_eq, 1e-9)) * 100.0, 2),
            "trading_blocked": bool(d.get("trading_blocked", False)),
        }

    def list_positions(self) -> Dict[str, Dict[str, Any]]:
        if not self.is_configured:
            return {}
        resp = requests.get(f"{self.trading_url}/v2/positions", headers=self._headers(), timeout=self.timeout)
        resp.raise_for_status()
        out: Dict[str, Dict[str, Any]] = {}
        for p in resp.json():
            sym = str(p["symbol"]).upper()
            out[sym] = {
                "symbol": sym,
                "qty": float(p["qty"]),
                "side": str(p["side"]).upper(),
                "avg_entry_price": float(p["avg_entry_price"]),
                "current_price": float(p["current_price"]),
                "market_value": float(p["market_value"]),
                "unrealized_pl": float(p["unrealized_pl"]),
            }
        return out

    def get_latest_quotes(self, symbols: List[str]) -> Dict[str, Dict[str, float]]:
        if not self.is_configured or not symbols:
            return {}
        resp = requests.get(
            f"{self.data_url}/v2/stocks/quotes/latest",
            headers=self._headers(),
            params={"symbols": ",".join(s.upper() for s in symbols), "feed": self.data_feed},
            timeout=self.timeout,
        )
        if not resp.ok:
            return {}
        quotes = resp.json().get("quotes") or {}
        out: Dict[str, Dict[str, float]] = {}
        for sym, q in quotes.items():
            bp, ap = float(q.get("bp", 0.0)), float(q.get("ap", 0.0))
            if bp > 0 and ap > 0:
                out[sym.upper()] = {"bid": bp, "ask": ap, "mid": 0.5 * (bp + ap)}
        return out

    def get_latest_crypto_quotes(self, symbols: List[str]) -> Dict[str, Dict[str, float]]:
        """Fetch live 24/7 crypto bid/ask quotes from Alpaca Crypto Data API (e.g., 'BTC/USD')."""
        if not self.is_configured or not symbols:
            return {}
        norm_syms = [s.upper() if "/" in s else f"{s.upper()[:-3]}/USD" if s.upper().endswith("USD") else s.upper() for s in symbols]
        resp = requests.get(
            f"{self.data_url}/v1beta3/crypto/us/latest/quotes",
            headers=self._headers(),
            params={"symbols": ",".join(norm_syms)},
            timeout=self.timeout,
        )
        if not resp.ok:
            return {}
        quotes = resp.json().get("quotes") or {}
        out: Dict[str, Dict[str, float]] = {}
        for sym, q in quotes.items():
            bp, ap = float(q.get("bp", 0.0)), float(q.get("ap", 0.0))
            if bp > 0 and ap > 0:
                out[sym.upper()] = {"bid": bp, "ask": ap, "mid": 0.5 * (bp + ap)}
        return out

    def list_orders(self, status: str = "open") -> List[Dict[str, Any]]:
        if not self.is_configured:
            return []
        resp = requests.get(
            f"{self.trading_url}/v2/orders",
            headers=self._headers(),
            params={"status": status},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def get_order(self, order_id: str) -> Dict[str, Any]:
        resp = requests.get(
            f"{self.trading_url}/v2/orders/{order_id}",
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def submit_order(
        self,
        symbol: str,
        side: str,
        qty: float,
        order_type: str = "limit",
        limit_price: Optional[float] = None,
        time_in_force: str = "day",
    ) -> Dict[str, Any]:
        qty_str = str(int(qty)) if float(qty).is_integer() else f"{float(qty):.8f}".rstrip("0").rstrip(".")
        payload: Dict[str, Any] = {
            "symbol": symbol.upper(),
            "qty": qty_str,
            "side": side.lower(),
            "type": order_type.lower(),
            "time_in_force": time_in_force.lower(),
        }
        if order_type.lower() == "limit":
            if limit_price is None or limit_price <= 0:
                raise ValueError("limit_price required for limit order")
            payload["limit_price"] = f"{limit_price:.2f}"
        resp = requests.post(
            f"{self.trading_url}/v2/orders",
            headers=self._headers(),
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def close_position(self, symbol: str) -> Dict[str, Any]:
        """Immediately liquidate a single open position (and cancel its open orders)."""
        if not self.is_configured:
            return {"ok": False, "reason": "Alpaca credentials not configured"}
        clean_sym = symbol.upper().replace("/", "")
        resp = requests.delete(
            f"{self.trading_url}/v2/positions/{clean_sym}",
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def emergency_flatten_all(self) -> Dict[str, Any]:
        """Broker-level Emergency Kill Switch: cancel all open orders & close all positions."""
        if not self.is_configured:
            return {"ok": False, "reason": "Alpaca credentials not configured"}
        r_cancel = requests.delete(f"{self.trading_url}/v2/orders", headers=self._headers(), timeout=self.timeout)
        r_close = requests.delete(
            f"{self.trading_url}/v2/positions",
            headers=self._headers(),
            params={"cancel_orders": "true"},
            timeout=self.timeout,
        )
        return {
            "ok": r_cancel.ok and r_close.ok,
            "cancel_status": r_cancel.status_code,
            "close_status": r_close.status_code,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


class AlpacaLiveExecutor:
    """
    Production portfolio reconciler executing CrossSectional + ML signals on Alpaca Paper/Live.
    """

    def __init__(
        self,
        client: Optional[AlpacaBrokerClient] = None,
        risk: Optional[RiskGuardrailConfig] = None,
    ):
        self.client = client or AlpacaBrokerClient()
        self.risk = risk or get_settings().risk

    def reconcile_portfolio(
        self,
        symbols: List[str],
        timeframe: str = "1d",
        top_k_long: int = 3,
        bottom_k_short: int = 0,
        allow_shorting: bool = False,
        use_ml: bool = True,
        use_limit_orders: bool = True,
        min_rebalance_delta_pct: float = 0.04,
        dry_run: bool = True,
        simulated_equity: float = 100_000.0,
        refresh_data: bool = True,
        allow_synthetic_fallback: bool = False,
    ) -> Dict[str, Any]:
        """
        Compute live target weights and reconcile live Alpaca Paper/Live positions
        with strict pre-trade risk guardrails.
        """
        live_mode = (not dry_run) and self.client.is_configured
        account = self.client.get_account() if live_mode else {
            "connected": self.client.is_configured,
            "mode": "dry_run",
            "equity": simulated_equity,
            "day_pnl_pct": 0.0,
        }

        equity = float(account.get("equity", simulated_equity))
        day_pnl_pct = float(account.get("day_pnl_pct", 0.0)) / 100.0

        # Pre-trade Daily Loss Circuit Breaker
        if day_pnl_pct <= -self.risk.max_daily_loss_pct:
            return {
                "ok": False,
                "mode": "live" if live_mode else "dry_run",
                "halted_by_risk": True,
                "reason": f"Daily loss {day_pnl_pct:.2%} breached limit {-self.risk.max_daily_loss_pct:.2%}",
                "orders": [],
            }

        target_weights, diag = compute_live_target_weights(
            symbols=symbols,
            asset_class=AssetClassType.EQUITIES,
            timeframe=timeframe,
            top_k_long=top_k_long,
            bottom_k_short=bottom_k_short,
            allow_shorting=allow_shorting,
            use_ml=use_ml,
            refresh_data=refresh_data,
            allow_synthetic_fallback=allow_synthetic_fallback,
        )

        cur_positions = self.client.list_positions() if live_mode else {}
        live_quotes = self.client.get_latest_quotes(list(target_weights.keys())) if live_mode else {}
        latest_prices = diag["latest_prices"]

        orders: List[BrokerOrderIntent] = []
        # Cancel stale orders first before submitting new rebalance legs
        if live_mode:
            requests.delete(f"{self.client.trading_url}/v2/orders", headers=self.client._headers(), timeout=10)

        # Build union of current broker symbols + target universe (so dropped positions flatten)
        all_syms = sorted(set(target_weights.keys()) | set(cur_positions.keys()))

        for sym in all_syms:
            tgt_w = float(target_weights.get(sym, 0.0))
            # Enforce single-position notional cap
            tgt_w = max(-self.risk.max_position_notional_pct, min(self.risk.max_position_notional_pct, tgt_w))

            pos = cur_positions.get(sym)
            cur_qty = float(pos["qty"]) if pos else 0.0
            px = live_quotes.get(sym, {}).get("mid") or (pos["current_price"] if pos else latest_prices.get(sym, 0.0))
            if px <= 0:
                continue

            cur_w = (cur_qty * px) / max(equity, 1e-9)
            if tgt_w != 0.0 and abs(tgt_w - cur_w) < min_rebalance_delta_pct:
                continue

            target_qty = int((tgt_w * equity) / px)
            delta_qty = target_qty - int(cur_qty)
            if delta_qty == 0:
                continue

            side = "buy" if delta_qty > 0 else "sell"
            abs_qty = abs(delta_qty)
            est_notional = abs_qty * px

            # Maker-first passive limit price with institutional spread collar
            # (never anchor to wide >50bps pre-market/illiquid IEX quotes)
            order_type = "limit" if use_limit_orders else "market"
            limit_px: Optional[float] = None
            if order_type == "limit":
                q = live_quotes.get(sym)
                ref_close = latest_prices.get(sym, px)
                if q and q["mid"] > 0 and ((q["ask"] - q["bid"]) / q["mid"]) <= 0.005:
                    limit_px = round(q["bid"] if side == "buy" else q["ask"], 2)
                else:
                    # Tight passive limit anchored around last regular-session close
                    limit_px = round(ref_close * (0.9995 if side == "buy" else 1.0005), 2)

            if live_mode:
                try:
                    res = self.client.submit_order(
                        symbol=sym,
                        side=side,
                        qty=abs_qty,
                        order_type=order_type,
                        limit_price=limit_px,
                        time_in_force="day",
                    )
                    orders.append(
                        BrokerOrderIntent(
                            symbol=sym,
                            side=side,
                            qty=abs_qty,
                            order_type=order_type,
                            limit_price=limit_px,
                            est_notional=round(est_notional, 2),
                            status="SUBMITTED",
                            broker_order_id=str(res.get("id", "")),
                            reason=f"Target w={tgt_w:+.2%} (cur={cur_w:+.2%})",
                        )
                    )
                except Exception as exc:
                    orders.append(
                        BrokerOrderIntent(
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
                    BrokerOrderIntent(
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
            "broker": "alpaca",
            "mode": ("paper" if self.client.paper else "live") if live_mode else "dry_run",
            "account": account,
            "target_weights": target_weights,
            "diagnostics": diag,
            "orders": [o.to_dict() for o in orders],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
