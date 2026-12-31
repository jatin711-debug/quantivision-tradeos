"""
Unified Market Data Catalog & Free Multi-Asset Ingestion (Crypto + US Equities).

Supports:
- Free public Binance REST klines (no API key required, paginated)
- Free US Equities via Alpaca Market Data REST (IEX / delayed SIP) or Yahoo Finance fallback
- Local Parquet persistence + DuckDB querying + Nautilus ParquetDataCatalog integration
- Deterministic Bar & realistic QuoteTick synthesis (enforcing bid-ask spread in backtests)
- Regime-switching synthetic OHLCV generator for offline CI & stress tests
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd
import requests

from nautilus_trader.model.data import Bar, BarType, QuoteTick
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.persistence.catalog import ParquetDataCatalog
from nautilus_trader.persistence.wranglers import BarDataWrangler, QuoteTickDataWrangler

from nautilus_engine.config import AssetClassType, get_settings
from nautilus_engine.instruments import make_bar_type, make_instrument

logger = logging.getLogger(__name__)

# Binance public market data endpoints (data-api.binance.vision works globally without geo-blocks)
BINANCE_KLINES_URLS = [
    "https://data-api.binance.vision/api/v3/klines",
    "https://api.binance.com/api/v3/klines",
]

BINANCE_INTERVAL_MAP = {
    "1s": "1s",
    "1m": "1m",
    "3m": "3m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "1h",
    "4h": "4h",
    "1d": "1d",
}

YFINANCE_INTERVAL_MAP = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "60m",
    "1d": "1d",
}

ALPACA_TIMEFRAME_MAP = {
    "1m": "1Min",
    "5m": "5Min",
    "15m": "15Min",
    "30m": "30Min",
    "1h": "1Hour",
    "1d": "1Day",
}


def _normalize_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize any OHLCV DataFrame to UTC DatetimeIndex with strict float columns."""
    out = df.copy()
    out.columns = [str(c).lower().strip() for c in out.columns]
    required = ["open", "high", "low", "close", "volume"]
    missing = [c for c in required if c not in out.columns]
    if missing:
        raise ValueError(f"OHLCV DataFrame missing columns: {missing}")

    out = out[required].astype(float)
    if not isinstance(out.index, pd.DatetimeIndex):
        out.index = pd.to_datetime(out.index, utc=True)
    elif out.index.tz is None:
        out.index = out.index.tz_localize("UTC")
    else:
        out.index = out.index.tz_convert("UTC")

    out = out[~out.index.duplicated(keep="last")].sort_index()
    # Enforce valid OHLC geometry
    out["high"] = out[["open", "high", "low", "close"]].max(axis=1)
    out["low"] = out[["open", "high", "low", "close"]].min(axis=1)
    out["volume"] = out["volume"].clip(lower=0.0)
    out = out.dropna()
    return out


def fetch_binance_klines(
    symbol: str = "BTCUSDT",
    timeframe: str = "15m",
    limit: int = 2000,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    timeout: float = 10.0,
) -> pd.DataFrame:
    """
    Fetch free historical klines directly from Binance public API (no key needed).
    Automatically paginates in chunks of 1000 bars.
    """
    interval = BINANCE_INTERVAL_MAP.get(timeframe.lower())
    if not interval:
        raise ValueError(f"Unsupported Binance timeframe '{timeframe}'")

    sym = symbol.upper().replace("-", "").replace("/", "")
    end_ms = int((end_time or datetime.now(timezone.utc)).timestamp() * 1000)
    start_ms = int(start_time.timestamp() * 1000) if start_time else None

    all_rows: List[list] = []
    remaining = limit
    cursor_end = end_ms

    for base_url in BINANCE_KLINES_URLS:
        try:
            all_rows.clear()
            remaining = limit
            cursor_end = end_ms

            while remaining > 0:
                batch = min(1000, remaining)
                params = {
                    "symbol": sym,
                    "interval": interval,
                    "limit": batch,
                    "endTime": cursor_end,
                }
                if start_ms is not None:
                    params["startTime"] = start_ms

                resp = requests.get(base_url, params=params, timeout=timeout)
                resp.raise_for_status()
                data = resp.json()
                if not data:
                    break

                all_rows.extend(data)
                earliest_open = int(data[0][0])
                cursor_end = earliest_open - 1
                remaining -= len(data)
                if len(data) < batch or (start_ms is not None and earliest_open <= start_ms):
                    break

            if all_rows:
                break
        except Exception as exc:
            logger.warning("Binance fetch failed on %s for %s: %s", base_url, sym, exc)

    if not all_rows:
        raise RuntimeError(f"Failed to fetch Binance klines for {sym} ({timeframe})")

    df = pd.DataFrame(
        [
            {
                "timestamp": pd.to_datetime(int(r[0]), unit="ms", utc=True),
                "open": float(r[1]),
                "high": float(r[2]),
                "low": float(r[3]),
                "close": float(r[4]),
                "volume": float(r[5]),
            }
            for r in all_rows
        ]
    ).set_index("timestamp")

    return _normalize_ohlcv_df(df).tail(limit)


def fetch_equity_bars(
    symbol: str = "AAPL",
    timeframe: str = "1d",
    days: int = 365,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
    timeout: float = 10.0,
) -> pd.DataFrame:
    """
    Fetch free US Equities historical bars.
    Tries Alpaca Market Data API first (if ALPACA_API_KEY is configured),
    then falls back cleanly to Yahoo Finance (yfinance).
    """
    settings = get_settings()
    sym = symbol.upper()
    end_dt = end_time or datetime.now(timezone.utc)
    start_dt = start_time or (end_dt - timedelta(days=days))

    # 1. Try Alpaca Data API (free IEX / delayed SIP) when keys exist
    if settings.alpaca_api_key and settings.alpaca_api_secret and timeframe.lower() in ALPACA_TIMEFRAME_MAP:
        try:
            url = f"https://data.alpaca.markets/v2/stocks/{sym}/bars"
            headers = {
                "APCA-API-KEY-ID": settings.alpaca_api_key,
                "APCA-API-SECRET-KEY": settings.alpaca_api_secret,
            }
            params = {
                "timeframe": ALPACA_TIMEFRAME_MAP[timeframe.lower()],
                "start": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "end": end_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "feed": settings.alpaca_data_feed,
                "adjustment": "split",
                "limit": 10000,
            }
            resp = requests.get(url, headers=headers, params=params, timeout=timeout)
            resp.raise_for_status()
            bars = resp.json().get("bars") or []
            if bars:
                df = pd.DataFrame(
                    [
                        {
                            "timestamp": pd.to_datetime(b["t"], utc=True),
                            "open": float(b["o"]),
                            "high": float(b["h"]),
                            "low": float(b["l"]),
                            "close": float(b["c"]),
                            "volume": float(b["v"]),
                        }
                        for b in bars
                    ]
                ).set_index("timestamp")
                return _normalize_ohlcv_df(df)
        except Exception as exc:
            logger.warning("Alpaca REST bars failed for %s (%s), falling back to yfinance", sym, exc)

    # 2. Free Yahoo Finance fallback
    import yfinance as yf

    tf_lower = timeframe.lower()
    needs_4h_resample = tf_lower == "4h"
    yf_interval = "60m" if needs_4h_resample else YFINANCE_INTERVAL_MAP.get(tf_lower, "1d")
    # Respect yfinance intraday lookback limits
    effective_days = days
    if yf_interval == "1m":
        effective_days = min(days, 7)
    elif yf_interval in ("5m", "15m", "30m"):
        effective_days = min(days, 59)
    elif yf_interval == "60m":
        effective_days = min(days, 720)

    effective_start = max(start_dt, end_dt - timedelta(days=effective_days))
    ticker = yf.Ticker(sym)
    hist = ticker.history(
        start=effective_start.strftime("%Y-%m-%d"),
        end=(end_dt + timedelta(days=1)).strftime("%Y-%m-%d"),
        interval=yf_interval,
        auto_adjust=True,
    )
    if hist is None or hist.empty:
        raise RuntimeError(f"No US equity data returned for {sym} ({timeframe})")

    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)

    norm = _normalize_ohlcv_df(hist)
    if needs_4h_resample:
        norm = (
            norm.resample("4h")
            .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
            .dropna()
        )
    return norm


def generate_synthetic_ohlcv(
    n_bars: int = 1200,
    start_price: float = 50_000.0,
    timeframe: str = "15m",
    seed: int = 42,
    drift_regimes: bool = True,
) -> pd.DataFrame:
    """
    Generate realistic regime-switching OHLCV data (trends + mean-reverting chop +
    volatility clusters) for deterministic offline testing and benchmarking.
    """
    rng = np.random.default_rng(seed)

    freq_map = {
        "1s": "1s",
        "5s": "5s",
        "1m": "1min",
        "5m": "5min",
        "15m": "15min",
        "30m": "30min",
        "1h": "1h",
        "4h": "4h",
        "1d": "1D",
    }
    pd_freq = freq_map.get(timeframe.lower(), "15min")
    start_dt = datetime(2025, 1, 1, tzinfo=timezone.utc)
    index = pd.date_range(start=start_dt, periods=n_bars, freq=pd_freq, tz="UTC")

    # Scale per-bar volatility realistically by timeframe
    vol_scale = {
        "1s": 0.00025,
        "5s": 0.0005,
        "1m": 0.0012,
        "5m": 0.0025,
        "15m": 0.0040,
        "30m": 0.0055,
        "1h": 0.0075,
        "4h": 0.014,
        "1d": 0.018,
    }.get(timeframe.lower(), 0.004)

    closes = np.empty(n_bars, dtype=float)
    opens = np.empty(n_bars, dtype=float)
    highs = np.empty(n_bars, dtype=float)
    lows = np.empty(n_bars, dtype=float)
    volumes = np.empty(n_bars, dtype=float)

    price = start_price
    regime_state = 0  # 0=range, 1=bull trend, -1=bear trend
    regime_len = 0
    sigma = vol_scale

    for i in range(n_bars):
        if drift_regimes:
            regime_len += 1
            if regime_len > rng.integers(60, 160):
                regime_state = int(rng.choice([-1, 0, 1], p=[0.30, 0.35, 0.35]))
                regime_len = 0
            drift = regime_state * vol_scale * 0.22
            # Mild GARCH-like volatility clustering
            sigma = 0.90 * sigma + 0.10 * vol_scale * float(rng.uniform(0.6, 1.6))
        else:
            drift = 0.0

        ret = drift + float(rng.normal(0.0, sigma))
        o = price
        c = max(price * np.exp(ret), 1e-4)
        wick_up = abs(float(rng.normal(0.0, sigma * 0.55)))
        wick_dn = abs(float(rng.normal(0.0, sigma * 0.55)))
        h = max(o, c) * (1.0 + wick_up)
        l = min(o, c) * max(1e-4, 1.0 - wick_dn)
        vol = float(rng.lognormal(mean=5.5, sigma=0.6)) * (1.0 + abs(ret) / (sigma + 1e-9))

        opens[i], highs[i], lows[i], closes[i], volumes[i] = o, h, l, c, vol
        price = c

    df = pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes},
        index=index,
    )
    return _normalize_ohlcv_df(df)


def ohlcv_to_nautilus_bars(
    df: pd.DataFrame,
    instrument: Instrument,
    timeframe: str = "15m",
) -> Tuple[BarType, List[Bar]]:
    """Convert a normalized OHLCV DataFrame into NautilusTrader Bar objects."""
    clean = _normalize_ohlcv_df(df)
    bar_type = make_bar_type(instrument.id, timeframe=timeframe)
    wrangler = BarDataWrangler(bar_type=bar_type, instrument=instrument)
    bars = wrangler.process(clean)
    return bar_type, bars


def ohlcv_to_quote_ticks(
    df: pd.DataFrame,
    instrument: Instrument,
    half_spread_bps: float = 1.5,
) -> List[QuoteTick]:
    """
    Synthesize realistic bid/ask QuoteTicks from OHLCV bars so simulated fills
    always pay realistic half-spread rather than free mid/close execution.
    """
    clean = _normalize_ohlcv_df(df)
    spread_mult = half_spread_bps / 10_000.0
    quotes_df = pd.DataFrame(
        {
            "bid_price": clean["close"] * (1.0 - spread_mult),
            "ask_price": clean["close"] * (1.0 + spread_mult),
            "bid_size": (clean["volume"] * 0.1).clip(lower=1.0),
            "ask_size": (clean["volume"] * 0.1).clip(lower=1.0),
        },
        index=clean.index,
    )
    wrangler = QuoteTickDataWrangler(instrument=instrument)
    return wrangler.process(quotes_df)


class MarketDataCatalog:
    """
    Unified Parquet + DuckDB market data store backed by Nautilus ParquetDataCatalog.
    Handles caching, live/historical downloads, and fast multi-symbol loading.
    """

    def __init__(self, root_path: Optional[Path] = None):
        settings = get_settings()
        self.root_path = Path(root_path or settings.catalog_path)
        self.ohlcv_dir = self.root_path / "ohlcv_parquet"
        self.nautilus_dir = self.root_path / "nautilus_catalog"
        self.ohlcv_dir.mkdir(parents=True, exist_ok=True)
        self.nautilus_dir.mkdir(parents=True, exist_ok=True)
        self.catalog = ParquetDataCatalog(str(self.nautilus_dir))

    def _parquet_path(self, asset_class: AssetClassType, symbol: str, timeframe: str) -> Path:
        return self.ohlcv_dir / f"{asset_class.value}_{symbol.upper()}_{timeframe.lower()}.parquet"

    def save_ohlcv(
        self,
        df: pd.DataFrame,
        asset_class: AssetClassType,
        symbol: str,
        timeframe: str,
    ) -> Path:
        clean = _normalize_ohlcv_df(df)
        path = self._parquet_path(asset_class, symbol, timeframe)
        clean.to_parquet(path, engine="pyarrow")
        return path

    def load_ohlcv(
        self,
        asset_class: AssetClassType,
        symbol: str,
        timeframe: str,
        limit: int = 2000,
        days: int = 365,
        refresh: bool = False,
        allow_synthetic_fallback: bool = False,
    ) -> pd.DataFrame:
        """
        Load OHLCV bars from local Parquet cache or download free real market data.
        Validates both cache freshness (TTL by timeframe) and date/bar coverage so
        changing timeframes or lookback days never serves stale or truncated dates.
        """
        tf_lower = timeframe.lower()
        ttl_by_tf = {
            "1m": 90,
            "5m": 300,
            "15m": 600,
            "30m": 900,
            "1h": 1800,
            "4h": 3600,
            "1d": 21600,
        }
        max_cache_age = ttl_by_tf.get(tf_lower, 1800)

        path = self._parquet_path(asset_class, symbol, timeframe)
        if path.exists() and not refresh:
            try:
                file_age_sec = time.time() - path.stat().st_mtime
                if file_age_sec <= max_cache_age:
                    df = _normalize_ohlcv_df(pd.read_parquet(path))
                    if len(df) >= 20:
                        span_days = (df.index[-1] - df.index[0]).total_seconds() / 86400.0
                        if asset_class == AssetClassType.CRYPTO:
                            # Crypto: cache must satisfy requested bar limit (or date span)
                            if len(df) >= int(limit * 0.92) or span_days >= max(days - 0.5, 0.5):
                                return df
                        else:
                            # Equities: respect yfinance intraday lookback caps when checking span
                            cap_days = 7 if tf_lower == "1m" else (55 if tf_lower in ("5m", "15m", "30m") else days)
                            target_span = max(0.5, min(days, cap_days) * 0.78)
                            if span_days >= target_span:
                                return df
            except Exception as exc:
                logger.debug("Parquet cache check skipped for %s (%s): %s", symbol, timeframe, exc)

        try:
            if asset_class == AssetClassType.CRYPTO:
                df = fetch_binance_klines(symbol=symbol, timeframe=timeframe, limit=limit)
            else:
                df = fetch_equity_bars(symbol=symbol, timeframe=timeframe, days=days)
            self.save_ohlcv(df, asset_class, symbol, timeframe)
            return df
        except Exception as exc:
            if path.exists():
                logger.warning("Refresh failed (%s), serving cached Parquet for %s", exc, symbol)
                return _normalize_ohlcv_df(pd.read_parquet(path))
            if allow_synthetic_fallback:
                logger.warning("Live download failed (%s); generating synthetic data for %s", exc, symbol)
                start_px = 50_000.0 if "BTC" in symbol.upper() else 200.0
                return generate_synthetic_ohlcv(n_bars=limit, start_price=start_px, timeframe=timeframe)
            raise

    def write_to_nautilus_catalog(
        self,
        df: pd.DataFrame,
        asset_class: AssetClassType,
        symbol: str,
        timeframe: str = "15m",
        venue_name: Optional[str] = None,
    ) -> Tuple[Instrument, BarType, List[Bar]]:
        """Persist instrument + Nautilus Bars into the ParquetDataCatalog."""
        instrument = make_instrument(symbol, asset_class, venue_name=venue_name)
        bar_type, bars = ohlcv_to_nautilus_bars(df, instrument, timeframe=timeframe)
        self.catalog.write_data([instrument])
        self.catalog.write_data(bars)
        return instrument, bar_type, bars
