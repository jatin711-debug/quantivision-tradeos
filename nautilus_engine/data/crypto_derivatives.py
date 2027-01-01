"""
Free perpetual funding history and spot-perp premium. No API keys needed.

Every source is converted to the same 8-hour settlements, so a z-score or a
payment means the same thing whichever source answered:

1. Binance public archive (`data.binance.vision`): complete months
2. Hyperliquid, OKX or Gate.io, in that order: the days since, or everything
   when the archive is unavailable

Alignment to candles only ever looks backwards, so strategies never see a
rate before it was settled.
"""

from __future__ import annotations

import io
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests

logger = logging.getLogger(__name__)

SETTLEMENT = pd.Timedelta(hours=8)
SETTLEMENTS_PER_YEAR = 3 * 365
ZSCORE_SETTLEMENTS = 60             # 20 days
MAX_FUNDING_AGE = pd.Timedelta(days=1)

ARCHIVE_URL = "https://data.binance.vision/data/futures/um/monthly/fundingRate"
ARCHIVE_WORKERS = 8
HYPERLIQUID_PAGE_HOURS = 500
OKX_MAX_PAGES = 5
BPS = 10_000.0

FUNDING_COLUMNS = ["funding_rate_8h", "funding_ann_pct", "perp_premium_bps"]


def fetch_funding_history(symbol: str = "BTCUSDT", days: int = 120, timeout: float = 8.0) -> pd.DataFrame:
    """
    Funding settled over the last `days`, one row per 8-hour settlement (UTC).

    Columns: `funding_rate_8h` (fraction of notional that longs pay shorts),
    `funding_ann_pct` and `perp_premium_bps`. Empty when no source has the coin.
    """
    coin = _base_coin(symbol)
    now = pd.Timestamp(datetime.now(timezone.utc))
    start = (now - timedelta(days=days)).floor(SETTLEMENT)

    archived = _payments_or_empty(_fetch_binance_archive, coin, start, now, timeout)
    recent_from = archived.index[-1] if len(archived) else start
    recent = _empty_payments()
    for source in (_fetch_hyperliquid, _fetch_okx, _fetch_gate):
        recent = _payments_or_empty(source, coin, recent_from, now, timeout)
        if len(recent):
            break
    parts = [part for part in (archived, recent[recent.index > recent_from]) if len(part)]
    return _settlements(pd.concat(parts) if parts else _empty_payments(), now)


def align_derivatives_to_ohlcv(
    ohlcv_df: pd.DataFrame, funding_df: Optional[pd.DataFrame],
) -> Dict[int, Tuple[float, float, float]]:
    """
    Funding known at each bar's open: ts_ns -> (annual %, z-score, premium bps).

    A bar without a settlement in the day before it gets zeros. Carrying an old
    rate forward would invent a signal where there is no data.
    """
    if funding_df is None or funding_df.empty:
        return {}

    ann = funding_df["funding_ann_pct"]
    window = ann.rolling(ZSCORE_SETTLEMENTS, min_periods=10)
    zscore = ((ann - window.mean()) / window.std().replace(0, np.nan)).clip(-4.0, 4.0)
    right = pd.DataFrame(
        {"ann": ann, "zscore": zscore, "premium": funding_df["perp_premium_bps"]}
    ).sort_index()
    left = pd.DataFrame(index=ohlcv_df.index.as_unit("ns")).sort_index()
    right.index = right.index.as_unit("ns")
    merged = pd.merge_asof(
        left, right, left_index=True, right_index=True, direction="backward", tolerance=MAX_FUNDING_AGE,
    ).fillna(0.0)
    return {
        int(ts.value): (float(ann), float(z), float(premium))
        for ts, ann, z, premium in merged.itertuples()
    }


def funding_coverage(funding_df: Optional[pd.DataFrame], start: pd.Timestamp, end: pd.Timestamp) -> float:
    """Share of the settlements between two times that `funding_df` contains, from 0 to 1."""
    expected = max(1, math.floor((end - start) / SETTLEMENT))
    if funding_df is None or funding_df.empty:
        return 0.0
    return min(1.0, int(funding_df.index.to_series().between(start, end, inclusive="right").sum()) / expected)


# ----------------------------------------------------------------------
# Sources. Each returns the individual payments: index = time paid,
# `rate` = fraction of notional, `premium_bps` = perp over spot if known.
# ----------------------------------------------------------------------

Payments = pd.DataFrame
Source = Callable[[str, pd.Timestamp, pd.Timestamp, float], Payments]


def _fetch_binance_archive(coin: str, start: pd.Timestamp, now: pd.Timestamp, timeout: float) -> Payments:
    """Monthly files. A month without one is skipped: not listed yet, or not published yet."""
    def month(period: pd.Period) -> Payments:
        name = f"{coin}USDT"
        resp = requests.get(f"{ARCHIVE_URL}/{name}/{name}-fundingRate-{period}.zip", timeout=timeout)
        if resp.status_code == 404:
            return _empty_payments()
        resp.raise_for_status()
        rows = pd.read_csv(io.BytesIO(resp.content), compression="zip")
        return _payments(rows["calc_time"], rows["last_funding_rate"])

    naive = start.tz_localize(None), now.tz_localize(None)
    months = pd.period_range(*naive, freq="M")[:-1]     # The current month is never complete
    with ThreadPoolExecutor(ARCHIVE_WORKERS) as pool:
        frames = [frame for frame in pool.map(month, months) if len(frame)]
    payments = pd.concat(frames) if frames else _empty_payments()
    return payments[payments.index > start]


def _fetch_hyperliquid(coin: str, start: pd.Timestamp, now: pd.Timestamp, timeout: float) -> Payments:
    """Hourly funding with the spot-perp premium, paged forward from `start`."""
    rows: List[Dict] = []
    cursor = int(start.timestamp() * 1000)
    pages = math.ceil((now - start) / pd.Timedelta(hours=HYPERLIQUID_PAGE_HOURS)) + 1
    for _ in range(pages):
        resp = requests.post(
            "https://api.hyperliquid.xyz/info",
            json={"type": "fundingHistory", "coin": coin, "startTime": cursor},
            timeout=timeout,
        )
        batch = resp.json() if resp.ok else []
        if not batch:
            break
        rows.extend(batch)
        cursor = int(batch[-1]["time"]) + 1
    return _payments(
        [r["time"] for r in rows],
        [r["fundingRate"] for r in rows],
        [float(r.get("premium") or 0.0) * BPS for r in rows],
    )


def _fetch_okx(coin: str, start: pd.Timestamp, now: pd.Timestamp, timeout: float) -> Payments:
    rows: List[Dict] = []
    params = {"instId": f"{coin}-USDT-SWAP", "limit": "100"}
    for _ in range(OKX_MAX_PAGES):
        resp = requests.get(
            "https://www.okx.com/api/v5/public/funding-rate-history", params=params, timeout=timeout,
        )
        batch = (resp.json().get("data") or []) if resp.ok else []
        if not batch:
            break
        rows.extend(batch)
        params["after"] = batch[-1]["fundingTime"]
        if int(params["after"]) <= start.timestamp() * 1000:
            break
    return _payments([r["fundingTime"] for r in rows], [r["fundingRate"] for r in rows])


def _fetch_gate(coin: str, start: pd.Timestamp, now: pd.Timestamp, timeout: float) -> Payments:
    resp = requests.get(
        "https://api.gateio.ws/api/v4/futures/usdt/funding_rate",
        params={"contract": f"{coin}_USDT", "limit": 500},
        timeout=timeout,
    )
    rows = resp.json() if resp.ok else []
    return _payments([int(r["t"]) * 1000 for r in rows], [r["r"] for r in rows])


def _payments_or_empty(
    source: Source, coin: str, start: pd.Timestamp, now: pd.Timestamp, timeout: float,
) -> Payments:
    try:
        payments = source(coin, start, now, timeout)
    except Exception as exc:
        logger.warning("Funding source %s failed for %s: %s", source.__name__.lstrip("_"), coin, exc)
        return _empty_payments()
    return payments[~payments.index.duplicated(keep="last")].sort_index()


def _payments(times_ms, rates, premiums_bps=0.0) -> Payments:
    index = pd.to_datetime(pd.Series(times_ms, dtype="int64"), unit="ms", utc=True)
    return pd.DataFrame(
        {
            "rate": np.asarray(rates, dtype=float),
            "premium_bps": np.asarray(premiums_bps, dtype=float) if len(index) else [],
        },
        index=pd.DatetimeIndex(index),
    )


def _empty_payments() -> Payments:
    return _payments([], [])


def _settlements(payments: Payments, now: pd.Timestamp) -> pd.DataFrame:
    """Add up hourly, 4-hour and 8-hour payments into one rate per finished 8-hour period."""
    if payments.empty:
        return pd.DataFrame(columns=FUNDING_COLUMNS, dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    # Venues stamp a payment a few milliseconds after the hour it belongs to
    periods = payments.set_axis(payments.index.round("min")).resample(
        SETTLEMENT, closed="right", label="right",
    )
    rate = periods["rate"].sum(min_count=1)
    out = pd.DataFrame({
        "funding_rate_8h": rate,
        "funding_ann_pct": rate * SETTLEMENTS_PER_YEAR * 100.0,
        "perp_premium_bps": periods["premium_bps"].mean(),
    }).dropna()
    return out[out.index <= now]


def _base_coin(symbol: str) -> str:
    s = symbol.upper().replace("-", "").replace("/", "")
    for suffix in ("USDT", "USDC", "USD", "PERP"):
        if s.endswith(suffix) and len(s) > len(suffix):
            return s[: -len(suffix)]
    return s
