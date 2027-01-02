"""Round-trip trading cost estimates and the fee-edge gate built on them."""

from __future__ import annotations

from nautilus_engine.config import ExecutionCostProfile

BPS = 10_000.0


def round_trip_cost_bps(costs: ExecutionCostProfile, *, maker_entry: bool = False) -> float:
    """Fees plus spread for one entry and one exit. Exits always cross the spread."""
    entry_fee = costs.maker_fee if maker_entry else costs.taker_fee
    spread_crossings = 1 if maker_entry else 2
    return (entry_fee + costs.taker_fee) * BPS + costs.half_spread_bps * spread_crossings


def reward_bps(target_distance: float, price: float) -> float:
    return target_distance / max(price, 1e-9) * BPS


def clears_costs(
    target_distance: float,
    price: float,
    round_trip_bps: float,
    min_reward_to_cost: float,
) -> bool:
    """Refuse trades whose take-profit cannot pay for the round trip several times over."""
    return reward_bps(target_distance, price) >= round_trip_bps * min_reward_to_cost
