"""
Canonical bar timeframes: durations, annualisation factors and bar completeness.

Providers stamp a bar with its *open* time, so a bar only becomes usable once
`open + duration` has passed. Everything that needs to know how long a bar
lasts, how many fit in a year or whether one has closed should ask this module.
"""

from __future__ import annotations

import math
from datetime import datetime, time, timedelta, timezone
from typing import Dict, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from nautilus_engine.config import AssetClassType

NANOS_PER_SECOND = 1_000_000_000

TIMEFRAME_SECONDS: Dict[str, int] = {
    "1s": 1,
    "5s": 5,
    "15s": 15,
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "15m": 900,
    "30m": 1_800,
    "1h": 3_600,
    "4h": 14_400,
    "1d": 86_400,
}

_SECONDS_PER_YEAR = 365 * 86_400
_EQUITY_SESSIONS_PER_YEAR = 252
_EQUITY_SESSION_SECONDS = int(6.5 * 3_600)

_US_EASTERN = ZoneInfo("America/New_York")
_EQUITY_SESSION_CLOSE = time(16, 0)

# Over a holiday weekend Friday's daily bar stays the newest until Tuesday's close,
# four days later. One more day of slack tolerates an unscheduled closure.
_EQUITY_MAX_CLOSED_GAP = timedelta(days=5)


def timeframe_seconds(timeframe: str) -> int:
    """Duration of one bar. Raises on an unknown timeframe instead of guessing."""
    try:
        return TIMEFRAME_SECONDS[timeframe.lower()]
    except KeyError:
        raise ValueError(
            f"Unsupported timeframe '{timeframe}'. Choose from {list(TIMEFRAME_SECONDS)}"
        ) from None


def timeframe_nanos(timeframe: str) -> int:
    return timeframe_seconds(timeframe) * NANOS_PER_SECOND


def bars_per_year(asset_class: AssetClassType, timeframe: str) -> float:
    """Bars in a trading year: 365 x 24h for crypto, 252 x 6.5h for US equities."""
    seconds = timeframe_seconds(timeframe)
    if asset_class == AssetClassType.CRYPTO:
        return _SECONDS_PER_YEAR / seconds
    # Providers emit a short final bar when the session is not a whole multiple.
    return float(_EQUITY_SESSIONS_PER_YEAR * math.ceil(_EQUITY_SESSION_SECONDS / seconds))


def bar_close_time(open_time: pd.Timestamp, asset_class: AssetClassType, timeframe: str) -> pd.Timestamp:
    """When a provider-stamped bar is final."""
    if asset_class == AssetClassType.EQUITIES and timeframe.lower() == "1d":
        # Daily equity bars are stamped midnight Eastern but end with the session.
        session = open_time.tz_convert(_US_EASTERN).date()
        return pd.Timestamp(datetime.combine(session, _EQUITY_SESSION_CLOSE, _US_EASTERN)).tz_convert("UTC")
    return open_time + pd.Timedelta(seconds=timeframe_seconds(timeframe))


def drop_forming_bar(
    df: pd.DataFrame,
    asset_class: AssetClassType,
    timeframe: str,
    now: Optional[datetime] = None,
) -> pd.DataFrame:
    """Remove trailing bars that have not closed yet, so signals never use partial data."""
    moment = pd.Timestamp(now or datetime.now(timezone.utc))
    end = len(df)
    while end and bar_close_time(df.index[end - 1], asset_class, timeframe) > moment:
        end -= 1
    return df.iloc[:end]


def is_stale(
    df: pd.DataFrame,
    asset_class: AssetClassType,
    timeframe: str,
    now: Optional[datetime] = None,
) -> bool:
    """True when the newest closed bar is too old to base an order on."""
    if df.empty:
        return True
    moment = pd.Timestamp(now or datetime.now(timezone.utc))
    allowance = timedelta(seconds=2 * timeframe_seconds(timeframe))
    if asset_class == AssetClassType.EQUITIES:
        allowance = max(allowance, _EQUITY_MAX_CLOSED_GAP)
    return moment - bar_close_time(df.index[-1], asset_class, timeframe) > allowance
