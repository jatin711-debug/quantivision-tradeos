"""
Strictly Causal Institutional Price-Action & Microstructure Module.

LuxAlgo-inspired market structure, Fair Value Gaps (FVG), Volatility Squeeze
momentum, Liquidity Sweeps, and Rolling Volume Profile (POC / VAH / VAL)
engineered with ZERO repainting and ZERO future look-ahead:

- Swing pivots confirm ONLY after `right_bars` subsequent candles have closed.
- Fair Value Gaps (3-candle imbalances) are detected strictly at bar `t` close
  and removed upon causal price mitigation.
- Rolling Volume Profile computes Point of Control (POC) and 70% Value Area
  (VAH / VAL) over the trailing `vp_window` bars <= `t`.
- All outputs are scale-invariant (ATR-normalized or bounded) for direct use in
  Purged ML models and TradingView Lightweight Charts overlays.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Deque, List, Tuple


@dataclass(frozen=True)
class PriceActionSnapshot:
    """Strictly causal per-bar snapshot of SMC, FVG, Squeeze, and Volume Profile."""

    # Smart Money Concepts (Market Structure)
    smc_trend: float            # +1.0 bullish, -1.0 bearish, 0.0 neutral
    smc_event: float            # +2 CHoCH bull, +1 BOS bull, -1 BOS bear, -2 CHoCH bear, 0 none
    smc_swing_high: float       # Last confirmed causal swing high
    smc_swing_low: float        # Last confirmed causal swing low
    smc_premium_discount: float # Position in [swing_low, swing_high], ~0 discount .. ~1 premium
    liquidity_sweep: float      # +1.0 bull sweep (wick below swing low, close above), -1.0 bear sweep

    # Unmitigated Fair Value Gaps (Imbalance Zones)
    fvg_bull_level: float       # Nearest active bullish FVG mid below price (0.0 if none)
    fvg_bear_level: float       # Nearest active bearish FVG mid above price (0.0 if none)
    fvg_imbalance_score: float  # (bull_count - bear_count) / max(total, 1) in [-1, 1]
    dist_to_fvg_atr: float      # Signed ATR-normalized proximity to nearest FVG

    # Volatility Squeeze Momentum (BB inside KC + release + detrended momentum)
    squeeze_duration: float     # Consecutive bars in squeeze (normalized / 20.0)
    squeeze_release: float      # +1.0 bull release, -1.0 bear release, 0.0 otherwise
    squeeze_momentum: float     # Detrended momentum normalized by ATR

    # Rolling Volume Profile (60-bar trailing 70% Value Area)
    vp_poc: float               # Point of Control price
    vp_vah: float               # Value Area High (70% volume upper bound)
    vp_val: float               # Value Area Low (70% volume lower bound)
    price_vs_poc_atr: float     # (close - poc) / atr, clipped to [-5, 5]
    vp_value_area_pos: float    # (close - val) / (vah - val), clipped to [-2, 3]


class CausalPriceActionTracker:
    """
    Streaming, strictly causal tracker for SMC structure, FVGs, Squeeze Momentum,
    Liquidity Sweeps, and Rolling Volume Profile.
    """

    def __init__(
        self,
        pivot_left: int = 5,
        pivot_right: int = 5,
        vp_window: int = 60,
        vp_bins: int = 24,
        max_active_fvgs: int = 12,
        min_fvg_atr_mult: float = 0.15,
    ):
        self.pivot_left = max(2, pivot_left)
        self.pivot_right = max(2, pivot_right)
        self.vp_window = max(20, vp_window)
        self.vp_bins = max(10, vp_bins)
        self.max_active_fvgs = max_active_fvgs
        self.min_fvg_atr_mult = min_fvg_atr_mult

        pivot_span = self.pivot_left + self.pivot_right + 1
        self._highs: Deque[float] = deque(maxlen=max(pivot_span, 25))
        self._lows: Deque[float] = deque(maxlen=max(pivot_span, 25))
        self._closes: Deque[float] = deque(maxlen=25)

        # Rolling OHLCV window for Volume Profile
        self._vp_bars: Deque[Tuple[float, float, float, float]] = deque(maxlen=self.vp_window)

        # SMC causal state
        self._swing_high: float = 0.0
        self._swing_low: float = 0.0
        self._smc_trend: float = 0.0
        self._high_broken: bool = False
        self._low_broken: bool = False

        # Active unmitigated FVG zones: (low_edge, high_edge, mid)
        self._bull_fvgs: List[Tuple[float, float, float]] = []
        self._bear_fvgs: List[Tuple[float, float, float]] = []

        # Squeeze state
        self._prev_squeeze_on: bool = False
        self._squeeze_bars: int = 0

    def update(
        self,
        open_: float,
        high: float,
        low: float,
        close: float,
        volume: float,
        atr: float,
        squeeze_on: bool,
        bb_middle: float,
        dc_upper: float,
        dc_lower: float,
    ) -> PriceActionSnapshot:
        """Update all causal price-action trackers on bar close `t`."""
        self._highs.append(high)
        self._lows.append(low)
        self._closes.append(close)
        self._vp_bars.append((high, low, close, max(volume, 0.0)))

        safe_atr = max(atr, close * 1e-4, 1e-9)

        # -----------------------------------------------------------------
        # 1. CAUSAL SWING PIVOTS (confirmed strictly at bar t for t - right)
        # -----------------------------------------------------------------
        pivot_span = self.pivot_left + self.pivot_right + 1
        if len(self._highs) >= pivot_span:
            h_win = list(self._highs)[-pivot_span:]
            l_win = list(self._lows)[-pivot_span:]
            center = self.pivot_left
            cand_h = h_win[center]
            cand_l = l_win[center]
            if cand_h >= max(h_win) and cand_h > max(h_win[:center]):
                self._swing_high = cand_h
                self._high_broken = False
            if cand_l <= min(l_win) and cand_l < min(l_win[:center]):
                self._swing_low = cand_l
                self._low_broken = False

        if self._swing_high <= 0.0:
            self._swing_high = max(self._highs)
        if self._swing_low <= 0.0:
            self._swing_low = min(self._lows)

        # -----------------------------------------------------------------
        # 2. CAUSAL BOS / CHoCH & LIQUIDITY SWEEPS
        # -----------------------------------------------------------------
        smc_event = 0.0
        liquidity_sweep = 0.0

        if self._swing_high > 0.0:
            if close > self._swing_high and not self._high_broken:
                smc_event = 2.0 if self._smc_trend < 0.0 else 1.0
                self._smc_trend = 1.0
                self._high_broken = True
            elif high > self._swing_high and close <= self._swing_high:
                liquidity_sweep = -1.0

        if self._swing_low > 0.0:
            if close < self._swing_low and not self._low_broken:
                smc_event = -2.0 if self._smc_trend > 0.0 else -1.0
                self._smc_trend = -1.0
                self._low_broken = True
            elif low < self._swing_low and close >= self._swing_low and liquidity_sweep == 0.0:
                liquidity_sweep = 1.0

        swing_span = max(self._swing_high - self._swing_low, safe_atr)
        smc_prem_disc = max(-1.0, min(2.0, (close - self._swing_low) / swing_span))

        # -----------------------------------------------------------------
        # 3. CAUSAL FAIR VALUE GAPS (3-bar imbalance + mitigation)
        # -----------------------------------------------------------------
        # Mitigate existing zones if price traded through their midpoint
        self._bull_fvgs = [z for z in self._bull_fvgs if low > z[2]]
        self._bear_fvgs = [z for z in self._bear_fvgs if high < z[2]]

        if len(self._highs) >= 3:
            h_t2 = self._highs[-3]
            l_t2 = self._lows[-3]
            min_gap = safe_atr * self.min_fvg_atr_mult
            # Bullish FVG: current low > high 2 bars ago
            if low - h_t2 >= min_gap:
                mid = 0.5 * (h_t2 + low)
                self._bull_fvgs.append((h_t2, low, mid))
                if len(self._bull_fvgs) > self.max_active_fvgs:
                    self._bull_fvgs.pop(0)
            # Bearish FVG: current high < low 2 bars ago
            if l_t2 - high >= min_gap:
                mid = 0.5 * (high + l_t2)
                self._bear_fvgs.append((high, l_t2, mid))
                if len(self._bear_fvgs) > self.max_active_fvgs:
                    self._bear_fvgs.pop(0)

        bull_below = [z[2] for z in self._bull_fvgs if z[2] <= close]
        bear_above = [z[2] for z in self._bear_fvgs if z[2] >= close]
        nearest_bull_fvg = max(bull_below) if bull_below else 0.0
        nearest_bear_fvg = min(bear_above) if bear_above else 0.0

        n_bull = len(self._bull_fvgs)
        n_bear = len(self._bear_fvgs)
        fvg_imbalance_score = (n_bull - n_bear) / max(n_bull + n_bear, 1)

        # Signed proximity: positive when sitting right above a bullish FVG support,
        # negative when pressing right beneath an overhead bearish FVG resistance.
        bull_prox = (
            max(0.0, 1.0 - ((close - nearest_bull_fvg) / (4.0 * safe_atr)))
            if nearest_bull_fvg > 0.0
            else 0.0
        )
        bear_prox = (
            max(0.0, 1.0 - ((nearest_bear_fvg - close) / (4.0 * safe_atr)))
            if nearest_bear_fvg > 0.0
            else 0.0
        )
        dist_to_fvg_atr = bull_prox - bear_prox

        # -----------------------------------------------------------------
        # 4. CAUSAL VOLATILITY SQUEEZE MOMENTUM & RELEASE
        # -----------------------------------------------------------------
        dc_mid = 0.5 * (dc_upper + dc_lower)
        ref_mid = 0.5 * (dc_mid + bb_middle)
        squeeze_momentum = max(-5.0, min(5.0, (close - ref_mid) / safe_atr))

        squeeze_release = 0.0
        if squeeze_on:
            self._squeeze_bars += 1
        else:
            if self._prev_squeeze_on and self._squeeze_bars >= 2:
                squeeze_release = 1.0 if squeeze_momentum >= 0.0 else -1.0
            self._squeeze_bars = 0
        self._prev_squeeze_on = squeeze_on
        squeeze_duration = min(1.0, self._squeeze_bars / 20.0)

        # -----------------------------------------------------------------
        # 5. CAUSAL ROLLING VOLUME PROFILE (POC / VAH / VAL)
        # -----------------------------------------------------------------
        vp_poc, vp_vah, vp_val = self._compute_volume_profile(close, safe_atr)
        price_vs_poc_atr = max(-5.0, min(5.0, (close - vp_poc) / safe_atr))
        va_span = max(vp_vah - vp_val, safe_atr * 0.5)
        vp_va_pos = max(-2.0, min(3.0, (close - vp_val) / va_span))

        return PriceActionSnapshot(
            smc_trend=self._smc_trend,
            smc_event=smc_event,
            smc_swing_high=self._swing_high,
            smc_swing_low=self._swing_low,
            smc_premium_discount=smc_prem_disc,
            liquidity_sweep=liquidity_sweep,
            fvg_bull_level=nearest_bull_fvg,
            fvg_bear_level=nearest_bear_fvg,
            fvg_imbalance_score=fvg_imbalance_score,
            dist_to_fvg_atr=dist_to_fvg_atr,
            squeeze_duration=squeeze_duration,
            squeeze_release=squeeze_release,
            squeeze_momentum=squeeze_momentum,
            vp_poc=vp_poc,
            vp_vah=vp_vah,
            vp_val=vp_val,
            price_vs_poc_atr=price_vs_poc_atr,
            vp_value_area_pos=vp_va_pos,
        )

    def _compute_volume_profile(self, fallback_price: float, safe_atr: float) -> Tuple[float, float, float]:
        if len(self._vp_bars) < 5:
            return fallback_price, fallback_price + safe_atr, max(0.0, fallback_price - safe_atr)

        lo = min(b[1] for b in self._vp_bars)
        hi = max(b[0] for b in self._vp_bars)
        span = hi - lo
        if span <= 1e-12:
            return fallback_price, fallback_price + safe_atr, max(0.0, fallback_price - safe_atr)

        n_bins = self.vp_bins
        step = span / n_bins
        hist = [0.0] * n_bins
        total_vol = 0.0

        for bh, bl, bc, bv in self._vp_bars:
            vol = bv if bv > 0.0 else 1.0
            i0 = max(0, min(n_bins - 1, int((bl - lo) / step)))
            i1 = max(0, min(n_bins - 1, int((bh - lo) / step)))
            n_touched = i1 - i0 + 1
            share = vol / n_touched
            for idx in range(i0, i1 + 1):
                hist[idx] += share
            total_vol += vol

        poc_idx = max(range(n_bins), key=lambda i: hist[i])
        poc_price = lo + (poc_idx + 0.5) * step

        # Expand outward from POC until >= 70% of rolling volume is captured
        target_vol = 0.70 * max(total_vol, 1e-9)
        acc = hist[poc_idx]
        left = poc_idx
        right = poc_idx
        while acc < target_vol and (left > 0 or right < n_bins - 1):
            left_v = hist[left - 1] if left > 0 else -1.0
            right_v = hist[right + 1] if right < n_bins - 1 else -1.0
            if right_v >= left_v and right < n_bins - 1:
                right += 1
                acc += hist[right]
            elif left > 0:
                left -= 1
                acc += hist[left]
            else:
                break

        val_price = lo + left * step
        vah_price = lo + (right + 1) * step
        return poc_price, vah_price, val_price
