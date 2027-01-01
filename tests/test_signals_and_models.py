"""Signals and models: no inverted inputs, no train/serve skew, no built-in direction."""

from __future__ import annotations

from types import SimpleNamespace

import joblib
import numpy as np
import pandas as pd
import pytest

from nautilus_engine.data.catalog import generate_synthetic_ohlcv
from nautilus_engine.features.streaming import HIGH_VOL_RATIO, MarketRegime, StreamingFeatureEngine
from nautilus_engine.ml.alpha_model import (
    AlphaModelConfig,
    AlphaModelMetrics,
    PurgedAlphaEnsemble,
    create_triple_barrier_labels,
    triple_barrier_outcomes,
)
from nautilus_engine.ml.cross_sectional_ranker import (
    PurgedCrossSectionalRanker,
    compute_symbol_panel_features,
)
from nautilus_engine.strategies.ml_alpha_strategy import MLAlphaStrategy, MLAlphaStrategyConfig
from nautilus_engine.trading.allocation import CLOSE_WINDOW


def feed(ranges):
    """Flat bars at 100 with the given high-low ranges. Returns the last snapshot."""
    engine = StreamingFeatureEngine()
    for i, width in enumerate(ranges):
        snapshot = engine.update_ohlcv(100.0, 100 + width / 2, 100 - width / 2, 100.0, 10.0, i)
    return snapshot


def test_high_volatility_means_expanding_ranges():
    calm = [1.0] * 100
    expanding, shrinking = feed(calm + [4.0] * 12), feed([4.0] * 100 + [1.0] * 12)

    assert expanding.vol_ratio > HIGH_VOL_RATIO and expanding.regime == MarketRegime.HIGH_VOL
    assert shrinking.vol_ratio < 1.0 and shrinking.regime != MarketRegime.HIGH_VOL
    assert feed(calm).vol_ratio == pytest.approx(1.0)


def test_ranker_sees_the_same_features_in_training_and_live():
    frames = {s: generate_synthetic_ohlcv(260, 100.0, "1d", seed=i) for i, s in enumerate(("AAA", "BBB", "CCC"))}
    seen = []

    ranker = PurgedCrossSectionalRanker()
    ranker.is_fitted = True
    ranker._predict_df = lambda X: seen.append(X) or np.arange(len(X), dtype=float)

    snapshots, closes = {}, {}
    for symbol, df in frames.items():
        engine = StreamingFeatureEngine(warmup_bars=55)
        for ts, row in df.iterrows():
            snapshots[symbol] = engine.update_ohlcv(*row[["open", "high", "low", "close", "volume"]], ts.value)
        closes[symbol] = list(df["close"].iloc[-CLOSE_WINDOW:])
    ranker.predict_universe(snapshots, closes)

    live = seen[0]
    for i, (symbol, df) in enumerate(frames.items()):
        trained_on = compute_symbol_panel_features(symbol, df).iloc[-1]
        shared = [c for c in live.columns if not c.startswith("cs_rank_")]
        np.testing.assert_allclose(live.iloc[i][shared].astype(float), trained_on[shared].astype(float))


def bars(*rows):
    index = pd.date_range("2026-01-01", periods=len(rows), freq="1h", tz="UTC")
    return pd.DataFrame(rows, columns=["high", "low", "close"], index=index)


@pytest.mark.parametrize(
    "path, outcome, label",
    [
        ([(102.5, 99.9, 102), (103, 101, 102)], 2.0, 1),      # target first
        ([(100.5, 98.5, 99), (103, 99, 102)], -1.2, 0),       # stop first
        ([(102.5, 98.5, 100), (100, 100, 100)], -1.2, 0),     # one bar spans both: assume the stop
        ([(100.5, 99.5, 100), (100.9, 99.9, 100.7)], 0.7, 1),  # neither: the move at the horizon
    ],
)
def test_triple_barrier_outcome_is_what_the_trade_would_have_made(path, outcome, label):
    df = bars((100, 100, 100), *path)
    atr = pd.Series(1.0, index=df.index)

    assert triple_barrier_outcomes(df, atr, horizon_bars=2).iloc[0] == pytest.approx(outcome)
    labels = create_triple_barrier_labels(df, atr, horizon_bars=2)
    assert labels.iloc[0] == label
    assert labels.iloc[1:].isna().all()     # their future is not known yet


def test_expected_move_is_neutral_at_the_base_rate_and_two_sided():
    model = PurgedAlphaEnsemble()
    model.metrics = AlphaModelMetrics(avg_win_atr=2.0, avg_loss_atr=1.2, base_rate=0.375)

    assert model.expected_move_atr(0.375) == pytest.approx(0.0, abs=1e-9)
    assert model.expected_move_atr(0.50) > 0.15     # 50% is a clear long with these barriers
    assert model.expected_move_atr(0.25) < -0.15


def test_drift_in_the_training_data_is_not_skill():
    model = PurgedAlphaEnsemble()
    model.metrics = AlphaModelMetrics(avg_win_atr=2.0, avg_loss_atr=1.2, base_rate=0.60)

    assert model.expected_move_atr(0.60) == 0.0     # profitable on average, but the model adds nothing
    assert model.expected_move_atr(0.50) == 0.0     # worse than average, yet still not a short
    assert 0 < model.expected_move_atr(0.70) < 0.5


def test_driftless_prices_do_not_produce_one_sided_signals():
    longs = shorts = 0
    for seed in range(4):
        df = generate_synthetic_ohlcv(1200, 300.0, "15m", seed=seed, drift_regimes=False)
        model = PurgedAlphaEnsemble()
        model.fit(df.iloc[:800])
        X, _ = model.build_dataset(df.iloc[740:])
        moves = np.array([model.expected_move_atr(p) for p in model.predict_proba_matrix(X.to_numpy())])
        longs += int((moves > 0.15).sum())
        shorts += int((moves < -0.15).sum())

    assert min(longs, shorts) > 0.25 * (longs + shorts)


def test_models_from_another_feature_schema_are_refused(tmp_path):
    path = PurgedAlphaEnsemble().save(tmp_path / "model.joblib")
    assert isinstance(PurgedAlphaEnsemble.load(path), PurgedAlphaEnsemble)

    payload = joblib.load(path)
    del payload["feature_schema"]       # files saved before the schema was recorded
    joblib.dump(payload, path)
    with pytest.raises(ValueError, match="Retrain the model"):
        PurgedAlphaEnsemble.load(path)


@pytest.mark.parametrize("move, trades", [(0.25, False), (0.35, True), (-0.35, True)])
def test_model_trades_only_when_the_forecast_is_worth_twice_the_cost(move, trades):
    """Round trip of 12 bps on a 1% ATR costs 0.12 ATR. The bar is 2 x 0.12 + 0.05 = 0.29 ATR."""
    model = SimpleNamespace(
        is_fitted=True, config=AlphaModelConfig(), predict_snapshot=lambda snap: (0.5 + move / 2, move),
    )
    strategy = MLAlphaStrategy(
        MLAlphaStrategyConfig(
            instrument_id="BTCUSDT.BINANCE", bar_type="BTCUSDT.BINANCE-1-DAY-LAST-EXTERNAL",
            estimated_round_trip_cost_bps=12.0,
        ),
        model=model,
    )
    snap = SimpleNamespace(close=100.0, atr_14=1.0, regime=MarketRegime.RANGING, ema_9=1.0, ema_50=1.0)
    assert (strategy.evaluate_signal(snap).direction != 0) == trades
