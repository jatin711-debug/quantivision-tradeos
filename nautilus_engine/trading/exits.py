"""
Protective-exit rules: stop, target, breakeven/ATR trail and time stop.

The Nautilus strategies and the paper ledger both drive their exits through
`BracketState.advance`, so the two cannot drift apart. They still differ in
*when* they look: the ledger also checks live quotes between bar closes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from nautilus_engine.trading.costs import BPS
from nautilus_engine.trading.sizing import EntryBracket, effective_atr


class ExitReason(str, Enum):
    STOP_LOSS = "STOP_LOSS"
    TAKE_PROFIT = "TAKE_PROFIT"
    TIME_STOP = "TIME_STOP"


@dataclass(frozen=True)
class ExitPolicy:
    """Tunable exit parameters. These defaults are the single source of truth."""

    breakeven_trigger_r: float = 1.5    # Protect the trade once it is +1.5R
    trailing_atr_mult: float = 2.5      # Then trail this many ATR behind the best price
    max_holding_bars: int = 120         # Exit trades that go nowhere
    trailing_enabled: bool = True


@dataclass
class BracketState:
    """Mutable protective state of one open position."""

    direction: int                      # +1 long, -1 short
    entry_price: float
    stop_price: float
    target_price: float
    initial_risk: float
    best_price: float
    bars_held: int = 0
    trailing_active: bool = False

    @classmethod
    def open(cls, direction: int, entry_price: float, bracket: EntryBracket) -> "BracketState":
        return cls(
            direction=direction,
            entry_price=entry_price,
            stop_price=entry_price - direction * bracket.stop_distance,
            target_price=entry_price + direction * bracket.target_distance,
            initial_risk=bracket.stop_distance,
            best_price=entry_price,
        )

    def advance(
        self,
        *,
        high: float,
        low: float,
        close: float,
        atr: float,
        policy: ExitPolicy,
        round_trip_bps: float,
        completed: bool = True,
    ) -> Optional[ExitReason]:
        """
        Apply one price observation and return the exit it triggers, if any.

        When a bar spans both levels the stop is assumed to have been hit first.
        Only completed bars age the trade or move the trail.
        """
        if completed:
            self.bars_held += 1

        favourable, adverse = (high, low) if self.direction > 0 else (low, high)
        if self._beyond(favourable, self.best_price):
            self.best_price = favourable

        if not self._beyond(adverse, self.stop_price):
            return ExitReason.STOP_LOSS
        if not self._beyond(self.target_price, favourable):
            return ExitReason.TAKE_PROFIT
        if not completed:
            return None

        self._trail(effective_atr(atr, close), policy, round_trip_bps)
        return ExitReason.TIME_STOP if self.bars_held >= policy.max_holding_bars else None

    def _beyond(self, price: float, reference: float) -> bool:
        """Is `price` strictly on the profitable side of `reference`?"""
        return (price - reference) * self.direction > 0

    def _trail(self, atr: float, policy: ExitPolicy, round_trip_bps: float) -> None:
        if not policy.trailing_enabled or self.initial_risk <= 0:
            return
        gain = (self.best_price - self.entry_price) * self.direction
        if gain < policy.breakeven_trigger_r * self.initial_risk:
            return
        self.trailing_active = True
        breakeven = self.entry_price * (1.0 + self.direction * round_trip_bps / BPS)
        trail = self.best_price - self.direction * atr * policy.trailing_atr_mult
        for candidate in (breakeven, trail):
            if self._beyond(candidate, self.stop_price):
                self.stop_price = candidate
