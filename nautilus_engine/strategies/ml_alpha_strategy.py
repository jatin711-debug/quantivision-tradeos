"""
ML-Driven Event-Driven Alpha Strategy for NautilusTrader.

Loads a PurgedAlphaEnsemble (LightGBM + XGBoost trained with triple-barrier
labels & purged CV on StreamingFeatureEngine outputs) and runs real-time bar
inference inside NautilusTrader.

Trades mirror what the model was trained to predict: the same ATR barriers, the
same maximum holding period and no trailing stop. A short swaps the barriers,
because the event that loses for a long is the one that wins for a short.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from nautilus_engine.features.streaming import FeatureSnapshot, MarketRegime
from nautilus_engine.ml.alpha_model import PurgedAlphaEnsemble
from nautilus_engine.strategies.base import (
    NO_SIGNAL,
    InstitutionalStrategyBase,
    InstitutionalStrategyConfig,
    SignalDecision,
    TelemetryEvent,
)
from nautilus_engine.trading.costs import BPS
from nautilus_engine.trading.exits import ExitPolicy
from nautilus_engine.trading.sizing import effective_atr


class MLAlphaStrategyConfig(InstitutionalStrategyConfig, frozen=True):
    """Configuration for the MLAlphaStrategy."""

    model_path: str = ""
    min_edge_to_cost: float = 2.0       # Expected move must be this many times the round-trip cost
    min_edge_atr: float = 0.05          # ... plus this margin, in ATR
    require_trend_alignment: bool = True


class MLAlphaStrategy(InstitutionalStrategyBase):
    """Event-driven ML alpha NautilusTrader strategy."""

    def __init__(
        self,
        config: MLAlphaStrategyConfig,
        model: Optional[PurgedAlphaEnsemble] = None,
        telemetry_callback: Optional[Callable[[TelemetryEvent], None]] = None,
    ):
        super().__init__(config=config, telemetry_callback=telemetry_callback)
        self.cfg = config
        if model is None and config.model_path:
            model = PurgedAlphaEnsemble.load(Path(config.model_path))
        if model is None or not model.is_fitted:
            raise ValueError("MLAlphaStrategy needs a fitted model or a model_path")
        self.model = model
        self._exit_policy = ExitPolicy(
            max_holding_bars=model.config.horizon_bars, trailing_enabled=False,
        )

    def evaluate_signal(self, snap: FeatureSnapshot) -> SignalDecision:
        prob_up, move = self.model.predict_snapshot(snap)
        cost = self.cfg.estimated_round_trip_cost_bps / BPS * snap.close / effective_atr(snap.atr_14, snap.close)
        if abs(move) < cost * self.cfg.min_edge_to_cost + self.cfg.min_edge_atr:
            return NO_SIGNAL

        direction = 1 if move > 0 else -1
        if self.cfg.require_trend_alignment and self._fights_trend(direction, snap):
            return NO_SIGNAL

        barriers = self.model.config
        if direction == 1:
            stop, target, name = barriers.sl_atr_mult, barriers.tp_atr_mult, "LONG"
        else:
            stop, target, name = barriers.tp_atr_mult, barriers.sl_atr_mult, "SHORT"
        return SignalDecision(
            direction=direction,
            confidence=prob_up if direction == 1 else 1.0 - prob_up,
            stop_atr_mult=stop,
            tp_atr_mult=target,
            reason=f"ML_ALPHA_{name} (p={prob_up:.3f}, edge={move:+.2f} ATR, regime={snap.regime.value})",
            size_scale=0.55 if snap.regime == MarketRegime.HIGH_VOL else min(1.0, 0.50 + abs(move)),
        )

    @staticmethod
    def _fights_trend(direction: int, snap: FeatureSnapshot) -> bool:
        against = MarketRegime.TRENDING_DOWN if direction == 1 else MarketRegime.TRENDING_UP
        return snap.regime == against and (snap.ema_9 - snap.ema_50) * direction < 0
