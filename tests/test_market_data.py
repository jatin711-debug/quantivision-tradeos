"""Market data: complete downloads, closed bars and labels that survive the cache."""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from nautilus_engine.config import AssetClassType
from nautilus_engine.data import catalog as catalog_module
from nautilus_engine.data.catalog import (
    MarketDataCatalog,
    data_source,
    fetch_equity_bars,
    generate_synthetic_ohlcv,
    is_synthetic,
)
from nautilus_engine.data.universe import load_universe
from nautilus_engine.timeframes import bar_close_time, bars_per_year, drop_forming_bar, is_stale

CRYPTO, EQUITIES = AssetClassType.CRYPTO, AssetClassType.EQUITIES


@pytest.fixture
def catalog(tmp_path):
    return MarketDataCatalog(tmp_path)


def alpaca_page(start, count, token=None):
    stamps = pd.date_range(start, periods=count, freq="1h", tz="UTC")
    bars = [dict(t=t.isoformat(), o=10, h=11, l=9, c=10 + i / count, v=5) for i, t in enumerate(stamps)]
    return dict(bars=bars, next_page_token=token)


def test_every_page_of_alpaca_bars_is_downloaded(monkeypatch):
    pages = {None: alpaca_page("2026-01-01", 30, "p2"), "p2": alpaca_page("2026-02-01", 30, "p3"),
             "p3": alpaca_page("2026-03-01", 30)}
    tokens = []

    def get(url, headers, params, timeout):
        tokens.append(params.get("page_token"))
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: pages[params.get("page_token")])

    monkeypatch.setattr(catalog_module.requests, "get", get)
    monkeypatch.setattr(
        catalog_module, "get_settings",
        lambda: SimpleNamespace(alpaca_api_key="k", alpaca_api_secret="s", alpaca_data_feed="iex"),
    )
    df = fetch_equity_bars("AAPL", timeframe="1h", days=120)

    assert tokens == [None, "p2", "p3"]
    assert len(df) == 90 and df.index[-1] >= pd.Timestamp("2026-03-01", tz="UTC")
    assert data_source(df) == "alpaca"


def test_the_source_label_survives_the_parquet_cache(catalog, monkeypatch):
    real = generate_synthetic_ohlcv(120, 100.0, "1h", seed=1)
    real.attrs["data_source"] = "binance"
    monkeypatch.setattr(catalog_module, "fetch_binance_klines", lambda **_: real)

    downloaded = catalog.load_ohlcv(CRYPTO, "BTCUSDT", "1h", limit=120)
    monkeypatch.setattr(catalog_module, "fetch_binance_klines", lambda **_: pytest.fail("cache was not used"))
    cached = catalog.load_ohlcv(CRYPTO, "BTCUSDT", "1h", limit=120)

    assert data_source(downloaded) == data_source(cached) == "binance"
    assert not is_synthetic(cached)


def test_simulated_data_is_opt_in_labelled_and_never_cached(catalog):
    with pytest.raises(Exception):
        catalog.load_ohlcv(CRYPTO, "BTCUSDT", "1h", limit=120)

    for _ in range(2):      # a second call must not find simulated bars in the cache
        df = catalog.load_ohlcv(CRYPTO, "BTCUSDT", "1h", limit=120, allow_synthetic_fallback=True)
        assert is_synthetic(df)
    with pytest.raises(Exception):
        catalog.load_ohlcv(CRYPTO, "BTCUSDT", "1h", limit=120)


def test_a_universe_reports_what_is_missing_or_simulated(catalog, monkeypatch):
    def download(symbol, **_):
        if symbol == "BADUSDT":
            raise RuntimeError("provider down")
        df = generate_synthetic_ohlcv(120, 100.0, "1h", seed=1)
        df.attrs["data_source"] = "binance"
        return df

    monkeypatch.setattr(catalog_module, "fetch_binance_klines", download)
    options = dict(bars=120, days=5, with_funding=False)
    strict = load_universe(catalog, ["BTCUSDT", "BADUSDT"], CRYPTO, "1h", **options)
    assert list(strict.frames) == ["BTCUSDT"] and "provider down" in strict.skipped["BADUSDT"]
    assert strict.synthetic_symbols == []

    relaxed = load_universe(catalog, ["BTCUSDT", "BADUSDT"], CRYPTO, "1h", allow_synthetic=True, **options)
    assert relaxed.synthetic_symbols == ["BADUSDT"] and not relaxed.skipped


def frame(*stamps):
    return pd.DataFrame({"close": 1.0}, index=pd.DatetimeIndex(stamps, tz="UTC"))


def test_the_forming_bar_is_dropped():
    df = frame("2026-03-02 10:00", "2026-03-02 11:00", "2026-03-02 12:00")
    at = pd.Timestamp("2026-03-02 12:30", tz="UTC")
    assert len(drop_forming_bar(df, CRYPTO, "1h", now=at)) == 2
    assert len(drop_forming_bar(df, CRYPTO, "1h", now=at + pd.Timedelta("30min"))) == 3


@pytest.mark.parametrize("day, close_utc", [("2026-01-15", "21:00"), ("2026-07-15", "20:00")])
def test_daily_equity_bars_close_with_the_new_york_session(day, close_utc):
    opened = pd.Timestamp(day, tz="America/New_York").tz_convert("UTC")
    assert bar_close_time(opened, EQUITIES, "1d") == pd.Timestamp(f"{day} {close_utc}", tz="UTC")


def test_staleness_allows_for_weekends_in_equities_only():
    friday = pd.Timestamp("2026-03-06", tz="America/New_York").tz_convert("UTC")
    df, monday_noon = frame(friday.tz_localize(None)), pd.Timestamp("2026-03-09 16:00", tz="UTC")
    assert not is_stale(df, EQUITIES, "1d", now=monday_noon)
    assert is_stale(df, EQUITIES, "1d", now=monday_noon + pd.Timedelta("7D"))
    assert is_stale(df, CRYPTO, "1h", now=monday_noon)
    assert is_stale(df.iloc[:0], CRYPTO, "1h")


@pytest.mark.parametrize(
    "asset_class, timeframe, expected",
    [(CRYPTO, "1d", 365), (CRYPTO, "4h", 2190), (EQUITIES, "1d", 252), (EQUITIES, "1h", 252 * 7), (EQUITIES, "15m", 252 * 26)],
)
def test_bars_per_year(asset_class, timeframe, expected):
    assert bars_per_year(asset_class, timeframe) == expected
