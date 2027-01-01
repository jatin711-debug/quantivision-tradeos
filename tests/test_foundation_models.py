"""Forecasting layer: what it asks the pretrained models for and how it labels the answer."""

from __future__ import annotations

import contextlib
import sys
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from nautilus_engine.data.catalog import generate_synthetic_ohlcv
from nautilus_engine.ml.foundation_models import FoundationModelManager

HORIZON = 8


class FakeChronos:
    def __init__(self, level: float = 100.0):
        self.level = level
        self.contexts: list[pd.DataFrame] = []

    def predict_df(self, df, prediction_length, quantile_levels, aggregation=None):
        self.contexts.append(df)
        rows = 1 if aggregation else prediction_length
        return pd.DataFrame({str(q): np.full(rows, self.level * (0.9 + 0.2 * q)) for q in quantile_levels})


class FakeTimesFM:
    def __init__(self, level: float = 200.0, columns: int = 9):
        self.level, self.columns = level, columns

    def predict(self, context, horizon, **_):
        deciles = self.level * (0.9 + 0.2 * np.arange(1, self.columns + 1) / 10)
        return SimpleNamespace(quantiles=np.tile(deciles, (horizon, 1)))


@pytest.fixture
def frame() -> pd.DataFrame:
    return generate_synthetic_ohlcv(n_bars=120, seed=3, start_price=150.0, timeframe="1d")


@pytest.fixture
def manager(monkeypatch) -> FoundationModelManager:
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(inference_mode=contextlib.nullcontext))
    manager = FoundationModelManager()
    manager.hw = replace(manager.hw, torch_installed=True, chronos_installed=True, timesfm_installed=True)
    chronos, timesfm = FakeChronos(), FakeTimesFM()
    monkeypatch.setattr(manager, "load_chronos3", lambda size: chronos)
    monkeypatch.setattr(manager, "load_timesfm", lambda version: timesfm)
    manager.fake_chronos, manager.fake_timesfm = chronos, timesfm
    return manager


@pytest.mark.parametrize("timeframe, spacing", [("15m", "15min"), ("4h", "4h"), ("1d", "1D")])
def test_chronos_is_told_the_real_bar_spacing(manager, frame, timeframe, spacing):
    result = manager.forecast("BTCUSDT", frame, timeframe=timeframe, horizon=HORIZON)

    stamps = manager.fake_chronos.contexts[0]["timestamp"]
    assert set(stamps.diff().dropna()) == {pd.Timedelta(pd.tseries.frequencies.to_offset(spacing))}
    assert set(np.diff(result.timestamps)) == {int(pd.Timedelta(stamps.diff().iloc[-1]).total_seconds())}


@pytest.mark.parametrize(
    "model, licence, commercial_use, median",
    [
        ("chronos3", "Apache-2.0", True, 100.0),
        ("timesfm", "TimesFM Non-Commercial v1.0", False, 200.0),
        ("ensemble", "Apache-2.0 + TimesFM Non-Commercial v1.0", False, 150.0),
    ],
)
def test_result_names_every_licence_that_applies(manager, frame, model, licence, commercial_use, median):
    result = manager.forecast("BTCUSDT", frame, timeframe="1d", horizon=HORIZON, model=model)

    assert not result.is_fallback
    assert result.license == licence
    assert result.commercial_use is commercial_use
    assert result.q50 == pytest.approx([median] * HORIZON)
    assert result.q10[0] < result.q25[0] < result.q50[0] < result.q75[0] < result.q90[0]


def test_ensemble_keeps_going_with_the_model_that_works(manager, frame, monkeypatch):
    monkeypatch.setattr(manager, "load_timesfm", lambda version: FakeTimesFM(columns=3))

    result = manager.forecast("BTCUSDT", frame, timeframe="1d", horizon=HORIZON, model="ensemble")

    assert result.model_used.startswith("amazon/chronos-3") and "timesfm" not in result.model_used
    assert result.commercial_use and not result.is_fallback


def test_event_note_steers_the_whole_ensemble(manager, frame):
    plain = manager.forecast("BTCUSDT", frame, timeframe="1d", horizon=HORIZON, model="ensemble")
    bearish = manager.forecast(
        "BTCUSDT", frame, timeframe="1d", horizon=HORIZON, model="ensemble", context_note="Bearish outflow"
    )

    assert bearish.text_steering_applied and not plain.text_steering_applied
    assert bearish.q50[-1] < plain.q50[-1]
    assert bearish.uncertainty_pct > plain.uncertainty_pct


def test_failing_models_fall_back_and_say_why(manager, frame, monkeypatch):
    def broken(*_):
        raise RuntimeError("out of memory")

    monkeypatch.setattr(manager, "load_chronos3", broken)
    manager.hw = replace(manager.hw, timesfm_installed=False)

    result = manager.forecast("BTCUSDT", frame, timeframe="1d", horizon=HORIZON, model="ensemble")

    assert result.is_fallback and result.commercial_use
    assert "out of memory" in result.fallback_reason
    assert "TimesFM is not installed" in result.fallback_reason


def test_unknown_model_and_timeframe_are_refused(manager, frame):
    with pytest.raises(ValueError, match="Unknown forecast model"):
        manager.forecast("BTCUSDT", frame, model="gpt")
    with pytest.raises(ValueError, match="Unsupported timeframe"):
        manager.forecast("BTCUSDT", frame, timeframe="7m")
