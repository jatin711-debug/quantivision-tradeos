"""Loads what the pair's rules need from Binance, for every perpetual that could qualify."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Callable, Dict, Iterable, Optional, TypeVar

import pandas as pd

from nautilus_engine.crypto_pair.rules import (
    CANDLE_DAYS,
    FUNDING_DAYS,
    MIN_LISTED_DAYS,
    WEEK,
    PairMarket,
    universe,
)
from nautilus_engine.data.binance_futures import CONNECTIONS, BinanceDataError, BinanceFuturesData

# Stablecoins, indices and one broken listing. Their prices say nothing about demand
EXCLUDED = frozenset({
    "USDCUSDT", "BUSDUSDT", "TUSDUSDT", "FDUSDUSDT", "USDPUSDT",
    "BTCDOMUSDT", "DEFIUSDT", "FOOTBALLUSDT", "BLUEBIRDUSDT", "BTCSTUSDT",
})
DAY = pd.Timedelta(days=1)
T = TypeVar("T")


def load_pair_market(source: BinanceFuturesData, now: Optional[datetime] = None) -> PairMarket:
    """
    Market data up to the last complete UTC day, for weights on that day.

    Raises unless every perpetual is delivered. One that is missing would move
    others across the line between buying, shorting and leaving alone.
    """
    today = pd.Timestamp(now or datetime.now(timezone.utc)).floor("D")
    days = pd.date_range(end=today - DAY, periods=CANDLE_DAYS, freq="D")
    listed_by = days[-1] - DAY * (MIN_LISTED_DAYS - 1)
    symbols = sorted(
        perpetual.symbol
        for perpetual in source.perpetuals().values()
        if perpetual.is_trading and perpetual.symbol not in EXCLUDED and perpetual.listed.floor("D") <= listed_by
    )
    candles = _for_each(symbols, lambda symbol: source.daily_candles(symbol, CANDLE_DAYS + 1))
    closes, volume, taker_buy = (
        pd.DataFrame({symbol: frame[column].reindex(days) for symbol, frame in candles.items()}, index=days)
        for column in ("close", "volume", "taker_buy")
    )
    closes = closes.where(volume > 0)       # A halted market repeats its last price
    if closes.iloc[-1].notna().sum() < closes.shape[1] / 2:
        raise BinanceDataError(f"The candles for {days[-1]:%Y-%m-%d} are not complete yet. Run again in a few minutes")

    members = universe(closes, volume).iloc[-WEEK:].any()
    window = days[-FUNDING_DAYS:]
    funding = pd.DataFrame(
        _for_each(members.index[members], lambda symbol: _daily_funding(source, symbol, window)), index=window,
    )
    if funding.notna().any().sum() < funding.shape[1] / 2:
        raise BinanceDataError("Binance reports no recent funding for most markets")
    # The backtest counts a day without a payment as zero, and so does this
    return PairMarket(closes, volume, taker_buy, funding.fillna(0.0).reindex(index=days, columns=closes.columns))


def _daily_funding(source: BinanceFuturesData, symbol: str, days: pd.DatetimeIndex) -> pd.Series:
    """Payments added up per day, NaN without any. Midnight belongs to the day that begins."""
    payments = source.funding(symbol, after=days[0] - pd.Timedelta(milliseconds=1))["rate"]
    return payments.groupby(payments.index.floor("D")).sum().reindex(days)


def _for_each(symbols: Iterable[str], load: Callable[[str], T]) -> Dict[str, T]:
    symbols = list(symbols)
    with ThreadPoolExecutor(CONNECTIONS) as pool:
        return dict(zip(symbols, pool.map(load, symbols)))
