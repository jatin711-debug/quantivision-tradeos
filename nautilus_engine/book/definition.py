"""
What the diversified book holds: its sleeves, their capital and the combined weights.

Two versions share the same assets. `TIMED` moves each sleeve in and out of the
market with the rules in `rules`. `PASSIVE` holds the same assets all the time,
and is the benchmark the timing has to beat.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, Tuple

import pandas as pd

from nautilus_engine.book import rules

COINS = ("BTCUSDT", "ETHUSDT")
ASSET_CLASS_ETFS = ("SPY", "EFA", "EEM", "IEF", "TLT", "GLD", "DBC", "VNQ")
DIP_ETFS = ("SPY", "QQQ")
CASH_ETF = "BIL"        # 1-3 month US Treasury bills

ETFS = tuple(dict.fromkeys((*ASSET_CLASS_ETFS, *DIP_ETFS, CASH_ETF)))
SYMBOLS = (*COINS, *ETFS)


class BookMode(str, Enum):
    TIMED = "timed"
    PASSIVE = "passive"


@dataclass(frozen=True)
class Sleeve:
    """`capital` is the share of equity the sleeve uses when it is fully invested."""

    name: str
    symbols: Tuple[str, ...]
    capital: float
    weights: Callable[[pd.DataFrame], pd.DataFrame]


def _hold(closes: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(1.0 / closes.shape[1], index=closes.index, columns=closes.columns)


# Capital gives every sleeve the same risk and the whole book 10% volatility,
# measured from August 2018 to December 2023. Later data played no part in it.
SLEEVES: Dict[BookMode, Tuple[Sleeve, ...]] = {
    BookMode.TIMED: (
        Sleeve("Crypto trend", COINS, 0.25, rules.coin_trend),
        Sleeve("Asset class trend", ASSET_CLASS_ETFS, 0.63, rules.etf_trend),
        Sleeve("Index dips", DIP_ETFS, 0.55, rules.dip_buying),
        Sleeve("Volatility-targeted SPY", ("SPY",), 0.28, rules.volatility_target),
    ),
    BookMode.PASSIVE: (
        Sleeve("Bitcoin", ("BTCUSDT",), 0.07, _hold),
        Sleeve("Asset classes", ASSET_CLASS_ETFS, 0.40, _hold),
        Sleeve("SPY", ("SPY",), 0.23, _hold),
    ),
}


def target_weights(closes: pd.DataFrame, mode: BookMode = BookMode.TIMED) -> pd.DataFrame:
    """
    Weight of every symbol after each day's closes, from `closes` with one row per calendar day.

    The book never borrows, and the coins' capital is kept in cash while it is
    unused: coins trade around the clock and cannot wait for an ETF sale at the
    next open. The funds share the rest, and Treasury bills fill what is left.
    """
    weights = pd.DataFrame(0.0, index=closes.index, columns=list(SYMBOLS))
    for sleeve in SLEEVES[mode]:
        sessions = closes[list(sleeve.symbols)].dropna()
        held = sleeve.weights(sessions).reindex(closes.index).ffill().fillna(0.0)
        weights[list(sleeve.symbols)] += sleeve.capital * held

    funds = list(ETFS)
    room = 1.0 - sum(sleeve.capital for sleeve in SLEEVES[mode] if set(sleeve.symbols) <= set(COINS))
    weights[funds] = weights[funds].div((weights[funds].sum(axis=1) / room).clip(lower=1.0), axis=0)
    weights[CASH_ETF] += (room - weights[funds].sum(axis=1)).clip(lower=0.0)
    return weights
