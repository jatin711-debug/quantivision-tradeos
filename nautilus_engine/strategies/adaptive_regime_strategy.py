"""
Institutional Adaptive Regime Strategy (Crypto + US Equities).

Combines three orthogonal institutional edges conditioned on causal market regime:
1. TRENDING_UP / TRENDING_DOWN:
   Trend continuation & volatility squeeze breakout aligned with EMA ribbon
   (9/21/50), MACD histogram acceleration, and directional movement spread.
2. RANGING:
   Mean reversion at Bollinger / return z-score extremes confirmed by RSI and
   intrabar rejection/imbalance (avoids catching falling knives).
3. HIGH_VOL:
   Requires high conviction breakout + scales position size down by 50%.

Runs 100% identically in NautilusTrader BacktestEngine and Live TradingNode.
"""

from __future__ import annotations

from typing import Callable, Optional

from nautilus_engine.features.streaming import FeatureSnapshot, MarketRegime
from nautilus_engine.strategies.base import (
    InstitutionalStrategyBase,
    InstitutionalStrategyConfig,
    SignalDecision,
    TelemetryEvent,
)


class AdaptiveRegimeConfig(InstitutionalStrategyConfig, frozen=True):
    """Tunable parameters for AdaptiveRegimeStrategy."""

    # Trend following thresholds
    trend_min_er: float = 0.28
    trend_stop_atr: float = 2.0
    trend_tp_atr: float = 4.2

    # Mean reversion thresholds
    mr_bb_low: float = 0.12
    mr_bb_high: float = 0.88
    mr_rsi_oversold: float = 34.0
    mr_rsi_overbought: float = 66.0
    mr_stop_atr: float = 1.6
    mr_tp_atr: float = 2.8

    # High-volatility size reduction
    high_vol_size_scale: float = 0.50


class AdaptiveRegimeStrategy(InstitutionalStrategyBase):
    """Regime-switching trend + mean-reversion NautilusTrader strategy."""

    def __init__(
        self,
        config: AdaptiveRegimeConfig,
        telemetry_callback: Optional[Callable[[TelemetryEvent], None]] = None,
    ):
        super().__init__(config=config, telemetry_callback=telemetry_callback)
        self.cfg = config

    def evaluate_signal(self, snap: FeatureSnapshot) -> SignalDecision:
        regime = snap.regime

        # ------------------------------------------------------------------
        # 1. Bullish Trend Continuation / Pullback-Resumption
        # ------------------------------------------------------------------
        if regime == MarketRegime.TRENDING_UP:
            ema_aligned = snap.ema_9 > snap.ema_21 > snap.ema_50 and snap.close > snap.ema_200
            momentum_ok = snap.macd_hist > 0 and snap.dm_spread > 0.12
            not_overextended = 45.0 <= snap.rsi_14 <= 70.0 and snap.bb_pos < 0.90
            volume_ok = snap.volume_zscore_20 > -0.3

            if ema_aligned and momentum_ok and not_overextended and volume_ok and snap.bar_imbalance > 0.15:
                conf = min(0.95, 0.55 + 0.40 * snap.efficiency_ratio + 0.15 * max(0.0, snap.dm_spread))
                return SignalDecision(
                    direction=1,
                    confidence=conf,
                    stop_atr_mult=self.cfg.trend_stop_atr,
                    tp_atr_mult=self.cfg.trend_tp_atr,
                    reason="TREND_LONG: Macro EMA200 + ribbon + MACD + DM+",
                    size_scale=1.0,
                )

        # ------------------------------------------------------------------
        # 2. Bearish Trend Continuation
        # ------------------------------------------------------------------
        elif regime == MarketRegime.TRENDING_DOWN:
            ema_aligned = snap.ema_9 < snap.ema_21 < snap.ema_50 and snap.close < snap.ema_200
            momentum_ok = snap.macd_hist < 0 and snap.dm_spread < -0.12
            not_overextended = 30.0 <= snap.rsi_14 <= 55.0 and snap.bb_pos > 0.10
            volume_ok = snap.volume_zscore_20 > -0.3

            if ema_aligned and momentum_ok and not_overextended and volume_ok and snap.bar_imbalance < -0.15:
                conf = min(0.95, 0.55 + 0.40 * snap.efficiency_ratio + 0.15 * max(0.0, -snap.dm_spread))
                return SignalDecision(
                    direction=-1,
                    confidence=conf,
                    stop_atr_mult=self.cfg.trend_stop_atr,
                    tp_atr_mult=self.cfg.trend_tp_atr,
                    reason="TREND_SHORT: Macro EMA200 + ribbon + MACD + DM-",
                    size_scale=1.0,
                )

        # ------------------------------------------------------------------
        # 3. Ranging Regime: Mean Reversion & Squeeze Breakout
        # ------------------------------------------------------------------
        elif regime == MarketRegime.RANGING:
            # Oversold bounce with bullish bar reversal / lower wick rejection
            if (
                snap.bb_pos <= self.cfg.mr_bb_low
                and snap.rsi_14 <= self.cfg.mr_rsi_oversold
                and (snap.bar_imbalance > 0.05 or snap.lower_wick_ratio > 0.35)
                and snap.close >= snap.ema_200 * 0.96
            ):
                conf = min(0.90, 0.60 + (self.cfg.mr_rsi_oversold - snap.rsi_14) / 40.0)
                return SignalDecision(
                    direction=1,
                    confidence=conf,
                    stop_atr_mult=self.cfg.mr_stop_atr,
                    tp_atr_mult=self.cfg.mr_tp_atr,
                    reason="RANGE_MR_LONG: BB/RSI oversold + rejection",
                    size_scale=0.80,
                )

            # Overbought fade with bearish bar reversal / upper wick rejection
            if (
                snap.bb_pos >= self.cfg.mr_bb_high
                and snap.rsi_14 >= self.cfg.mr_rsi_overbought
                and (snap.bar_imbalance < -0.05 or snap.upper_wick_ratio > 0.35)
                and snap.close <= snap.ema_200 * 1.04
            ):
                conf = min(0.90, 0.60 + (snap.rsi_14 - self.cfg.mr_rsi_overbought) / 40.0)
                return SignalDecision(
                    direction=-1,
                    confidence=conf,
                    stop_atr_mult=self.cfg.mr_stop_atr,
                    tp_atr_mult=self.cfg.mr_tp_atr,
                    reason="RANGE_MR_SHORT: BB/RSI overbought + rejection",
                    size_scale=0.80,
                )

        # ------------------------------------------------------------------
        # 4. High Volatility Regime: Strict Breakout Only, Half Size
        # ------------------------------------------------------------------
        elif regime == MarketRegime.HIGH_VOL:
            if snap.dc_pos > 0.95 and snap.ema_9 > snap.ema_21 and snap.bar_imbalance > 0.30 and snap.volume_zscore_20 > 0.8:
                return SignalDecision(
                    direction=1,
                    confidence=0.72,
                    stop_atr_mult=2.4,
                    tp_atr_mult=4.8,
                    reason="HIGH_VOL_BREAKOUT_LONG",
                    size_scale=self.cfg.high_vol_size_scale,
                )
            if snap.dc_pos < 0.05 and snap.ema_9 < snap.ema_21 and snap.bar_imbalance < -0.30 and snap.volume_zscore_20 > 0.8:
                return SignalDecision(
                    direction=-1,
                    confidence=0.72,
                    stop_atr_mult=2.4,
                    tp_atr_mult=4.8,
                    reason="HIGH_VOL_BREAKOUT_SHORT",
                    size_scale=self.cfg.high_vol_size_scale,
                )

        return SignalDecision(direction=0, confidence=0.0, stop_atr_mult=2.0, tp_atr_mult=3.0)
