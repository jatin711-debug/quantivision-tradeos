"""Performance statistics shared by the single-asset and portfolio reports."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
from nautilus_trader.backtest.engine import BacktestEngine

from nautilus_engine.backtest.significance import sharpe_confidence
from nautilus_engine.timeframes import NANOS_PER_SECOND

EquityHistory = List[Tuple[int, float, float]]   # (ts_ns, equity, drawdown fraction)
CurvePoint = Dict[str, Any]                      # {"time", "equity", "drawdown_pct"}

MAX_SERIALIZED_POINTS = 500


@dataclass(frozen=True)
class PerformanceStats:
    """Return and risk figures, rounded for reporting. Percentages are in percent."""

    final_equity: float
    total_return_pct: float
    annualized_return_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown_pct: float
    volatility_annual_pct: float
    sharpe_confidence_pct: float    # Chance that the true Sharpe ratio is above zero


@dataclass(frozen=True)
class TradeStats:
    total: int
    winners: int
    losers: int
    win_rate_pct: float
    profit_factor: float
    avg_win: float
    avg_loss: float
    expectancy: float


def performance_stats(
    equity: Sequence[float], initial_capital: float, bars_per_year: float, trials: int = 1,
) -> PerformanceStats:
    """
    Statistics of a marked-to-market equity series.

    The final value is the last mark, so open positions count at market price.
    The account balance would leave their unrealised profit or loss out. `trials`
    is the number of variants tried, see `significance.sharpe_confidence`.
    """
    curve = np.asarray([initial_capital, *equity], dtype=float)
    final = float(curve[-1])
    returns = np.diff(curve) / np.maximum(curve[:-1], 1e-9)

    growth = final / max(initial_capital, 1e-9)
    years = max(len(equity) / bars_per_year, 1e-4)
    annualized = growth ** (1.0 / years) - 1.0 if growth > 0 else -1.0

    volatility = float(np.std(returns)) if len(returns) > 1 else 0.0
    downside = returns[returns < 0]
    downside_vol = float(np.std(downside)) if len(downside) > 1 else 0.0
    mean, scale = (float(np.mean(returns)) if len(returns) else 0.0), math.sqrt(bars_per_year)

    peaks = np.maximum.accumulate(curve)
    max_drawdown = float(np.max((peaks - curve) / np.maximum(peaks, 1e-9)))

    return PerformanceStats(
        final_equity=round(final, 2),
        total_return_pct=round((growth - 1.0) * 100.0, 2),
        annualized_return_pct=round(annualized * 100.0, 2),
        sharpe_ratio=round(mean / volatility * scale, 3) if volatility > 1e-12 else 0.0,
        sortino_ratio=round(mean / downside_vol * scale, 3) if downside_vol > 1e-12 else 0.0,
        calmar_ratio=round(annualized / max_drawdown, 3) if max_drawdown > 1e-6 else 0.0,
        max_drawdown_pct=round(max_drawdown * 100.0, 2),
        volatility_annual_pct=round(volatility * scale * 100.0, 2),
        sharpe_confidence_pct=round(sharpe_confidence(returns, trials) * 100.0, 1),
    )


def trade_stats(pnls: Sequence[float]) -> TradeStats:
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    profit, loss = sum(wins), abs(sum(losses))
    return TradeStats(
        total=len(pnls),
        winners=len(wins),
        losers=len(losses),
        win_rate_pct=round(len(wins) / len(pnls) * 100.0, 2) if pnls else 0.0,
        profit_factor=round(profit / loss if loss > 1e-9 else profit, 3),
        avg_win=round(profit / len(wins), 2) if wins else 0.0,
        avg_loss=round(-loss / len(losses), 2) if losses else 0.0,
        expectancy=round(sum(pnls) / len(pnls), 2) if pnls else 0.0,
    )


def total_commissions(engine: BacktestEngine) -> float:
    """Sum of all commissions, from the `"1.23 USDT"` strings of the fills report."""
    fills = engine.trader.generate_order_fills_report()
    if fills is None or fills.empty:
        return 0.0
    total = 0.0
    for commissions in fills["commissions"]:
        items = commissions if isinstance(commissions, list) else [commissions]
        total += sum(float(str(item).split()[0]) for item in items if item)
    return round(total, 2)


def curve_points(history: EquityHistory) -> List[CurvePoint]:
    return [
        {"time": ts // NANOS_PER_SECOND, "equity": equity, "drawdown_pct": round(drawdown * 100.0, 3)}
        for ts, equity, drawdown in history
    ]


def thin_curve(points: List[CurvePoint], limit: int = MAX_SERIALIZED_POINTS) -> List[CurvePoint]:
    """Evenly sample a long curve for display, keeping its first and last points."""
    if len(points) <= limit:
        return points
    picks = np.linspace(0, len(points) - 1, limit).round().astype(int)
    return [points[i] for i in picks]


class CompoundedCurve:
    """Chains walk-forward folds as if each one reinvested the last one's equity."""

    def __init__(self, initial_capital: float):
        self.initial_capital = initial_capital
        self.equity = initial_capital
        self.max_drawdown = 0.0
        self.points: List[CurvePoint] = []
        self._peak = initial_capital

    def append(self, fold_points: List[CurvePoint]) -> None:
        """Add one fold's curve, which started from `initial_capital`."""
        scale = self.equity / self.initial_capital
        for point in fold_points:
            self.equity = point["equity"] * scale
            self._peak = max(self._peak, self.equity)
            drawdown = (self._peak - self.equity) / self._peak
            self.max_drawdown = max(self.max_drawdown, drawdown)
            self.points.append({
                "time": point["time"],
                "equity": round(self.equity, 2),
                "drawdown_pct": round(drawdown * 100.0, 3),
            })

    def sharpe_confidence_pct(self, trials: int = 1) -> float:
        curve = np.asarray([self.initial_capital, *(p["equity"] for p in self.points)])
        return round(sharpe_confidence(np.diff(curve) / curve[:-1], trials) * 100.0, 1)

    @property
    def total_return_pct(self) -> float:
        return round((self.equity / self.initial_capital - 1.0) * 100.0, 2)

    @property
    def max_drawdown_pct(self) -> float:
        return round(self.max_drawdown * 100.0, 2)
