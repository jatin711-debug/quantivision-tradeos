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
        return evaluate_adaptive(snap, self.cfg)


def evaluate_adaptive(
    snap: FeatureSnapshot, cfg: AdaptiveRegimeConfig, checks: Optional[dict[str, bool]] = None,
) -> SignalDecision:
    """Use the same predicates for live decisions, backtests and the paper monitor."""
    regime = snap.regime
    hold = SignalDecision(direction=0, confidence=0.0, stop_atr_mult=2.0, tp_atr_mult=3.0)

    def passed(criteria: dict[str, bool]) -> bool:
        if checks is not None:
            checks.update({name: bool(ok) for name, ok in criteria.items()})
        return all(criteria.values())

    if regime in (MarketRegime.TRENDING_UP, MarketRegime.TRENDING_DOWN):
        up = regime == MarketRegime.TRENDING_UP
        side = 1 if up else -1
        if passed({
            "EMA 9/21/50 aligned": (snap.ema_9 > snap.ema_21 > snap.ema_50 if up
                                    else snap.ema_9 < snap.ema_21 < snap.ema_50),
            "Above EMA 200" if up else "Below EMA 200": (snap.close - snap.ema_200) * side > 0,
            "MACD momentum": snap.macd_hist * side > 0,
            "Directional spread": snap.dm_spread * side > 0.12,
            "RSI 45–70" if up else "RSI 30–55": (45 <= snap.rsi_14 <= 70 if up else 30 <= snap.rsi_14 <= 55),
            "Inside band limit": snap.bb_pos < 0.90 if up else snap.bb_pos > 0.10,
            "Volume z > -0.3": snap.volume_zscore_20 > -0.3,
            "Candle imbalance": snap.bar_imbalance * side > 0.15,
        }):
            confidence = min(0.95, 0.55 + 0.40 * snap.efficiency_ratio + 0.15 * max(0.0, side * snap.dm_spread))
            reason = ("TREND_LONG: Macro EMA200 + ribbon + MACD + DM+" if up
                      else "TREND_SHORT: Macro EMA200 + ribbon + MACD + DM-")
            return SignalDecision(side, confidence, cfg.trend_stop_atr, cfg.trend_tp_atr, reason)

    elif regime == MarketRegime.RANGING:
        # The default low and high bands are disjoint. Explain the nearer
        # setup, while still allowing either configured trigger.
        long = {
            f"Lower band ≤ {cfg.mr_bb_low:g}": snap.bb_pos <= cfg.mr_bb_low,
            f"RSI ≤ {cfg.mr_rsi_oversold:g}": snap.rsi_14 <= cfg.mr_rsi_oversold,
            "Bullish rejection": snap.bar_imbalance > 0.05 or snap.lower_wick_ratio > 0.35,
            "Near EMA 200": snap.close >= snap.ema_200 * 0.96,
        }
        short = {
            f"Upper band ≥ {cfg.mr_bb_high:g}": snap.bb_pos >= cfg.mr_bb_high,
            f"RSI ≥ {cfg.mr_rsi_overbought:g}": snap.rsi_14 >= cfg.mr_rsi_overbought,
            "Bearish rejection": snap.bar_imbalance < -0.05 or snap.upper_wick_ratio > 0.35,
            "Near EMA 200": snap.close <= snap.ema_200 * 1.04,
        }
        bullish = all(long.values()) or (not all(short.values()) and snap.bb_pos <= 0.5)
        if passed(long if bullish else short):
            distance = cfg.mr_rsi_oversold - snap.rsi_14 if bullish else snap.rsi_14 - cfg.mr_rsi_overbought
            reason = ("RANGE_MR_LONG: BB/RSI oversold + rejection" if bullish
                      else "RANGE_MR_SHORT: BB/RSI overbought + rejection")
            return SignalDecision(1 if bullish else -1, min(0.90, 0.60 + distance / 40.0),
                                  cfg.mr_stop_atr, cfg.mr_tp_atr, reason, 0.80)

    elif regime == MarketRegime.HIGH_VOL:
        up = snap.dc_pos >= 0.5
        side = 1 if up else -1
        if passed({
            "Donchian breakout": snap.dc_pos > 0.95 if up else snap.dc_pos < 0.05,
            "EMA 9/21 aligned": (snap.ema_9 - snap.ema_21) * side > 0,
            "Candle imbalance": snap.bar_imbalance * side > 0.30,
            "Volume z > 0.8": snap.volume_zscore_20 > 0.8,
        }):
            reason = "HIGH_VOL_BREAKOUT_LONG" if up else "HIGH_VOL_BREAKOUT_SHORT"
            return SignalDecision(side, 0.72, 2.4, 4.8, reason, cfg.high_vol_size_scale)
    return hold
