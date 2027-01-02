"""
Save and load trained models together with the feature schema they expect.

Files are joblib pickles, which can run code when loaded. Only load models you
trained yourself.
"""

from __future__ import annotations

from pathlib import Path
from typing import Type, TypeVar

import joblib

from nautilus_engine.features.streaming import FEATURE_SCHEMA_VERSION

ModelT = TypeVar("ModelT")

_SAVED_FIELDS = ("config", "feature_names", "lgb_model", "xgb_model", "metrics", "is_fitted")


def save_model(model: object, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {name: getattr(model, name) for name in _SAVED_FIELDS}
    payload["feature_schema"] = FEATURE_SCHEMA_VERSION
    joblib.dump(payload, target)
    return target


def load_model(model_type: Type[ModelT], path: str | Path) -> ModelT:
    payload = joblib.load(Path(path))
    schema = payload.get("feature_schema", 1)
    if schema != FEATURE_SCHEMA_VERSION:
        raise ValueError(
            f"{path} was trained on feature schema {schema}, but this build computes "
            f"schema {FEATURE_SCHEMA_VERSION}. Retrain the model."
        )
    model = model_type(config=payload["config"])
    for name in _SAVED_FIELDS:
        setattr(model, name, payload[name])
    return model
