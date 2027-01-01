"""Account-level circuit breakers shared by strategies, paper ledgers and brokers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Hashable, Optional

from nautilus_engine.config import RiskGuardrailConfig

LOSS_STREAK_COOLDOWN_MULT = 3


class BreachKind(str, Enum):
    DRAWDOWN = "drawdown"
    DAILY_LOSS = "daily_loss"


@dataclass(frozen=True)
class Breach:
    kind: BreachKind
    observed: float
    limit: float

    @property
    def message(self) -> str:
        label = "Max drawdown" if self.kind is BreachKind.DRAWDOWN else "Daily loss limit"
        return f"{label} breached ({self.observed:.2%} >= {self.limit:.2%})"


class EquityMonitor:
    """Tracks the equity peak and the day's opening equity, and reports breaches."""

    def __init__(self, max_drawdown_pct: float, max_daily_loss_pct: float, equity: float = 0.0):
        self.max_drawdown_pct = max_drawdown_pct
        self.max_daily_loss_pct = max_daily_loss_pct
        self.peak_equity = equity
        self.day_start_equity = equity
        self.day: Optional[Hashable] = None

    def update(self, equity: float, day: Hashable) -> Optional[Breach]:
        if day != self.day:
            self.day = day
            self.day_start_equity = equity
        self.peak_equity = max(self.peak_equity, equity)
        return self.check(equity)

    def check(self, equity: float) -> Optional[Breach]:
        drawdown = self.drawdown(equity)
        if drawdown >= self.max_drawdown_pct:
            return Breach(BreachKind.DRAWDOWN, drawdown, self.max_drawdown_pct)
        loss = self.daily_loss(equity)
        if loss >= self.max_daily_loss_pct:
            return Breach(BreachKind.DAILY_LOSS, loss, self.max_daily_loss_pct)
        return None

    def drawdown(self, equity: float) -> float:
        if self.peak_equity <= 0:
            return 0.0
        return max(0.0, (self.peak_equity - equity) / self.peak_equity)

    def daily_loss(self, equity: float) -> float:
        if self.day_start_equity <= 0:
            return 0.0
        return (self.day_start_equity - equity) / self.day_start_equity

    def rebase(self, equity: float) -> None:
        """
        Measure future losses from here. An operator reset must call this:
        otherwise the old peak trips the breaker again on the next update.
        """
        self.peak_equity = equity
        self.day_start_equity = equity


def loss_cooldown_bars(consecutive_losses: int, risk: RiskGuardrailConfig) -> int:
    """Bars to sit out after a loss. A losing streak extends the pause."""
    if consecutive_losses >= risk.max_consecutive_losses:
        return risk.cooldown_bars_after_loss * LOSS_STREAK_COOLDOWN_MULT
    return risk.cooldown_bars_after_loss
