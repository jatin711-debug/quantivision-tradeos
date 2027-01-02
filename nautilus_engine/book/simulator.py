"""
Daily backtest of the diversified book, net of costs.

Positions are decided after a day's close and bought at the next price on offer.
Holdings drift with the market and are only traded back once they are
`NO_TRADE_BAND` away from target, exactly as the live rebalance does.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from nautilus_engine.backtest.metrics import PerformanceStats, performance_stats
from nautilus_engine.book.data import BookPrices
from nautilus_engine.book.definition import CASH_ETF, COINS, SYMBOLS, BookMode, target_weights

NO_TRADE_BAND = 0.01
COIN_COST_BPS = 30.0        # Alpaca's 25 bps taker fee plus 5 bps of spread and slippage
ETF_COST_BPS = 2.0          # No commission. Spread and slippage on very liquid funds
DAYS_PER_YEAR = 365.0

FIRST_TEST_DAY = pd.Timestamp("2018-08-01", tz="UTC")       # Every rule has its history by then
UNSEEN_FROM = pd.Timestamp("2024-01-01", tz="UTC")          # Rules and sizes were fixed on earlier data


@dataclass(frozen=True)
class BookRun:
    """One portfolio over one period."""

    name: str
    stats: PerformanceStats             # Sharpe ratio and its confidence are measured above cash
    yearly_returns_pct: Dict[int, float]
    yearly_turnover: float              # Value traded per year, as a multiple of equity
    yearly_cost_pct: float

    def to_dict(self) -> Dict[str, Any]:
        return {**self.__dict__, "stats": dict(self.stats.__dict__)}


@dataclass(frozen=True)
class SimulatedEquity:
    equity: pd.Series
    traded: pd.Series       # Value traded each day, as a share of equity
    costs: pd.Series


def simulate(targets: pd.DataFrame, executions: pd.DataFrame, cost_bps: pd.Series) -> SimulatedEquity:
    """Equity of 1.0 invested on the first row. Row t holds the result of trades made on row t - 1."""
    prices = executions[targets.columns].to_numpy()
    wanted = targets.to_numpy()
    rate = cost_bps.reindex(targets.columns).to_numpy() / 10_000.0
    units, cash = np.zeros(wanted.shape[1]), 1.0
    equity, traded, costs = np.ones(len(wanted)), np.zeros(len(wanted)), np.zeros(len(wanted))

    for i in range(len(wanted)):
        holdings = units * prices[i]
        equity[i] = cash + holdings.sum()
        gap = wanted[i] * equity[i] - holdings
        closing = (wanted[i] == 0.0) & (holdings != 0.0)
        trade = np.where(closing | (np.abs(gap) >= NO_TRADE_BAND * equity[i]), gap, 0.0)
        cost = float(np.abs(trade) @ rate)
        units += trade / prices[i]
        cash -= trade.sum() + cost
        traded[i], costs[i] = np.abs(trade).sum() / equity[i], cost / equity[i]

    index = targets.index
    return SimulatedEquity(pd.Series(equity, index), pd.Series(traded, index), pd.Series(costs, index))


def trading_costs(multiplier: float = 1.0) -> pd.Series:
    return multiplier * pd.Series({s: COIN_COST_BPS if s in COINS else ETF_COST_BPS for s in SYMBOLS})


def backtest_book(
    prices: BookPrices,
    start: pd.Timestamp = FIRST_TEST_DAY,
    end: Optional[pd.Timestamp] = None,
    cost_multiplier: float = 1.0,
    trials: int = 1,
) -> List[BookRun]:
    """
    The timed book, the same assets untimed, and SPY alone, over the same days.

    `trials` counts against the timed book only. The other two are benchmarks,
    not picks from a list of candidates.
    """
    executions = prices.executions.loc[start:end].dropna()
    if len(executions) < 60:
        raise ValueError(f"Only {len(executions)} days of prices between {start:%Y-%m-%d} and the end of the data")
    days = executions.index
    spy = pd.DataFrame(0.0, index=days, columns=list(SYMBOLS)).assign(SPY=1.0)
    portfolios = (
        ("Timed book", target_weights(prices.closes, BookMode.TIMED).loc[days], trials),
        ("Same assets, untimed", target_weights(prices.closes, BookMode.PASSIVE).loc[days], 1),
        ("SPY", spy, 1),
    )
    cash = executions[CASH_ETF] / executions[CASH_ETF].iloc[0]
    costs = trading_costs(cost_multiplier)
    return [
        _summarise(name, simulate(targets, executions, costs), cash, attempts)
        for name, targets, attempts in portfolios
    ]


def _summarise(name: str, result: SimulatedEquity, cash: pd.Series, trials: int) -> BookRun:
    equity = result.equity
    growth = performance_stats(equity.iloc[1:], 1.0, DAYS_PER_YEAR)
    above_cash = performance_stats((equity / cash).iloc[1:], 1.0, DAYS_PER_YEAR, trials)
    stats = PerformanceStats(**{
        **growth.__dict__,
        "sharpe_ratio": above_cash.sharpe_ratio,
        "sortino_ratio": above_cash.sortino_ratio,
        "sharpe_confidence_pct": above_cash.sharpe_confidence_pct,
    })
    year_ends = pd.concat([equity.iloc[:1], equity.groupby(equity.index.year).last()])
    years = len(equity) / DAYS_PER_YEAR
    return BookRun(
        name=name,
        stats=stats,
        yearly_returns_pct={
            int(year): round(float(change) * 100.0, 1)
            for year, change in year_ends.pct_change().iloc[1:].items()
        },
        yearly_turnover=round(float(result.traded.sum()) / years, 2),
        yearly_cost_pct=round(float(result.costs.sum()) / years * 100.0, 2),
    )
