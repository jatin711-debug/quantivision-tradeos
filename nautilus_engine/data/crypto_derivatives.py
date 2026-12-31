"""
Free Global Crypto Derivatives Data Loader (Funding Rate & Spot-Perp Basis).

Cascades automatically across globally accessible public endpoints with ZERO API keys:
1. Hyperliquid (`api.hyperliquid.xyz/info`) — hourly fundingRate + exact spot-perp premium
2. OKX (`www.okx.com/api/v5/public/funding-rate-history`) — 8h funding history
3. Gate.io (`api.gateio.ws/api/v4/futures/usdt/funding_rate`) — 8h funding history

All series are aligned strictly causally (`merge_asof(..., direction="backward")`)
so strategies NEVER suffer look-ahead bias.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests

logger = logging.getLogger(__name__)


def _base_coin(symbol: str) -> str:
    s = symbol.upper().replace("-", "").replace("/", "")
    for suffix in ("USDT", "USDC", "USD", "PERP"):
        if s.endswith(suffix) and len(s) > len(suffix):
            return s[: -len(suffix)]
    return s


def fetch_funding_history(
    symbol: str = "BTCUSDT",
    days: int = 120,
    timeout: float = 8.0,
) -> pd.DataFrame:
    """
    Fetch free perpetual funding rate (and spot-perp premium where available).
    Returns UTC-indexed DataFrame with columns:
        ['funding_rate_8h', 'funding_ann_pct', 'perp_premium_bps']
    """
    coin = _base_coin(symbol)
    now = datetime.now(timezone.utc)
    start_dt = now - timedelta(days=days)
    start_ms = int(start_dt.timestamp() * 1000)

    # 1. Hyperliquid (hourly funding + spot-perp premium, paginated 500/req, zero geo-blocks)
    try:
        rows: List[Dict] = []
        cursor = start_ms
        for _ in range(12):  # Up to ~6000 hourly rows (~250 days)
            resp = requests.post(
                "https://api.hyperliquid.xyz/info",
                json={"type": "fundingHistory", "coin": coin, "startTime": cursor},
                timeout=timeout,
            )
            if not resp.ok:
                break
            batch = resp.json()
            if not batch:
                break
            rows.extend(batch)
            last_t = int(batch[-1]["time"])
            if len(batch) < 400 or last_t <= cursor:
                break
            cursor = last_t + 1

        if rows:
            df = pd.DataFrame(
                [
                    {
                        "timestamp": pd.to_datetime(int(r["time"]), unit="ms", utc=True),
                        # Hyperliquid fundingRate is 1h -> multiply by 8 for standard 8h funding equiv
                        "funding_rate_8h": float(r["fundingRate"]) * 8.0,
                        "perp_premium_bps": float(r.get("premium", 0.0)) * 10_000.0,
                    }
                    for r in rows
                ]
            ).set_index("timestamp")
            df = df[~df.index.duplicated(keep="last")].sort_index()
            df["funding_ann_pct"] = df["funding_rate_8h"] * 3.0 * 365.0 * 100.0
            return df
    except Exception as exc:
        logger.debug("Hyperliquid funding fetch failed for %s: %s", symbol, exc)

    # 2. OKX public funding rate history (8h funding)
    try:
        inst_id = f"{coin}-USDT-SWAP"
        rows = []
        after: Optional[str] = None
        for _ in range(5):
            params: Dict[str, str] = {"instId": inst_id, "limit": "100"}
            if after:
                params["after"] = after
            resp = requests.get(
                "https://www.okx.com/api/v5/public/funding-rate-history",
                params=params,
                timeout=timeout,
            )
            if not resp.ok:
                break
            data = resp.json().get("data") or []
            if not data:
                break
            rows.extend(data)
            after = data[-1]["fundingTime"]
            if int(after) <= start_ms:
                break

        if rows:
            df = pd.DataFrame(
                [
                    {
                        "timestamp": pd.to_datetime(int(r["fundingTime"]), unit="ms", utc=True),
                        "funding_rate_8h": float(r["fundingRate"]),
                        "perp_premium_bps": 0.0,
                    }
                    for r in rows
                ]
            ).set_index("timestamp")
            df = df[~df.index.duplicated(keep="last")].sort_index()
            df["funding_ann_pct"] = df["funding_rate_8h"] * 3.0 * 365.0 * 100.0
            return df
    except Exception as exc:
        logger.debug("OKX funding fetch failed for %s: %s", symbol, exc)

    # 3. Gate.io public funding history
    try:
        contract = f"{coin}_USDT"
        resp = requests.get(
            "https://api.gateio.ws/api/v4/futures/usdt/funding_rate",
            params={"contract": contract, "limit": 500},
            timeout=timeout,
        )
        if resp.ok:
            data = resp.json()
            if data:
                df = pd.DataFrame(
                    [
                        {
                            "timestamp": pd.to_datetime(int(r["t"]), unit="s", utc=True),
                            "funding_rate_8h": float(r["r"]),
                            "perp_premium_bps": 0.0,
                        }
                        for r in data
                    ]
                ).set_index("timestamp")
                df = df[~df.index.duplicated(keep="last")].sort_index()
                df["funding_ann_pct"] = df["funding_rate_8h"] * 3.0 * 365.0 * 100.0
                return df
    except Exception as exc:
        logger.debug("Gate.io funding fetch failed for %s: %s", symbol, exc)

    return pd.DataFrame(columns=["funding_rate_8h", "funding_ann_pct", "perp_premium_bps"])


def align_derivatives_to_ohlcv(
    ohlcv_df: pd.DataFrame,
    funding_df: pd.DataFrame,
) -> Dict[int, Tuple[float, float, float]]:
    """
    Causally align funding & spot-perp basis to OHLCV bar timestamps (ts_ns).
    Returns lookup dict: ts_ns -> (funding_ann_pct, funding_zscore, perp_premium_bps).
    """
    if funding_df is None or funding_df.empty:
        return {}

    left = pd.DataFrame({"timestamp": ohlcv_df.index}).sort_values("timestamp")
    right = funding_df.reset_index().rename(columns={"index": "timestamp"}).sort_values("timestamp")
    right["funding_zscore"] = (
        (right["funding_ann_pct"] - right["funding_ann_pct"].rolling(60, min_periods=10).mean())
        / right["funding_ann_pct"].rolling(60, min_periods=10).std().replace(0, np.nan)
    ).fillna(0.0).clip(-4.0, 4.0)

    merged = pd.merge_asof(
        left,
        right[["timestamp", "funding_ann_pct", "funding_zscore", "perp_premium_bps"]],
        on="timestamp",
        direction="backward",
    ).fillna(0.0)

    lookup: Dict[int, Tuple[float, float, float]] = {}
    for ts, f_ann, f_z, prem in zip(
        merged["timestamp"],
        merged["funding_ann_pct"],
        merged["funding_zscore"],
        merged["perp_premium_bps"],
    ):
        lookup[int(ts.value)] = (float(f_ann), float(f_z), float(prem))
    return lookup
