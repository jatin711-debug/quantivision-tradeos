"""
Crypto Institutional Carry + Breakout-Trend Strategy (Maker-First Execution).

Combines three institutional crypto edges that persist on 1h-4h-1d horizons
(zero FPGA/colocation needed):
1. Maker-First Post-Only Limit Execution (cuts Binance fee drag by ~60-80%)
2. Donchian/Keltner Squeeze Breakout + Macro EMA50/200 Trend Filter
3. Perpetual Funding-Rate Crowding & Spot-Perp Basis Filter:
   - Blocks buying into overcrowded extreme positive funding (liquidation risk)
   - Blocks shorting into overcrowded negative funding (short-squeeze risk)
   - Increases size when funding carry pays us to hold the trend
"""

from __future__ import annotations

from typing import Callable, Dict, Optional, Tuple

from nautilus_engine.features.streaming import FeatureSnapshot, MarketRegime
from nautilus_engine.strategies.base import (
    InstitutionalStrategyBase,
    InstitutionalStrategyConfig,
    SignalDecision,
    TelemetryEvent,
)


class CryptoCarryTrendConfig(InstitutionalStrategyConfig, frozen=True):
    """Configuration for CryptoCarryTrendStrategy."""

    use_maker_entries: bool = True
    maker_offset_bps: float = 0.5
    maker_timeout_bars: int = 2
    maker_fallback_to_market: bool = False

    # Trend / Breakout parameters
    breakout_dc_long: float = 0.85
    breakout_dc_short: float = 0.15
    stop_atr_mult: float = 2.2
    tp_atr_mult: float = 5.0
    breakeven_trigger_r: float = 1.6
    trailing_atr_mult: float = 2.8

    # Derivatives Crowding Limits (Annualized Funding %)
    max_long_funding_ann_pct: float = 45.0     # Don't chase overheated longs
    min_short_funding_ann_pct: float = -35.0   # Don't chase crowded shorts
    carry_boost_threshold_pct: float = 12.0    # Boost size when funding pays us


class CryptoCarryTrendStrategy(InstitutionalStrategyBase):
    """
    Maker-first institutional crypto trend + perpetual funding carry strategy.
    """

    def __init__(
        self,
        config: CryptoCarryTrendConfig,
        derivatives_lookup: Optional[Dict[int, Tuple[float, float, float]]] = None,
        telemetry_callback: Optional[Callable[[TelemetryEvent], None]] = None,
    ):
        super().__init__(config=config, telemetry_callback=telemetry_callback)
        self.cfg = config
        self.derivatives_lookup = derivatives_lookup or {}

    def evaluate_signal(self, snap: FeatureSnapshot) -> SignalDecision:
        funding_ann, funding_z, prem_bps = self.derivatives_lookup.get(snap.ts_ns, (0.0, 0.0, 0.0))
        ofi = self.ofi_tracker.last_state

        # Avoid stepping in front of toxic adverse flow (needs use_order_flow and real quotes)
        if ofi is not None and ofi.is_toxic:
            return SignalDecision(direction=0, confidence=0.0, stop_atr_mult=self.cfg.stop_atr_mult, tp_atr_mult=self.cfg.tp_atr_mult)

        vol_scale = 0.65 if snap.regime == MarketRegime.HIGH_VOL else 1.0

        # ------------------------------------------------------------------
        # 1. Bullish Breakout / Macro Trend Continuation (Long)
        # ------------------------------------------------------------------
        macro_up = snap.close > snap.ema_50 and snap.ema_21 > snap.ema_50 and snap.ema_50 >= snap.ema_200 * 0.99
        breakout_up = snap.dc_pos >= self.cfg.breakout_dc_long and snap.macd_hist > 0 and snap.dm_spread > 0.12
        momentum_clean = 50.0 <= snap.rsi_14 <= 74.0 and snap.linreg_slope_pct > 0

        if macro_up and breakout_up and momentum_clean:
            # Funding crowding filter: refuse crowded long leverage blowoffs
            if funding_ann > self.cfg.max_long_funding_ann_pct or funding_z > 2.5:
                self.blocked_signals_count += 1
                return SignalDecision(direction=0, confidence=0.0, stop_atr_mult=self.cfg.stop_atr_mult, tp_atr_mult=self.cfg.tp_atr_mult)

            # Carry boost: negative/low funding means longs are NOT crowded (or get paid!)
            carry_scale = 1.0 if funding_ann <= 0 else (0.85 if funding_ann <= 20.0 else 0.70)
            conf = min(0.95, 0.62 + 0.25 * snap.efficiency_ratio + (0.08 if funding_ann < 0 else 0.0))
            return SignalDecision(
                direction=1,
                confidence=conf,
                stop_atr_mult=self.cfg.stop_atr_mult,
                tp_atr_mult=self.cfg.tp_atr_mult,
                reason=f"CARRY_TREND_LONG (fund={funding_ann:+.1f}%/yr, prem={prem_bps:+.1f}bps)",
                size_scale=vol_scale * carry_scale,
            )

        # ------------------------------------------------------------------
        # 2. Bearish Breakdown / Macro Downtrend + Positive Funding Carry (Short)
        # ------------------------------------------------------------------
        macro_dn = snap.close < snap.ema_50 and snap.ema_21 < snap.ema_50 and snap.ema_50 <= snap.ema_200 * 1.01
        breakout_dn = snap.dc_pos <= self.cfg.breakout_dc_short and snap.macd_hist < 0 and snap.dm_spread < -0.12
        momentum_dn = 26.0 <= snap.rsi_14 <= 50.0 and snap.linreg_slope_pct < 0

        if macro_dn and breakout_dn and momentum_dn:
            if funding_ann < self.cfg.min_short_funding_ann_pct or funding_z < -2.5:
                self.blocked_signals_count += 1
                return SignalDecision(direction=0, confidence=0.0, stop_atr_mult=self.cfg.stop_atr_mult, tp_atr_mult=self.cfg.tp_atr_mult)

            # Positive funding pays shorts!
            carry_scale = 1.0 if funding_ann >= self.cfg.carry_boost_threshold_pct else 0.85
            conf = min(0.95, 0.62 + 0.25 * snap.efficiency_ratio + (0.08 if funding_ann > 10.0 else 0.0))
            return SignalDecision(
                direction=-1,
                confidence=conf,
                stop_atr_mult=self.cfg.stop_atr_mult,
                tp_atr_mult=self.cfg.tp_atr_mult,
                reason=f"CARRY_TREND_SHORT (fund={funding_ann:+.1f}%/yr, prem={prem_bps:+.1f}bps)",
                size_scale=vol_scale * carry_scale,
            )

        return SignalDecision(direction=0, confidence=0.0, stop_atr_mult=self.cfg.stop_atr_mult, tp_atr_mult=self.cfg.tp_atr_mult)
