"""
ML-Driven Event-Driven Alpha Strategy for NautilusTrader.

Loads a PurgedAlphaEnsemble (LightGBM + XGBoost trained with triple-barrier
labels & purged CV on StreamingFeatureEngine outputs) and runs real-time bar
inference inside NautilusTrader with regime filtering and ATR risk management.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from nautilus_engine.features.streaming import FeatureSnapshot, MarketRegime
from nautilus_engine.ml.alpha_model import PurgedAlphaEnsemble
from nautilus_engine.strategies.base import (
    InstitutionalStrategyBase,
    InstitutionalStrategyConfig,
    SignalDecision,
    TelemetryEvent,
)


class MLAlphaStrategyConfig(InstitutionalStrategyConfig, frozen=True):
    """Configuration for the MLAlphaStrategy."""

    model_path: str = ""
    long_prob_threshold: float = 0.56   # Require meaningful probability edge above 0.50
    short_prob_threshold: float = 0.44
    stop_atr_mult: float = 1.5
    tp_atr_mult: float = 2.5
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
        if model is not None:
            self.model: Optional[PurgedAlphaEnsemble] = model
        elif config.model_path and Path(config.model_path).exists():
            self.model = PurgedAlphaEnsemble.load(config.model_path)
        else:
            self.model = None

    def evaluate_signal(self, snap: FeatureSnapshot) -> SignalDecision:
        if self.model is None or not self.model.is_fitted:
            return SignalDecision(direction=0, confidence=0.0, stop_atr_mult=1.5, tp_atr_mult=2.5)

        prob_up, edge = self.model.predict_snapshot(snap)
        size_scale = 0.55 if snap.regime == MarketRegime.HIGH_VOL else min(1.0, 0.50 + abs(edge) * 2.0)

        if prob_up >= self.cfg.long_prob_threshold:
            if self.cfg.require_trend_alignment and snap.ema_9 < snap.ema_50 and snap.regime == MarketRegime.TRENDING_DOWN:
                return SignalDecision(direction=0, confidence=prob_up, stop_atr_mult=self.cfg.stop_atr_mult, tp_atr_mult=self.cfg.tp_atr_mult)
            return SignalDecision(
                direction=1,
                confidence=prob_up,
                stop_atr_mult=self.cfg.stop_atr_mult,
                tp_atr_mult=self.cfg.tp_atr_mult,
                reason=f"ML_ALPHA_LONG (p={prob_up:.3f}, regime={snap.regime.value})",
                size_scale=size_scale,
            )

        if prob_up <= self.cfg.short_prob_threshold:
            if self.cfg.require_trend_alignment and snap.ema_9 > snap.ema_50 and snap.regime == MarketRegime.TRENDING_UP:
                return SignalDecision(direction=0, confidence=1.0 - prob_up, stop_atr_mult=self.cfg.stop_atr_mult, tp_atr_mult=self.cfg.tp_atr_mult)
            return SignalDecision(
                direction=-1,
                confidence=1.0 - prob_up,
                stop_atr_mult=self.cfg.stop_atr_mult,
                tp_atr_mult=self.cfg.tp_atr_mult,
                reason=f"ML_ALPHA_SHORT (p={prob_up:.3f}, regime={snap.regime.value})",
                size_scale=size_scale,
            )

        return SignalDecision(direction=0, confidence=abs(edge), stop_atr_mult=self.cfg.stop_atr_mult, tp_atr_mult=self.cfg.tp_atr_mult)
