"""
The rules of the crypto pair, with published, fixed parameters.

Every frame has one row per UTC day and one column per perpetual. A row depends
on that day and earlier ones only. Change a parameter and the results in
docs/strategy_validation.md no longer describe the rule.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

UNIVERSE_SIZE = 50
VOLUME_DAYS = 90
MIN_VOLUME_DAYS = 60
MIN_LISTED_DAYS = 180

WEEK = 7
TAIL = 0.20                         # Buy the top fifth, short the bottom fifth
MIN_MARKETS = 20                    # Too few to rank below this

FLOW_DEVIATION_WEEKS = 30
MIN_DEVIATION_WEEKS = 15
FUNDING_WINDOWS = (7, 14, 30)

# Equal risk in both, and 10% volatility for the pair, measured from October 2020
# to December 2023. Later data played no part in it.
FLOW_CAPITAL = 0.29
FUNDING_CAPITAL = 0.32

# Days of candles and of funding that the newest row of weights depends on
CANDLE_DAYS = WEEK * FLOW_DEVIATION_WEEKS + 2 * WEEK
FUNDING_DAYS = max(FUNDING_WINDOWS) + WEEK


@dataclass(frozen=True)
class PairMarket:
    """Complete days only. NaN before a perpetual was listed."""

    closes: pd.DataFrame            # NaN on days without a trade too
    volume: pd.DataFrame            # In USDT
    taker_buy: pd.DataFrame         # The part of `volume` bought by market orders
    funding: pd.DataFrame           # Sum of the day's rates, paid by longs to shorts


def pair_weights(market: PairMarket) -> pd.DataFrame:
    """Weight of every perpetual after each day's close. Negative weights are short positions."""
    members = universe(market.closes, market.volume)
    weights = (
        FLOW_CAPITAL * taker_flow(market.volume, market.taker_buy, members)
        + FUNDING_CAPITAL * funding_carry(market.funding, members)
    )
    return weights.where(market.closes.notna(), 0.0)


def universe(closes: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    """The most traded perpetuals that have been listed for half a year, as known on each day."""
    listed = closes.notna() & (closes.notna().cumsum() >= MIN_LISTED_DAYS)
    active = volume.where(volume > 0)
    liquidity = active.rolling(VOLUME_DAYS, min_periods=MIN_VOLUME_DAYS).median().where(listed)
    return liquidity.rank(axis=1, ascending=False) <= UNIVERSE_SIZE


def taker_flow(volume: pd.DataFrame, taker_buy: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    """
    Buy what market orders bought most over the past week, short what they sold most.

    The week's balance of buying and selling is compared with how much it
    usually varies for the same perpetual.
    """
    bought = taker_buy.rolling(WEEK).sum()
    sold = (volume - taker_buy).rolling(WEEK).sum()
    balance = np.log(bought.where(bought > 0)) - np.log(sold.where(sold > 0))
    # One value a week, so that the weeks do not overlap, for each weekday
    deviation = pd.concat([
        balance.iloc[weekday::WEEK].rolling(FLOW_DEVIATION_WEEKS, min_periods=MIN_DEVIATION_WEEKS).std()
        for weekday in range(WEEK)
    ]).sort_index()
    return _held_for_a_week(_long_short(balance / deviation, members))


def funding_carry(funding: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    """Buy the perpetuals with the lowest funding and short the highest, averaged over three look-backs."""
    books = [_long_short(-funding.rolling(days).mean(), members) for days in FUNDING_WINDOWS]
    return _held_for_a_week(sum(books) / len(books))


def _long_short(signal: pd.DataFrame, members: pd.DataFrame) -> pd.DataFrame:
    """
    Half the capital in the highest fifth, half short in the lowest, equal weights.

    Markets with the same signal share a rank. When more than a fifth tie at one
    end, as funding does at its default rate, nobody qualifies and that side stays empty.
    """
    signal = signal.where(members)
    rank = signal.rank(axis=1, pct=True)
    long = _equal_shares(rank > 1.0 - TAIL)
    short = _equal_shares(rank <= TAIL)
    return (0.5 * long - 0.5 * short).where(signal.count(axis=1) >= MIN_MARKETS, 0.0)


def _equal_shares(chosen: pd.DataFrame) -> pd.DataFrame:
    return chosen.astype(float).div(chosen.sum(axis=1).clip(lower=1), axis=0)


def _held_for_a_week(weights: pd.DataFrame) -> pd.DataFrame:
    """A seventh of the capital is renewed every day, so that no weekday is special."""
    return weights.rolling(WEEK, min_periods=1).mean()
