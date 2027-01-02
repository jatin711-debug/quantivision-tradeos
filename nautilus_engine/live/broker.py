"""
The contract between the portfolio reconciler and a broker.

Venue clients (`alpaca_executor`, `binance_executor`) translate these types to
and from their REST APIs. Everything else in the live layer is venue-neutral.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, Decimal
from typing import Any, Callable, Collection, Dict, List, Optional, Protocol

from nautilus_engine.config import AssetClassType


class BrokerError(RuntimeError):
    """The broker answered and refused the request."""


class BrokerUnreachable(BrokerError):
    """No usable answer came back, so a submitted order may or may not exist."""


@dataclass(frozen=True)
class Holding:
    symbol: str
    qty: float                # Negative when short
    price: float
    tradable: bool = True     # False for assets this reconciler cannot place orders in

    @property
    def notional(self) -> float:
        return abs(self.qty * self.price)


@dataclass(frozen=True)
class Quote:
    bid: float
    ask: float

    @property
    def mid(self) -> float:
        return 0.5 * (self.bid + self.ask)

    @property
    def spread_pct(self) -> float:
        return (self.ask - self.bid) / self.mid


@dataclass(frozen=True)
class SymbolRules:
    """Exchange filters an order must satisfy to be accepted."""

    tick_size: Decimal
    qty_step: Decimal
    min_qty: Decimal = Decimal(0)
    min_notional: float = 0.0
    reductions_exempt_from_min_notional: bool = False
    fractional_close: bool = False  # Odd fractions can be sold even if entries are whole units

    def floor_qty(self, qty: float) -> Decimal:
        return _to_step(qty, self.qty_step, ROUND_DOWN)

    def passive_price(self, price: float, side: str) -> Decimal:
        """Round away from the market, so that rounding never makes an order cross."""
        return _to_step(price, self.tick_size, ROUND_FLOOR if side == "buy" else ROUND_CEILING)


@dataclass
class OrderIntent:
    """One planned order, and what became of it."""

    symbol: str
    side: str                       # "buy" | "sell"
    qty: Decimal
    order_type: str                 # "limit" | "market"
    limit_price: Optional[Decimal]
    est_notional: float
    reduce_only: bool = False
    status: str = "PLANNED"         # "DRY_RUN" | "SUBMITTED" | "REJECTED" | "UNKNOWN" | "SKIPPED"
    order_id: str = ""
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "side": self.side,
            "qty": float(self.qty),
            "order_type": self.order_type,
            "limit_price": float(self.limit_price) if self.limit_price is not None else None,
            "est_notional": round(self.est_notional, 2),
            "reduce_only": self.reduce_only,
            "status": self.status,
            "order_id": self.order_id,
            "reason": self.reason,
        }


class BrokerClient(Protocol):
    broker: str
    asset_class: AssetClassType
    supports_shorting: bool
    supports_reversal: bool         # Can one order take a position from long to short?

    @property
    def is_configured(self) -> bool: ...

    @property
    def is_real_money(self) -> bool: ...

    @property
    def mode(self) -> str: ...

    def get_account(self) -> Dict[str, Any]: ...

    def holdings(self) -> Dict[str, Holding]: ...

    def quotes(self, symbols: List[str]) -> Dict[str, Quote]: ...

    def symbol_rules(self, symbols: List[str]) -> Dict[str, SymbolRules]:
        """Current exchange filters. Raises for a symbol that cannot be traded."""

    def offline_symbol_rules(self, symbols: List[str]) -> Dict[str, SymbolRules]:
        """Approximate filters for dry runs, without a network call."""

    def cancel_open_orders(self, symbols: Collection[str]) -> None:
        """Cancel and confirm. Raises when an order is still open afterwards."""

    def place(self, order: OrderIntent) -> str:
        """Submit the order and return the broker's order id."""


def wait_until(condition: Callable[[], bool], attempts: int = 6, delay: float = 0.5) -> bool:
    """Poll a broker until it reports the state we asked for."""
    for attempt in range(attempts):
        if condition():
            return True
        if attempt + 1 < attempts:
            time.sleep(delay)
    return False


def plain(value: Decimal) -> str:
    """Decimal without an exponent, as REST APIs expect."""
    return format(value.normalize(), "f")


def _to_step(value: float, step: Decimal, rounding: str) -> Decimal:
    return (Decimal(str(value)) / step).to_integral_value(rounding=rounding) * step
