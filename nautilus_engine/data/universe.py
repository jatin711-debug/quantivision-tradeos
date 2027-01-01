"""Loads candles and funding for a basket of symbols, and records what is missing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

import pandas as pd

from nautilus_engine.config import AssetClassType
from nautilus_engine.data.catalog import MarketDataCatalog, is_synthetic
from nautilus_engine.data.crypto_derivatives import (
    align_derivatives_to_ohlcv,
    fetch_funding_history,
)

MIN_FUNDING_DAYS = 90

FundingLookup = Dict[int, Tuple[float, float, float]]   # bar open ns -> (annual %, z-score, premium bps)


@dataclass
class Universe:
    """Closed candles per symbol, and the reason each other symbol was left out."""

    frames: Dict[str, pd.DataFrame] = field(default_factory=dict)
    funding: Dict[str, FundingLookup] = field(default_factory=dict)
    skipped: Dict[str, str] = field(default_factory=dict)

    @property
    def synthetic_symbols(self) -> List[str]:
        return sorted(symbol for symbol, df in self.frames.items() if is_synthetic(df))

    def skip(self, symbol: str, reason: str) -> None:
        self.frames.pop(symbol, None)
        self.funding.pop(symbol, None)
        self.skipped[symbol] = reason


def load_universe(
    catalog: MarketDataCatalog,
    symbols: Sequence[str],
    asset_class: AssetClassType,
    timeframe: str,
    *,
    bars: int,
    days: int,
    refresh: bool = False,
    allow_synthetic: bool = False,
    with_funding: bool = True,
) -> Universe:
    """Load every symbol it can. Callers decide whether a partial basket is acceptable."""
    universe = Universe()
    for symbol in dict.fromkeys(s.strip().upper() for s in symbols):
        try:
            df = catalog.load_ohlcv(
                asset_class=asset_class,
                symbol=symbol,
                timeframe=timeframe,
                limit=bars,
                days=days,
                refresh=refresh,
                allow_synthetic_fallback=allow_synthetic,
                closed_only=True,
            )
        except Exception as exc:
            universe.skip(symbol, f"no data: {exc}")
            continue
        universe.frames[symbol] = df
        if asset_class == AssetClassType.CRYPTO and with_funding:
            funding = fetch_funding_history(symbol, days=max(MIN_FUNDING_DAYS, days))
            if not funding.empty:
                universe.funding[symbol] = align_derivatives_to_ohlcv(df, funding)
    return universe
