"""
O(1) Incremental Streaming Feature & Indicator Engine.

Powered by NautilusTrader's compiled Rust/Cython indicators so there is:
- ZERO Pandas DataFrame reallocation on the live hot path
- ZERO training-serving skew (offline ML training iterates bars through
  this exact same engine as live/backtest Nautilus strategies)
- Unlimited free indicators available to strategies and the web dashboard
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Deque, Dict, List, Optional

import pandas as pd

from nautilus_trader.indicators import (
    AverageTrueRange,
    BollingerBands,
    CommodityChannelIndex,
    DirectionalMovement,
    DonchianChannel,
    EfficiencyRatio,
    ExponentialMovingAverage,
    HullMovingAverage,
    KeltnerChannel,
    LinearRegression,
    MovingAverageConvergenceDivergence,
    OnBalanceVolume,
    RateOfChange,
    RelativeStrengthIndex,
    Stochastics,
    VolatilityRatio,
    VolumeWeightedAveragePrice,
)
from nautilus_trader.model.data import Bar

from nautilus_engine.features.price_action import CausalPriceActionTracker, PriceActionSnapshot


# Bump whenever the meaning or order of `FeatureSnapshot.to_ml_vector` changes.
# Models record the version they were trained on and refuse to load on a mismatch.
#   2: vol_ratio is ATR(14) / ATR(28). Version 1 had it inverted.
FEATURE_SCHEMA_VERSION = 2

# ATR(14) / ATR(28) above which volatility counts as expanding. On Binance
# BTC/ETH/SOL candles from 1m to 1d this marks roughly the top 5% of bars.
HIGH_VOL_RATIO = 1.30


class MarketRegime(str, Enum):
    WARMUP = "warmup"
    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    RANGING = "ranging"
    HIGH_VOL = "high_vol"


class _RollingStats:
    """Exact O(1) sliding-window mean & standard deviation."""

    __slots__ = ("period", "buf", "_sum", "_sum_sq")

    def __init__(self, period: int):
        self.period = period
        self.buf: Deque[float] = deque(maxlen=period)
        self._sum = 0.0
        self._sum_sq = 0.0

    def update(self, x: float) -> None:
        if len(self.buf) == self.period:
            old = self.buf[0]
            self._sum -= old
            self._sum_sq -= old * old
        self.buf.append(x)
        self._sum += x
        self._sum_sq += x * x

    @property
    def initialized(self) -> bool:
        return len(self.buf) >= self.period

    @property
    def mean(self) -> float:
        n = len(self.buf)
        return self._sum / n if n > 0 else 0.0

    @property
    def std(self) -> float:
        n = len(self.buf)
        if n < 2:
            return 0.0
        var = max(0.0, (self._sum_sq / n) - (self.mean ** 2))
        return math.sqrt(var)

    def zscore(self, x: float) -> float:
        s = self.std
        if s <= 1e-12:
            return 0.0
        return (x - self.mean) / s


@dataclass(frozen=True)
class FeatureSnapshot:
    """Immutable per-bar snapshot of all streaming indicators & alpha features."""

    ts_ns: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    initialized: bool
    regime: MarketRegime

    # Trend & Moving Averages
    ema_9: float
    ema_21: float
    ema_50: float
    ema_200: float
    hma_20: float
    vwap: float

    # Momentum & Oscillators
    rsi_14: float
    macd: float
    macd_signal: float
    macd_hist: float
    stoch_k: float
    stoch_d: float
    cci_20: float
    roc_10: float

    # Volatility & Channels
    atr_14: float
    atr_pct: float
    bb_upper: float
    bb_middle: float
    bb_lower: float
    bb_width: float
    bb_pos: float
    kc_upper: float
    kc_lower: float
    squeeze_on: float  # 1.0 when Bollinger inside Keltner (volatility compression)
    dc_upper: float
    dc_lower: float
    dc_pos: float
    vol_ratio: float   # ATR(14) / ATR(28): above 1.0 when volatility is expanding

    # Trend Strength & Regression
    efficiency_ratio: float
    dm_pos: float
    dm_neg: float
    dm_spread: float
    linreg_slope_pct: float
    linreg_r2: float

    # Microstructure & Statistical
    log_return_1: float
    log_return_5: float
    return_zscore_20: float
    volume_zscore_20: float
    realized_vol_20: float
    bar_imbalance: float      # (close - open) / (high - low) in [-1, 1]
    upper_wick_ratio: float
    lower_wick_ratio: float
    ema_9_21_spread: float
    ema_21_50_spread: float
    price_vs_ema50: float
    price_vs_vwap: float
    obv_slope: float

    # Causal Institutional Price Action (SMC / FVG / Squeeze / Volume Profile)
    smc_trend: float = 0.0
    smc_event: float = 0.0
    smc_swing_high: float = 0.0
    smc_swing_low: float = 0.0
    smc_premium_discount: float = 0.5
    liquidity_sweep: float = 0.0
    fvg_bull_level: float = 0.0
    fvg_bear_level: float = 0.0
    fvg_imbalance_score: float = 0.0
    dist_to_fvg_atr: float = 0.0
    squeeze_duration: float = 0.0
    squeeze_release: float = 0.0
    squeeze_momentum: float = 0.0
    vp_poc: float = 0.0
    vp_vah: float = 0.0
    vp_val: float = 0.0
    price_vs_poc_atr: float = 0.0
    vp_value_area_pos: float = 0.5

    def to_ml_vector(self) -> List[float]:
        """Stationary, scale-invariant feature vector for ML alpha models."""
        return [
            self.rsi_14 / 100.0,
            self.macd_hist / (self.atr_14 + 1e-9),
            self.stoch_k / 100.0,
            (self.stoch_k - self.stoch_d) / 100.0,
            max(-5.0, min(5.0, self.cci_20 / 100.0)),
            self.roc_10,
            self.atr_pct,
            self.bb_width,
            self.bb_pos,
            self.squeeze_on,
            self.dc_pos,
            self.vol_ratio,
            self.efficiency_ratio,
            self.dm_spread,
            self.linreg_slope_pct,
            self.linreg_r2,
            self.log_return_1,
            self.log_return_5,
            self.return_zscore_20,
            self.volume_zscore_20,
            self.realized_vol_20,
            self.bar_imbalance,
            self.upper_wick_ratio,
            self.lower_wick_ratio,
            self.ema_9_21_spread,
            self.ema_21_50_spread,
            self.price_vs_ema50,
            self.price_vs_vwap,
            self.obv_slope,
            # Pruned OOS-validated continuous causal price-action features
            # (discrete SMC/FVG/sweep flags remain available on FeatureSnapshot & UI overlays)
            self.smc_premium_discount,
            self.squeeze_momentum,
            self.price_vs_poc_atr,
            self.vp_value_area_pos,
        ]

    @staticmethod
    def ml_feature_names() -> List[str]:
        return [
            "rsi_14_norm",
            "macd_hist_atr",
            "stoch_k_norm",
            "stoch_kd_spread",
            "cci_20_clip",
            "roc_10",
            "atr_pct",
            "bb_width",
            "bb_pos",
            "squeeze_on",
            "dc_pos",
            "vol_ratio",
            "efficiency_ratio",
            "dm_spread",
            "linreg_slope_pct",
            "linreg_r2",
            "log_return_1",
            "log_return_5",
            "return_zscore_20",
            "volume_zscore_20",
            "realized_vol_20",
            "bar_imbalance",
            "upper_wick_ratio",
            "lower_wick_ratio",
            "ema_9_21_spread",
            "ema_21_50_spread",
            "price_vs_ema50",
            "price_vs_vwap",
            "obv_slope",
            "smc_premium_discount",
            "squeeze_momentum",
            "price_vs_poc_atr",
            "vp_value_area_pos",
        ]

    def to_dashboard_dict(self) -> Dict[str, float | str | bool]:
        """Full indicator payload for TradingView Lightweight Charts & widgets."""
        return {
            "ts_ns": self.ts_ns,
            "regime": self.regime.value,
            "initialized": self.initialized,
            "ema_9": round(self.ema_9, 6),
            "ema_21": round(self.ema_21, 6),
            "ema_50": round(self.ema_50, 6),
            "ema_200": round(self.ema_200, 6),
            "hma_20": round(self.hma_20, 6),
            "vwap": round(self.vwap, 6),
            "rsi_14": round(self.rsi_14, 2),
            "macd": round(self.macd, 6),
            "macd_signal": round(self.macd_signal, 6),
            "macd_hist": round(self.macd_hist, 6),
            "stoch_k": round(self.stoch_k, 2),
            "stoch_d": round(self.stoch_d, 2),
            "cci_20": round(self.cci_20, 2),
            "roc_10": round(self.roc_10, 5),
            "atr_14": round(self.atr_14, 6),
            "atr_pct": round(self.atr_pct, 5),
            "bb_upper": round(self.bb_upper, 6),
            "bb_middle": round(self.bb_middle, 6),
            "bb_lower": round(self.bb_lower, 6),
            "bb_width": round(self.bb_width, 5),
            "bb_pos": round(self.bb_pos, 4),
            "kc_upper": round(self.kc_upper, 6),
            "kc_lower": round(self.kc_lower, 6),
            "squeeze_on": bool(self.squeeze_on > 0.5),
            "dc_upper": round(self.dc_upper, 6),
            "dc_lower": round(self.dc_lower, 6),
            "efficiency_ratio": round(self.efficiency_ratio, 4),
            "vol_ratio": round(self.vol_ratio, 4),
            "return_zscore_20": round(self.return_zscore_20, 3),
            "volume_zscore_20": round(self.volume_zscore_20, 3),
            "realized_vol_20": round(self.realized_vol_20, 5),
            "bar_imbalance": round(self.bar_imbalance, 4),
            # Causal SMC / FVG / Squeeze / Volume Profile
            "smc_trend": int(self.smc_trend),
            "smc_event": int(self.smc_event),
            "smc_swing_high": round(self.smc_swing_high, 6),
            "smc_swing_low": round(self.smc_swing_low, 6),
            "smc_premium_discount": round(self.smc_premium_discount, 4),
            "liquidity_sweep": int(self.liquidity_sweep),
            "fvg_bull_level": round(self.fvg_bull_level, 6),
            "fvg_bear_level": round(self.fvg_bear_level, 6),
            "fvg_imbalance_score": round(self.fvg_imbalance_score, 4),
            "dist_to_fvg_atr": round(self.dist_to_fvg_atr, 4),
            "squeeze_duration": round(self.squeeze_duration, 4),
            "squeeze_release": int(self.squeeze_release),
            "squeeze_momentum": round(self.squeeze_momentum, 4),
            "vp_poc": round(self.vp_poc, 6),
            "vp_vah": round(self.vp_vah, 6),
            "vp_val": round(self.vp_val, 6),
            "price_vs_poc_atr": round(self.price_vs_poc_atr, 4),
            "vp_value_area_pos": round(self.vp_value_area_pos, 4),
        }


class StreamingFeatureEngine:
    """
    O(1) per-bar compiled indicator & microstructure feature engine.

    Uses NautilusTrader's native Cython/Rust indicator implementations so
    streaming updates take microseconds with zero DataFrame copying.
    """

    def __init__(self, warmup_bars: int = 55):
        self.warmup_bars = warmup_bars
        self.count = 0

        # Native NautilusTrader compiled O(1) indicators
        self.ema_9 = ExponentialMovingAverage(9)
        self.ema_21 = ExponentialMovingAverage(21)
        self.ema_50 = ExponentialMovingAverage(50)
        self.ema_200 = ExponentialMovingAverage(200)
        self.hma_20 = HullMovingAverage(20)
        self.vwap = VolumeWeightedAveragePrice()

        self.rsi_14 = RelativeStrengthIndex(14)
        self.macd = MovingAverageConvergenceDivergence(12, 26)
        self.macd_signal = ExponentialMovingAverage(9)
        self.stoch = Stochastics(14, 3)
        self.cci_20 = CommodityChannelIndex(20)
        self.roc_10 = RateOfChange(10)

        self.atr_14 = AverageTrueRange(14)
        self.bb_20 = BollingerBands(20, 2.0)
        self.kc_20 = KeltnerChannel(20, 1.5)
        self.dc_20 = DonchianChannel(20)
        self.vol_ratio = VolatilityRatio(14, 28)

        self.er_10 = EfficiencyRatio(10)
        self.dm_14 = DirectionalMovement(14)
        self.linreg_20 = LinearRegression(20)
        self.obv = OnBalanceVolume(0)

        # Custom O(1) rolling buffers
        self._closes: Deque[float] = deque(maxlen=6)
        self._ret_stats = _RollingStats(20)
        self._vol_stats = _RollingStats(20)
        self._obv_stats = _RollingStats(10)
        self._prev_obv = 0.0
        self._price_action = CausalPriceActionTracker()
        self.last_snapshot: Optional[FeatureSnapshot] = None

    @property
    def initialized(self) -> bool:
        return self.count >= self.warmup_bars

    def update_bar(self, bar: Bar) -> FeatureSnapshot:
        """Update directly from a NautilusTrader Bar."""
        return self.update_ohlcv(
            open_=float(bar.open),
            high=float(bar.high),
            low=float(bar.low),
            close=float(bar.close),
            volume=float(bar.volume),
            ts_ns=int(bar.ts_event),
        )

    def update_ohlcv(
        self,
        open_: float,
        high: float,
        low: float,
        close: float,
        volume: float,
        ts_ns: int = 0,
    ) -> FeatureSnapshot:
        """Update all compiled indicators in O(1) from raw OHLCV values."""
        self.count += 1
        typical = (high + low + close) / 3.0

        # Update Nautilus native indicators via update_raw
        self.ema_9.update_raw(close)
        self.ema_21.update_raw(close)
        self.ema_50.update_raw(close)
        self.ema_200.update_raw(close)
        self.hma_20.update_raw(close)
        ts_dt = (
            datetime.fromtimestamp(ts_ns / 1e9, tz=timezone.utc)
            if ts_ns > 0
            else datetime(2025, 1, 1, tzinfo=timezone.utc)
        )
        self.vwap.update_raw(typical, max(volume, 1e-9), ts_dt)

        self.rsi_14.update_raw(close)
        self.macd.update_raw(close)
        if self.macd.initialized:
            self.macd_signal.update_raw(self.macd.value)
        self.stoch.update_raw(high, low, close)
        self.cci_20.update_raw(high, low, close)
        self.roc_10.update_raw(close)

        self.atr_14.update_raw(high, low, close)
        self.bb_20.update_raw(high, low, close)
        self.kc_20.update_raw(high, low, close)
        self.dc_20.update_raw(high, low)
        self.vol_ratio.update_raw(high, low, close)

        self.er_10.update_raw(close)
        self.dm_14.update_raw(high, low)
        self.linreg_20.update_raw(close)
        self.obv.update_raw(open_, close, volume)

        # Returns & rolling z-scores
        prev_close = self._closes[-1] if self._closes else close
        log_ret_1 = math.log(max(close, 1e-12) / max(prev_close, 1e-12)) if self._closes else 0.0
        log_ret_5 = (
            math.log(max(close, 1e-12) / max(self._closes[0], 1e-12))
            if len(self._closes) >= 5
            else 0.0
        )
        self._closes.append(close)

        self._ret_stats.update(log_ret_1)
        self._vol_stats.update(volume)
        obv_delta = self.obv.value - self._prev_obv
        self._prev_obv = self.obv.value
        self._obv_stats.update(obv_delta)

        # Safe reads with warm fallbacks
        ema9 = self.ema_9.value if self.ema_9.has_inputs else close
        ema21 = self.ema_21.value if self.ema_21.has_inputs else close
        ema50 = self.ema_50.value if self.ema_50.has_inputs else close
        ema200 = self.ema_200.value if self.ema_200.has_inputs else close
        hma20 = self.hma_20.value if self.hma_20.initialized else close
        vwap_val = self.vwap.value if self.vwap.initialized else close

        rsi_val = self.rsi_14.value * 100.0 if self.rsi_14.initialized else 50.0
        # Nautilus RSI returns [0, 1] — normalize to standard [0, 100]
        if self.rsi_14.initialized and self.rsi_14.value > 1.5:
            rsi_val = self.rsi_14.value

        macd_val = self.macd.value if self.macd.initialized else 0.0
        macd_sig = self.macd_signal.value if self.macd_signal.initialized else macd_val
        macd_hist = macd_val - macd_sig

        stoch_k = self.stoch.value_k if self.stoch.initialized else 50.0
        stoch_d = self.stoch.value_d if self.stoch.initialized else 50.0
        if self.stoch.initialized and stoch_k <= 1.0 and stoch_d <= 1.0:
            stoch_k *= 100.0
            stoch_d *= 100.0

        cci_val = self.cci_20.value if self.cci_20.initialized else 0.0
        roc_val = self.roc_10.value if self.roc_10.initialized else 0.0

        atr_val = self.atr_14.value if self.atr_14.initialized else max(high - low, close * 0.002)
        atr_pct = atr_val / max(close, 1e-9)

        bb_u = self.bb_20.upper if self.bb_20.initialized else close * 1.02
        bb_m = self.bb_20.middle if self.bb_20.initialized else close
        bb_l = self.bb_20.lower if self.bb_20.initialized else close * 0.98
        bb_span = max(bb_u - bb_l, 1e-9)
        bb_width = bb_span / max(bb_m, 1e-9)
        bb_pos = (close - bb_l) / bb_span

        kc_u = self.kc_20.upper if self.kc_20.initialized else bb_u
        kc_l = self.kc_20.lower if self.kc_20.initialized else bb_l
        squeeze_on = 1.0 if (self.bb_20.initialized and self.kc_20.initialized and bb_u < kc_u and bb_l > kc_l) else 0.0

        dc_u = self.dc_20.upper if self.dc_20.initialized else high
        dc_l = self.dc_20.lower if self.dc_20.initialized else low
        dc_pos = (close - dc_l) / max(dc_u - dc_l, 1e-9)

        # Nautilus reports slow / fast, which falls as volatility rises. Invert it.
        slow_over_fast = self.vol_ratio.value if self.vol_ratio.initialized else 1.0
        vol_ratio_val = 1.0 / slow_over_fast if slow_over_fast > 1e-9 else 1.0
        er_val = self.er_10.value if self.er_10.initialized else 0.0
        dm_pos = self.dm_14.pos if self.dm_14.initialized else 0.0
        dm_neg = self.dm_14.neg if self.dm_14.initialized else 0.0
        dm_spread = (dm_pos - dm_neg) / max(dm_pos + dm_neg, 1e-9)

        lr_slope_pct = (self.linreg_20.slope / max(close, 1e-9)) if self.linreg_20.initialized else 0.0
        lr_r2 = self.linreg_20.R2 if self.linreg_20.initialized else 0.0

        # Bar candlestick microstructure
        bar_range = max(high - low, 1e-9)
        bar_imbalance = (close - open_) / bar_range
        upper_wick = (high - max(open_, close)) / bar_range
        lower_wick = (min(open_, close) - low) / bar_range

        ema_9_21 = (ema9 - ema21) / max(close, 1e-9)
        ema_21_50 = (ema21 - ema50) / max(close, 1e-9)
        price_vs_ema50 = (close - ema50) / max(ema50, 1e-9)
        price_vs_vwap = (close - vwap_val) / max(vwap_val, 1e-9)
        obv_slope = self._obv_stats.zscore(obv_delta) if self._obv_stats.initialized else 0.0

        # Strictly causal Institutional Price Action (SMC / FVG / Squeeze / Volume Profile)
        pa: PriceActionSnapshot = self._price_action.update(
            open_=open_,
            high=high,
            low=low,
            close=close,
            volume=volume,
            atr=atr_val,
            squeeze_on=bool(squeeze_on > 0.5),
            bb_middle=bb_m,
            dc_upper=dc_u,
            dc_lower=dc_l,
        )

        # Market Regime classification (strictly causal, no look-ahead)
        regime = self._classify_regime(
            initialized=self.initialized,
            er=er_val,
            vol_ratio=vol_ratio_val,
            ema9=ema9,
            ema21=ema21,
            ema50=ema50,
        )

        snap = FeatureSnapshot(
            ts_ns=ts_ns,
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=volume,
            initialized=self.initialized,
            regime=regime,
            ema_9=ema9,
            ema_21=ema21,
            ema_50=ema50,
            ema_200=ema200,
            hma_20=hma20,
            vwap=vwap_val,
            rsi_14=rsi_val,
            macd=macd_val,
            macd_signal=macd_sig,
            macd_hist=macd_hist,
            stoch_k=stoch_k,
            stoch_d=stoch_d,
            cci_20=cci_val,
            roc_10=roc_val,
            atr_14=atr_val,
            atr_pct=atr_pct,
            bb_upper=bb_u,
            bb_middle=bb_m,
            bb_lower=bb_l,
            bb_width=bb_width,
            bb_pos=bb_pos,
            kc_upper=kc_u,
            kc_lower=kc_l,
            squeeze_on=squeeze_on,
            dc_upper=dc_u,
            dc_lower=dc_l,
            dc_pos=dc_pos,
            vol_ratio=vol_ratio_val,
            efficiency_ratio=er_val,
            dm_pos=dm_pos,
            dm_neg=dm_neg,
            dm_spread=dm_spread,
            linreg_slope_pct=lr_slope_pct,
            linreg_r2=lr_r2,
            log_return_1=log_ret_1,
            log_return_5=log_ret_5,
            return_zscore_20=self._ret_stats.zscore(log_ret_1),
            volume_zscore_20=self._vol_stats.zscore(volume),
            realized_vol_20=self._ret_stats.std,
            bar_imbalance=bar_imbalance,
            upper_wick_ratio=upper_wick,
            lower_wick_ratio=lower_wick,
            ema_9_21_spread=ema_9_21,
            ema_21_50_spread=ema_21_50,
            price_vs_ema50=price_vs_ema50,
            price_vs_vwap=price_vs_vwap,
            obv_slope=obv_slope,
            smc_trend=pa.smc_trend,
            smc_event=pa.smc_event,
            smc_swing_high=pa.smc_swing_high,
            smc_swing_low=pa.smc_swing_low,
            smc_premium_discount=pa.smc_premium_discount,
            liquidity_sweep=pa.liquidity_sweep,
            fvg_bull_level=pa.fvg_bull_level,
            fvg_bear_level=pa.fvg_bear_level,
            fvg_imbalance_score=pa.fvg_imbalance_score,
            dist_to_fvg_atr=pa.dist_to_fvg_atr,
            squeeze_duration=pa.squeeze_duration,
            squeeze_release=pa.squeeze_release,
            squeeze_momentum=pa.squeeze_momentum,
            vp_poc=pa.vp_poc,
            vp_vah=pa.vp_vah,
            vp_val=pa.vp_val,
            price_vs_poc_atr=pa.price_vs_poc_atr,
            vp_value_area_pos=pa.vp_value_area_pos,
        )
        self.last_snapshot = snap
        return snap

    @staticmethod
    def _classify_regime(
        initialized: bool,
        er: float,
        vol_ratio: float,
        ema9: float,
        ema21: float,
        ema50: float,
    ) -> MarketRegime:
        if not initialized:
            return MarketRegime.WARMUP
        if vol_ratio > HIGH_VOL_RATIO:
            return MarketRegime.HIGH_VOL
        if er >= 0.30:
            if ema9 > ema21 > ema50:
                return MarketRegime.TRENDING_UP
            if ema9 < ema21 < ema50:
                return MarketRegime.TRENDING_DOWN
        return MarketRegime.RANGING

    def batch_transform(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Compute causal feature matrix over an OHLCV DataFrame using the EXACT
        same streaming update path used live. Guarantees zero training-serving skew.
        """
        rows: List[List[float]] = []
        valid_indices: List = []

        # Fresh engine instance to avoid mutating live state
        fresh = StreamingFeatureEngine(warmup_bars=self.warmup_bars)
        idx_values = df.index
        opens = df["open"].to_numpy(dtype=float)
        highs = df["high"].to_numpy(dtype=float)
        lows = df["low"].to_numpy(dtype=float)
        closes = df["close"].to_numpy(dtype=float)
        volumes = df["volume"].to_numpy(dtype=float)

        for i in range(len(df)):
            ts = idx_values[i]
            ts_ns = int(ts.value) if hasattr(ts, "value") else int(i)
            snap = fresh.update_ohlcv(opens[i], highs[i], lows[i], closes[i], volumes[i], ts_ns)
            if snap.initialized:
                rows.append(snap.to_ml_vector())
                valid_indices.append(ts)

        return pd.DataFrame(rows, index=valid_indices, columns=FeatureSnapshot.ml_feature_names())
