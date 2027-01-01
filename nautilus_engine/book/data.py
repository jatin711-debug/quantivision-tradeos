"""Daily prices for the book, aligned to one row per calendar day."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional

import pandas as pd

from nautilus_engine.book.definition import COINS, ETFS
from nautilus_engine.config import AssetClassType
from nautilus_engine.data.catalog import MarketDataCatalog
from nautilus_engine.data.universe import load_universe
from nautilus_engine.timeframes import is_stale

# Backtests and live runs replay the rules from the same first day. A breakout
# position can be years old, and a shorter history would miss its entry.
FIRST_COIN_DAY = pd.Timestamp("2017-08-17", tz="UTC")       # Oldest BTCUSDT and ETHUSDT candle
FIRST_ETF_DAY = pd.Timestamp("2016-06-01", tz="UTC")
TIMEFRAME = "1d"


class BookDataError(RuntimeError):
    """The book needs every one of its markets. It is not traded on part of them."""


@dataclass(frozen=True)
class BookPrices:
    """
    `closes`      known after each UTC day ends. NaN when the market was shut.
    `executions`  the price an order decided after that day gets: a coin trades
                  at once, an ETF at its next open. NaN once that is in the future.
    """

    closes: pd.DataFrame
    executions: pd.DataFrame

    @classmethod
    def from_frames(cls, frames: Dict[str, pd.DataFrame]) -> "BookPrices":
        """`frames` holds closed daily candles per symbol, as returned by the catalog."""
        by_day = {symbol: df.set_axis(df.index.normalize()) for symbol, df in frames.items()}
        days = pd.date_range(
            min(df.index[0] for df in by_day.values()), max(df.index[-1] for df in by_day.values()), freq="D",
        )
        closes = pd.DataFrame({symbol: df["close"].reindex(days) for symbol, df in by_day.items()})
        executions = closes.copy()
        for symbol in ETFS:
            opens = by_day[symbol]["open"]
            next_open = opens.shift(-1).iloc[:-1].reindex(days).ffill()
            executions[symbol] = next_open.where(days < opens.index[-1])
        executions[list(COINS)] = executions[list(COINS)].ffill()
        return cls(closes, executions)


def load_book_prices(
    catalog: Optional[MarketDataCatalog] = None,
    *,
    refresh: bool = False,
    require_current: bool = False,
    now: Optional[datetime] = None,
) -> BookPrices:
    """Real daily prices for every market. Raises when one is missing or, if asked, out of date."""
    catalog = catalog or MarketDataCatalog()
    moment = pd.Timestamp(now or datetime.now(timezone.utc))
    frames: Dict[str, pd.DataFrame] = {}
    problems: Dict[str, str] = {}
    for asset_class, symbols, first_day in (
        (AssetClassType.CRYPTO, COINS, FIRST_COIN_DAY),
        (AssetClassType.EQUITIES, ETFS, FIRST_ETF_DAY),
    ):
        days = (moment - first_day).days
        universe = load_universe(
            catalog, symbols, asset_class, TIMEFRAME, bars=days + 1, days=days, refresh=refresh, with_funding=False,
        )
        frames.update(universe.frames)
        problems.update(universe.skipped)
        if require_current:
            newest = max((df.index[-1] for df in universe.frames.values()), default=moment)
            problems.update({
                symbol: f"out of date, last closed day {df.index[-1]:%Y-%m-%d}"
                for symbol, df in universe.frames.items()
                if df.index[-1] < newest or is_stale(df, asset_class, TIMEFRAME, now=moment)
            })
    if problems:
        raise BookDataError("; ".join(f"{symbol}: {reason}" for symbol, reason in sorted(problems.items())))
    return BookPrices.from_frames(frames)
