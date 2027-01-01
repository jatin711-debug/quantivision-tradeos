"""Backtest results must be achievable: honest fills, charged costs, consistent equity."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from nautilus_engine.backtest.metrics import MAX_SERIALIZED_POINTS, CompoundedCurve, thin_curve
from nautilus_engine.backtest.portfolio_runner import NautilusPortfolioRunner
from nautilus_engine.backtest.runner import NautilusBacktestRunner
from nautilus_engine.config import (
    CRYPTO_FUTURES_COSTS,
    US_EQUITIES_COSTS,
    AssetClassType,
    BacktestSettings,
)
from nautilus_engine.data.catalog import generate_synthetic_ohlcv
from nautilus_engine.instruments import make_instrument
from nautilus_engine.ml.alpha_model import PurgedAlphaEnsemble
from nautilus_engine.strategies.cross_sectional_portfolio import CrossSectionalAlphaStrategy

CRYPTO, EQUITIES = AssetClassType.CRYPTO, AssetClassType.EQUITIES
PORTFOLIO = ["AAPL", "MSFT", "NVDA", "AMZN", "META"]


def gapped_ohlcv(bars: int, price: float, timeframe: str, seed: int) -> pd.DataFrame:
    """Synthetic bars that open away from the prior close, so the two are distinguishable."""
    df = generate_synthetic_ohlcv(bars, price, timeframe, seed=seed)
    df["open"] *= 1 + np.random.default_rng(seed).normal(0, 0.002, len(df))
    df["high"] = df[["open", "high", "close"]].max(axis=1)
    df["low"] = df[["open", "low", "close"]].min(axis=1)
    return df


def run_adaptive(df, asset_class, symbol, timeframe, half_spread_bps):
    base = CRYPTO_FUTURES_COSTS if asset_class == CRYPTO else US_EQUITIES_COSTS
    settings = BacktestSettings(
        asset_class=asset_class,
        bar_timeframe=timeframe,
        cost_profile=dataclasses.replace(base, half_spread_bps=half_spread_bps),
    )
    return NautilusBacktestRunner(settings).run_adaptive_regime(
        symbol, df, asset_class, timeframe, include_telemetry=False
    )


@pytest.mark.parametrize(
    "asset_class, symbol, timeframe, price",
    [(CRYPTO, "BTCUSDT", "1h", 50_000.0), (EQUITIES, "AAPL", "1d", 180.0)],
)
@pytest.mark.parametrize("half_spread_bps", [0.0, 25.0])
def test_entries_fill_at_the_next_open_plus_half_the_spread(
    asset_class, symbol, timeframe, price, half_spread_bps
):
    df = gapped_ohlcv(1000, price, timeframe, seed=0)
    report = run_adaptive(df, asset_class, symbol, timeframe, half_spread_bps)

    tick = float(make_instrument(symbol, asset_class).price_increment)
    assert report.trades
    for trade in report.trades:
        bar = df.iloc[df.index.searchsorted(pd.Timestamp(trade["ts_opened"], tz="UTC"), side="right") - 1]
        side = 1 if trade["side"] == "LONG" else -1
        expected = bar.open * (1 + side * half_spread_bps / 1e4)
        # Up to a tick each for quote rounding, random slippage and orders larger than the quote.
        assert trade["entry_price"] == pytest.approx(expected, abs=3.001 * tick)


def test_a_wider_spread_costs_money_and_equity_matches_the_curve():
    df = gapped_ohlcv(1000, 50_000.0, "1h", seed=1)
    tight, wide = (run_adaptive(df, CRYPTO, "BTCUSDT", "1h", bps) for bps in (0.0, 5.0))

    assert wide.final_equity < tight.final_equity
    for report in (tight, wide):
        assert report.final_equity == report.equity_curve[-1]["equity"]


def test_walk_forward_measures_only_unseen_bars():
    df = gapped_ohlcv(1100, 50_000.0, "4h", seed=2)
    runner = NautilusBacktestRunner(BacktestSettings(asset_class=CRYPTO, bar_timeframe="4h"))
    model = PurgedAlphaEnsemble()
    model.fit(df.iloc[:600])

    start = df.index[816]
    report = runner.run_ml_strategy(
        "BTCUSDT", df.iloc[616:], model, CRYPTO, "4h",
        strategy_overrides={"warmup_bars": 200}, evaluation_start=start,
    )

    assert pd.Timestamp(report.equity_curve[0]["time"], unit="s", tz="UTC") >= start
    assert all(pd.Timestamp(t["ts_opened"], tz="UTC") >= start for t in report.trades)


def test_walk_forward_reports_the_auc_of_the_test_period(monkeypatch):
    scored = []
    monkeypatch.setattr(
        PurgedAlphaEnsemble, "score", lambda self, df, start: scored.append(start) or 0.1234
    )
    df = gapped_ohlcv(900, 50_000.0, "4h", seed=3)
    report = NautilusBacktestRunner(BacktestSettings(asset_class=CRYPTO, bar_timeframe="4h")).run_walk_forward_ml(
        "BTCUSDT", df, CRYPTO, "4h", n_folds=2
    )

    assert report.oos_avg_auc == 0.1234
    assert [str(start) for start in scored] == [fold["test_start"] for fold in report.folds]
    assert all(fold["oos_auc"] != fold["val_auc"] for fold in report.folds)


def test_portfolio_rebalances_on_one_timestamp_even_with_missing_bars(monkeypatch):
    frames = {s: generate_synthetic_ohlcv(300, 100.0 + 35 * i, "1d", seed=10 + i) for i, s in enumerate(PORTFOLIO)}
    frames["MSFT"] = frames["MSFT"].drop(frames["MSFT"].index[[100, 140, 200]])
    timestamps = []
    rebalance = CrossSectionalAlphaStrategy._rebalance_portfolio

    def spy(self):
        timestamps.append({self.latest_snapshots[i].ts_ns for i in self.instruments})
        return rebalance(self)

    monkeypatch.setattr(CrossSectionalAlphaStrategy, "_rebalance_portfolio", spy)
    report = NautilusPortfolioRunner(
        BacktestSettings(asset_class=EQUITIES, bar_timeframe="1d")
    ).run_cross_sectional(frames, EQUITIES, "1d", rebalance_every_bars=5)

    assert len(timestamps) > 20
    assert all(len(seen) == 1 for seen in timestamps)
    assert report.final_equity == report.equity_curve[-1]["equity"]


def test_portfolio_spread_is_charged():
    frames = {s: generate_synthetic_ohlcv(300, 100.0 + 35 * i, "1d", seed=10 + i) for i, s in enumerate(PORTFOLIO)}

    def final_equity(half_spread_bps):
        costs = dataclasses.replace(US_EQUITIES_COSTS, half_spread_bps=half_spread_bps)
        settings = BacktestSettings(asset_class=EQUITIES, bar_timeframe="1d", cost_profile=costs)
        return NautilusPortfolioRunner(settings).run_cross_sectional(
            frames, EQUITIES, "1d", rebalance_every_bars=5
        ).final_equity

    assert final_equity(50.0) < final_equity(0.0)


def test_folds_compound_and_their_gaps_add_no_drawdown():
    curve = CompoundedCurve(100.0)
    curve.append([{"time": 1, "equity": 100.0}, {"time": 2, "equity": 110.0}])
    curve.append([{"time": 3, "equity": 100.0}, {"time": 4, "equity": 90.0}])

    assert curve.total_return_pct == pytest.approx(-1.0)     # 1.10 x 0.90
    assert curve.max_drawdown_pct == pytest.approx(10.0)


def test_thinned_curves_keep_both_ends():
    points = [{"time": i, "equity": float(i)} for i in range(5_003)]
    thin = thin_curve(points)

    assert len(thin) <= MAX_SERIALIZED_POINTS
    assert (thin[0], thin[-1]) == (points[0], points[-1])
