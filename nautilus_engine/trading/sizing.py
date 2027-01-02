"""Volatility-based position sizing shared by backtests, live nodes and paper trading."""

from __future__ import annotations

from dataclasses import dataclass

MIN_SIZE_SCALE = 0.1
MIN_ATR_FRACTION = 0.001


@dataclass(frozen=True)
class EntryBracket:
    """Stop and target distances, in price units, for one prospective entry."""

    stop_distance: float
    target_distance: float


def effective_atr(atr: float, price: float) -> float:
    """ATR with a floor so a flat market cannot produce a zero-width stop."""
    return max(atr, price * MIN_ATR_FRACTION)


def entry_bracket(atr: float, price: float, stop_atr_mult: float, tp_atr_mult: float) -> EntryBracket:
    unit = effective_atr(atr, price)
    return EntryBracket(stop_distance=unit * stop_atr_mult, target_distance=unit * tp_atr_mult)


def risk_sized_quantity(
    *,
    equity: float,
    price: float,
    stop_distance: float,
    risk_pct: float,
    size_scale: float,
    max_notional: float,
) -> float:
    """Quantity that loses `risk_pct` of equity at the stop, capped by notional."""
    risk_dollars = equity * risk_pct * max(MIN_SIZE_SCALE, min(1.0, size_scale))
    by_risk = risk_dollars / max(stop_distance, 1e-9)
    by_notional = max(0.0, max_notional) / max(price, 1e-9)
    return min(by_risk, by_notional)
