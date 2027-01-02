"""
Live target weights for a universe of symbols.

Loads closed candles, runs them through the same feature engine, optional
ranker and `trading.allocation.allocate` call as the portfolio backtest, and
reports every symbol it could not use.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd

from nautilus_engine.config import AssetClassType
from nautilus_engine.data.catalog import MarketDataCatalog, is_synthetic
from nautilus_engine.data.crypto_derivatives import align_derivatives_to_ohlcv
from nautilus_engine.data.universe import Universe, load_universe
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.ml.cross_sectional_ranker import (
    CrossSectionalMLConfig,
    PurgedCrossSectionalRanker,
)
from nautilus_engine.timeframes import is_stale
from nautilus_engine.trading.allocation import (
    CLOSE_WINDOW,
    Allocation,
    AllocationConfig,
    FoundationScore,
    allocate,
)

logger = logging.getLogger(__name__)

MIN_BARS = 75
HISTORY_BARS = 500
HISTORY_DAYS = 450
FORECAST_HORIZON = 10


def load_live_universe(
    catalog: MarketDataCatalog,
    symbols: Sequence[str],
    asset_class: AssetClassType,
    timeframe: str,
    *,
    refresh: bool = True,
    allow_synthetic: bool = False,
) -> Universe:
    """Load a basket and drop every symbol whose candles are too few, too old or out of step."""
    universe = load_universe(
        catalog,
        symbols,
        asset_class,
        timeframe,
        bars=HISTORY_BARS,
        days=HISTORY_DAYS,
        refresh=refresh,
        allow_synthetic=allow_synthetic,
    )
    for symbol, df in list(universe.frames.items()):
        if len(df) < MIN_BARS:
            universe.skip(symbol, f"only {len(df)} bars, need {MIN_BARS}")
        elif not is_synthetic(df) and is_stale(df, asset_class, timeframe):
            universe.skip(symbol, f"stale, last closed bar {df.index[-1]}")
    _skip_lagging(universe)
    return universe


def compute_live_target_weights(
    universe: Universe,
    asset_class: AssetClassType,
    timeframe: str,
    config: AllocationConfig,
    *,
    use_ml: bool = True,
    drawdown: float = 0.0,
    foundation_model: Optional[str] = None,
    context_note: str = "",
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """Target weight per usable symbol, with the diagnostics behind it."""
    snapshots, closes = _latest_features(universe.frames)
    funding = {
        symbol: align_derivatives_to_ohlcv(universe.frames[symbol], history)[snapshots[symbol].ts_ns]
        for symbol, history in universe.funding.items()
        if symbol in snapshots
    }
    ml_scores, ml_metrics = _ml_scores(universe.frames, snapshots, closes) if use_ml else ({}, None)
    foundation = _foundation_scores(universe.frames, timeframe, foundation_model, context_note)

    allocation = allocate(
        snapshots,
        closes,
        config,
        drawdown=drawdown,
        funding=funding,
        ml_scores=ml_scores,
        foundation_scores=foundation,
    )
    if allocation is None:
        raise RuntimeError(f"Need at least 2 symbols with usable data. Skipped: {universe.skipped}")

    weights = {symbol: round(weight, 4) for symbol, weight in allocation.weights.items()}
    return weights, {
        "asset_class": asset_class.value,
        "timeframe": timeframe,
        "synthetic_symbols": universe.synthetic_symbols,
        "missing_symbols": universe.skipped,
        "latest_prices": {symbol: snap.close for symbol, snap in snapshots.items()},
        "ml_metrics": ml_metrics,
        **_allocation_diagnostics(allocation, weights, ml_scores, foundation),
    }


def _skip_lagging(universe: Universe) -> None:
    """Ranking needs one cross-section: every symbol must end on the same bar."""
    if not universe.frames:
        return
    newest = max(df.index[-1] for df in universe.frames.values())
    for symbol, df in list(universe.frames.items()):
        if df.index[-1] < newest:
            universe.skip(symbol, f"behind the other symbols, last closed bar {df.index[-1]}")


def _latest_features(
    frames: Dict[str, pd.DataFrame],
) -> Tuple[Dict[str, FeatureSnapshot], Dict[str, List[float]]]:
    snapshots, closes = {}, {}
    for symbol, df in frames.items():
        engine = StreamingFeatureEngine(warmup_bars=55)
        columns = df[["open", "high", "low", "close", "volume"]].astype(float)
        for ts, *ohlcv in columns.itertuples():
            snapshots[symbol] = engine.update_ohlcv(*ohlcv, int(ts.value))
        closes[symbol] = columns["close"].iloc[-CLOSE_WINDOW:].tolist()
    return snapshots, closes


def _ml_scores(
    frames: Dict[str, pd.DataFrame],
    snapshots: Dict[str, FeatureSnapshot],
    closes: Dict[str, List[float]],
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    try:
        ranker = PurgedCrossSectionalRanker(
            config=CrossSectionalMLConfig(
                forward_horizon_bars=FORECAST_HORIZON, embargo_bars=12, min_train_timestamps=60,
            )
        )
        metrics = ranker.fit(frames, warmup_bars=65)
        return ranker.predict_universe(snapshots, closes), metrics.to_dict()
    except Exception as exc:
        logger.warning("ML ranker unavailable, using factor scores only: %s", exc)
        return {}, {"error": str(exc)}


def _foundation_scores(
    frames: Dict[str, pd.DataFrame],
    timeframe: str,
    model: Optional[str],
    context_note: str,
) -> Dict[str, FoundationScore]:
    if model is None:
        return {}
    from nautilus_engine.ml.foundation_models import get_foundation_manager

    scores = get_foundation_manager().score_basket_alpha(
        data_by_symbol=frames,
        timeframe=timeframe,
        horizon=FORECAST_HORIZON,
        model=model,
        context_note=context_note,
    )
    if not all(row["commercial_use"] for row in scores.values()):
        logger.warning(
            "These target weights use TimesFM 3.0, which is licensed for non-commercial use only. "
            "Choose chronos3 for commercial trading."
        )
    return {
        symbol: FoundationScore(row["risk_adjusted_score"], row["suggested_position_scale"])
        for symbol, row in scores.items()
    }


def _allocation_diagnostics(
    allocation: Allocation,
    weights: Dict[str, float],
    ml_scores: Dict[str, float],
    foundation: Dict[str, FoundationScore],
) -> Dict[str, Any]:
    return {
        "breadth": round(allocation.breadth, 3),
        "est_ann_vol_pct": round(allocation.est_annual_vol * 100.0, 2),
        "vol_scale": round(allocation.vol_scale, 3),
        "dd_scale": round(allocation.dd_scale, 3),
        "effective_gross_exposure": round(allocation.gross_exposure, 3),
        "rankings": [
            {
                "symbol": c.symbol,
                "score": round(c.score, 3),
                "ml_score": round(ml_scores[c.symbol], 3) if c.symbol in ml_scores else None,
                "fm_score": (
                    round(foundation[c.symbol].risk_adjusted_score, 3) if c.symbol in foundation else None
                ),
                "price": c.snapshot.close,
                "regime": c.snapshot.regime.value,
                "target_weight": weights[c.symbol],
            }
            for c in allocation.ranking
        ],
    }
