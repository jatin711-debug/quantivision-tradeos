"""Funding data, funding payments in backtests, and the odds that a Sharpe ratio is luck."""
import io
import json
import zipfile

import numpy as np
import pandas as pd
import pytest
from nautilus_trader.model.currencies import USDT
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.trading.strategy import Strategy

from nautilus_engine.backtest.engine import build_backtest
from nautilus_engine.backtest.runner import NautilusBacktestRunner
from nautilus_engine.backtest.significance import best_sharpe_by_luck, sharpe_confidence
from nautilus_engine.config import AssetClassType, BacktestSettings
from nautilus_engine.data import crypto_derivatives as derivatives
from nautilus_engine.data.catalog import generate_synthetic_ohlcv
from nautilus_engine.data.universe import funding_for_bars

CRYPTO = AssetClassType.CRYPTO
HOUR = pd.Timedelta(hours=1)


class Reply:
    def __init__(self, status=200, payload=None, content=b""):
        self.status_code, self.ok, self.content, self._payload = status, status < 400, content, payload

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def archive_file(times, rate):
    rows = "calc_time,funding_interval_hours,last_funding_rate\n"
    # Binance stamps payments a few milliseconds late
    rows += "".join(f"{int(ts.timestamp() * 1000) + 3},8,{rate}\n" for ts in times)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("funding.csv", rows)
    return Reply(content=out.getvalue())


@pytest.fixture
def venues(monkeypatch):
    """Binance archive at 0.01% per 8 hours up to last month, Hyperliquid at 0.002% per hour."""
    now = pd.Timestamp.now(tz="UTC")
    calls = {"archive": True, "hyperliquid_pages": 0}

    def get(url, **_):
        if "data.binance.vision" not in url or not calls["archive"]:
            return Reply(status=404, payload={})
        month = pd.Timestamp(url[-11:-4], tz="UTC")
        return archive_file(pd.date_range(month, month + pd.offsets.MonthBegin(1), freq="8h", inclusive="left"), 0.0001)

    def post(url, json, **_):
        calls["hyperliquid_pages"] += 1
        first = pd.Timestamp(json["startTime"], unit="ms", tz="UTC").ceil("h")
        hours = pd.date_range(first, now, freq="h")[:500]
        return Reply(payload=[
            {"time": int(ts.timestamp() * 1000), "fundingRate": "0.00002", "premium": "0.0001"} for ts in hours
        ])

    monkeypatch.setattr(derivatives.requests, "get", get)
    monkeypatch.setattr(derivatives.requests, "post", post)
    return calls


@pytest.mark.parametrize("archive", [True, False])
def test_funding_covers_the_whole_period_up_to_now(venues, archive):
    venues["archive"] = archive
    history = derivatives.fetch_funding_history("BTCUSDT", days=730)
    now = pd.Timestamp.now(tz="UTC")
    assert history.index[-1] > now - 9 * HOUR
    assert derivatives.funding_coverage(history, now - pd.Timedelta(days=729), now) == 1.0
    assert set(history.index.to_series().diff().dropna()) == {8 * HOUR}
    # Hourly payments add up to the 8-hour rate
    assert history["funding_rate_8h"].iloc[-1] == pytest.approx(0.00016)
    assert history["funding_rate_8h"].iloc[5] == pytest.approx(0.0001 if archive else 0.00016)


def test_old_funding_is_not_carried_forward():
    settled = pd.date_range("2026-01-01", periods=30, freq="8h", tz="UTC")
    history = pd.DataFrame(
        {"funding_rate_8h": 1e-4, "funding_ann_pct": np.linspace(5, 15, 30), "perp_premium_bps": 1.0}, index=settled,
    )
    bars = pd.DataFrame({"close": 1.0}, index=pd.date_range("2026-01-01", periods=40, freq="D", tz="UTC"))
    lookup = derivatives.align_derivatives_to_ohlcv(bars, history)
    assert lookup[bars.index[5].value][0] == history["funding_ann_pct"].iloc[15]    # Settled at that very hour
    assert lookup[bars.index[-1].value] == (0.0, 0.0, 0.0)
    assert derivatives.align_derivatives_to_ohlcv(bars, history.iloc[:0]) == {}


def test_simulated_bars_get_no_real_funding():
    assert funding_for_bars("BTCUSDT", generate_synthetic_ohlcv(50, 100.0, "1d")).empty


class HoldOne(Strategy):
    def __init__(self, setup, symbol, side):
        super().__init__()
        self.instrument, self.bar_type, self.side = setup.instruments[symbol], setup.bar_types[symbol], side

    def on_start(self):
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar):
        if self.portfolio.is_flat(self.instrument.id):
            self.submit_order(self.order_factory.market(
                self.instrument.id, self.side, self.instrument.make_qty(1.0),
            ))


def flat_market(days=12, price=100.0):
    index = pd.date_range("2026-01-01", periods=days, freq="D", tz="UTC")
    return pd.DataFrame(dict(open=price, high=price, low=price, close=price, volume=1e6), index=index)


@pytest.mark.parametrize("side, sign", [(OrderSide.BUY, -1), (OrderSide.SELL, 1)])
def test_longs_pay_and_shorts_collect_positive_funding(side, sign):
    bars = flat_market()
    settled = pd.date_range("2026-01-01", "2026-01-13", freq="8h", tz="UTC")
    history = pd.DataFrame({"funding_rate_8h": 0.001}, index=settled)
    balances = {}
    for label, funding in (("without", None), ("with", {"BTCUSDT": history})):
        setup = build_backtest(BacktestSettings(asset_class=CRYPTO), {"BTCUSDT": bars}, CRYPTO, "1d", funding)
        setup.engine.add_strategy(HoldOne(setup, "BTCUSDT", side))
        setup.engine.run()
        account = setup.engine.cache.accounts()[0]
        balances[label] = account.balance_total(USDT).as_double()
        received = setup.funding_received("BTCUSDT")
        setup.engine.dispose()
    # In from 2 January's open: 33 settlements from 08:00 that day to midnight on the 13th
    assert received == pytest.approx(sign * 33 * 100.0 * 0.001)
    assert balances["with"] - balances["without"] == pytest.approx(received)


def test_reports_show_funding_and_how_much_of_it_is_known():
    bars = generate_synthetic_ohlcv(400, 50_000.0, "4h", seed=3)
    settled = pd.date_range(bars.index[0], bars.index[199], freq="8h")
    history = pd.DataFrame(
        {"funding_rate_8h": 0.0005, "funding_ann_pct": 54.75, "perp_premium_bps": 0.0}, index=settled,
    )
    perps = NautilusBacktestRunner(BacktestSettings(bar_timeframe="4h"))
    with_funding = perps.run_adaptive_regime("BTCUSDT", bars, funding=history)
    without = perps.run_adaptive_regime("BTCUSDT", bars)
    assert with_funding.funding_coverage_pct == pytest.approx(50.0, abs=1.0)
    assert with_funding.net_funding != 0.0 and without.net_funding == 0.0
    assert with_funding.final_equity != without.final_equity
    assert "rates for only" in with_funding.format_summary()

    spot = NautilusBacktestRunner(BacktestSettings(bar_timeframe="4h", use_futures_fees=False))
    report = spot.run_adaptive_regime("BTCUSDT", bars, funding=history)
    assert report.net_funding == 0.0 and report.funding_coverage_pct is None
    json.dumps(report.summary_dict())


def test_sharpe_confidence_falls_with_short_records_and_many_trials():
    rng = np.random.default_rng(5)
    noise = rng.normal(0.0, 0.01, 2500)
    skilled = noise - noise.mean() + 0.01 * 1.0 / np.sqrt(252)      # Sharpe ratio of exactly 1
    assert sharpe_confidence(skilled) > 0.99
    assert sharpe_confidence(skilled[:60] - skilled[:60].mean() + 0.01 / np.sqrt(252)) < 0.75
    by_trials = [sharpe_confidence(skilled, trials=n) for n in (1, 10, 100, 1000)]
    assert by_trials == sorted(by_trials, reverse=True) and by_trials[-1] < 0.60
    assert sharpe_confidence([0.0] * 100) == 0.5 and sharpe_confidence([0.01] * 5) == 0.5


def test_the_luck_hurdle_matches_simulation():
    rng = np.random.default_rng(6)
    best = rng.normal(0.0, 1.0, (4000, 45)).max(axis=1).mean()
    assert best_sharpe_by_luck(45, 1.0) == pytest.approx(best, abs=0.05)
    assert best_sharpe_by_luck(1, 1.0) == 0.0


def test_picking_the_best_of_many_random_strategies_rarely_passes():
    """Without the correction, the best of 50 coin-flip strategies looks skilled most of the time."""
    rng = np.random.default_rng(7)
    naive = corrected = 0
    for _ in range(200):
        returns = rng.normal(0.0, 0.01, (50, 500))
        best = returns[np.argmax(returns.mean(axis=1) / returns.std(axis=1))]
        naive += sharpe_confidence(best) > 0.95
        corrected += sharpe_confidence(best, trials=50) > 0.95
    assert naive > 150 and corrected < 12
