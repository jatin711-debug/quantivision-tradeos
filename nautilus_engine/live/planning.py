"""
Turns target weights into orders. Pure functions: no network, no clock, no state.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Mapping, Optional

from nautilus_engine.config import RiskGuardrailConfig
from nautilus_engine.live.broker import Holding, OrderIntent, Quote, SymbolRules

MAX_QUOTE_SPREAD_PCT = 0.005    # Ignore pre-market and illiquid quotes wider than 50 bps
PASSIVE_OFFSET = 0.0005         # Distance from the last price when there is no usable quote


class RebalanceAborted(RuntimeError):
    """A safety check failed. No orders were sent."""


@dataclass(frozen=True)
class PlanOptions:
    equity: float
    passive: bool = True                # Rest at the touch instead of crossing the spread
    min_weight_change: float = 0.04     # Leave positions alone inside this band
    allow_reversal: bool = True         # False: close this time, open the other side next time


def cap_targets(
    weights: Mapping[str, float],
    risk: RiskGuardrailConfig,
    unmanaged_exposure: float = 0.0,
) -> Dict[str, float]:
    """
    Apply the per-position and total exposure limits.

    Holdings outside the universe use up part of the total limit even though
    the rebalance leaves them alone.
    """
    budget = risk.max_total_exposure_pct - unmanaged_exposure
    if budget <= 0:
        raise RebalanceAborted(
            f"Positions outside the universe already use {unmanaged_exposure:.0%} of equity, "
            f"at or above the {risk.max_total_exposure_pct:.0%} exposure limit"
        )
    limit = risk.max_position_notional_pct
    capped = {symbol: max(-limit, min(limit, weight)) for symbol, weight in weights.items()}
    gross = sum(abs(weight) for weight in capped.values())
    scale = min(1.0, budget / gross) if gross > 0 else 1.0
    return {symbol: weight * scale for symbol, weight in capped.items()}


def plan_orders(
    targets: Mapping[str, float],
    holdings: Mapping[str, Holding],
    quotes: Mapping[str, Quote],
    last_prices: Mapping[str, float],
    rules: Mapping[str, SymbolRules],
    options: PlanOptions,
) -> List[OrderIntent]:
    """
    Orders that move `holdings` to `targets`, reductions first to free up capital.

    Only symbols in `targets` are traded.
    """
    orders = []
    for symbol in sorted(targets):
        order = _plan_symbol(
            symbol,
            targets[symbol],
            holdings.get(symbol),
            quotes.get(symbol),
            last_prices.get(symbol, 0.0),
            rules[symbol],
            options,
        )
        if order is not None:
            orders.append(order)
    return sorted(orders, key=lambda order: not order.reduce_only)


def _plan_symbol(
    symbol: str,
    target_weight: float,
    holding: Optional[Holding],
    quote: Optional[Quote],
    last_price: float,
    rules: SymbolRules,
    options: PlanOptions,
) -> Optional[OrderIntent]:
    held = holding.qty if holding else 0.0
    price = (quote.mid if quote else 0.0) or (holding.price if holding else 0.0) or last_price
    if price <= 0:
        return None

    current_weight = held * price / options.equity
    if target_weight != 0.0 and abs(target_weight - current_weight) < options.min_weight_change:
        return None

    reason = f"Target w={target_weight:+.2%} (cur={current_weight:+.2%})"
    if target_weight * held < 0 and not options.allow_reversal:
        target_weight = 0.0
        reason += ", closing before reversing"

    target_qty = target_weight * options.equity / price
    delta = target_qty - held
    reduce_only = held != 0 and target_qty * held >= 0 and abs(target_qty) < abs(held)
    side = "buy" if delta > 0 else "sell"
    closes_exactly = target_weight == 0.0 and rules.fractional_close
    qty = Decimal(str(abs(held))) if closes_exactly else rules.floor_qty(abs(delta))

    notional = float(qty) * price
    exempt = reduce_only and rules.reductions_exempt_from_min_notional
    if qty <= 0 or qty < rules.min_qty or (notional < rules.min_notional and not exempt):
        return None

    return OrderIntent(
        symbol=symbol,
        side=side,
        qty=qty,
        order_type="limit" if options.passive else "market",
        limit_price=_passive_price(side, quote, last_price or price, rules) if options.passive else None,
        est_notional=notional,
        reduce_only=reduce_only,
        reason=reason,
    )


def _passive_price(side: str, quote: Optional[Quote], reference: float, rules: SymbolRules) -> Decimal:
    if quote is not None and quote.spread_pct <= MAX_QUOTE_SPREAD_PCT:
        return rules.passive_price(quote.bid if side == "buy" else quote.ask, side)
    offset = -PASSIVE_OFFSET if side == "buy" else PASSIVE_OFFSET
    return rules.passive_price(reference * (1.0 + offset), side)
