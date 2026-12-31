"""
Live Target-Weight Portfolio Signal Engine (Exact Backtest-to-Live Parity).

Computes target portfolio weights across a multi-symbol universe using the exact
same StreamingFeatureEngine, Jegadeesh-Titman medium-term skip-window momentum,
optional PurgedCrossSectionalRanker, funding carry tilt, volatility targeting,
and inverse-volatility risk parity used inside NautilusTrader backtests.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from nautilus_engine.config import AssetClassType
from nautilus_engine.data.catalog import MarketDataCatalog
from nautilus_engine.data.crypto_derivatives import (
    align_derivatives_to_ohlcv,
    fetch_funding_history,
)
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.ml.cross_sectional_ranker import (
    CrossSectionalMLConfig,
    PurgedCrossSectionalRanker,
)


def compute_live_target_weights(
    symbols: List[str],
    asset_class: AssetClassType,
    timeframe: str = "1d",
    top_k_long: int = 3,
    bottom_k_short: int = 2,
    allow_shorting: bool = False,
    use_ml: bool = True,
    ml_blend_weight: float = 0.45,
    target_gross_exposure: float = 0.95,
    target_annual_vol: float = 0.14,
    max_single_weight: float = 0.30,
    current_dd_pct: float = 0.0,
    bars: int = 500,
    days: int = 450,
    refresh_data: bool = True,
    allow_synthetic_fallback: bool = False,
    catalog: Optional[MarketDataCatalog] = None,
    use_foundation_models: bool = False,
    foundation_model: str = "chronos3",
    foundation_blend_weight: float = 0.20,
    context_note: str = "",
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """
    Download latest bars, run compiled O(1) indicators + optional Purged ML Ranker
    + optional Chronos-3 / TimesFM foundation-model risk-sizing & alpha blend,
    and return exact target weights plus full institutional diagnostics.
    """
    cat = catalog or MarketDataCatalog()
    data_by_sym: Dict[str, pd.DataFrame] = {}
    deriv_by_sym: Dict[str, Dict[int, Tuple[float, float, float]]] = {}

    for raw_sym in symbols:
        sym = raw_sym.upper()
        try:
            df = cat.load_ohlcv(
                asset_class=asset_class,
                symbol=sym,
                timeframe=timeframe,
                limit=bars,
                days=days,
                refresh=refresh_data,
                allow_synthetic_fallback=allow_synthetic_fallback,
            )
            if len(df) >= 75:
                data_by_sym[sym] = df
                if asset_class == AssetClassType.CRYPTO:
                    fdf = fetch_funding_history(sym, days=120)
                    if not fdf.empty:
                        deriv_by_sym[sym] = align_derivatives_to_ohlcv(df, fdf)
        except Exception:
            continue

    if len(data_by_sym) < 2:
        raise RuntimeError(f"Need >= 2 symbols with data for live rebalance; got {list(data_by_sym.keys())}")

    # Run compiled StreamingFeatureEngine across each symbol
    snaps: Dict[str, FeatureSnapshot] = {}
    closes_map: Dict[str, List[float]] = {}
    latest_prices: Dict[str, float] = {}

    for sym, df in data_by_sym.items():
        eng = StreamingFeatureEngine(warmup_bars=55)
        closes_list: List[float] = []
        last_snap = None
        for ts, row in df.iterrows():
            last_snap = eng.update_ohlcv(
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
                float(row["volume"]),
                int(ts.value),
            )
            closes_list.append(float(row["close"]))
        if last_snap is not None and last_snap.initialized:
            snaps[sym] = last_snap
            closes_map[sym] = closes_list[-130:]
            latest_prices[sym] = last_snap.close

    # Optional Purged ML Cross-Sectional Ranker trained strictly on historical panel
    ml_scores: Dict[str, float] = {}
    ml_diagnostics: Optional[Dict[str, Any]] = None
    if use_ml:
        try:
            ranker = PurgedCrossSectionalRanker(
                config=CrossSectionalMLConfig(
                    forward_horizon_bars=10,
                    embargo_bars=12,
                    min_train_timestamps=60,
                )
            )
            m = ranker.fit(data_by_sym, warmup_bars=65)
            ml_scores = ranker.predict_universe(snaps, closes_map)
            ml_diagnostics = m.to_dict()
        except Exception as exc:
            ml_diagnostics = {"error": str(exc)}

    # Optional GPU Time-Series Foundation Model (Chronos-3 / TimesFM) risk & alpha layer
    fm_scores: Dict[str, Dict[str, float]] = {}
    if use_foundation_models:
        try:
            from nautilus_engine.ml.foundation_models import get_foundation_manager

            fm_scores = get_foundation_manager().score_basket_alpha(
                data_by_symbol=data_by_sym,
                timeframe=timeframe,
                horizon=10,
                model=foundation_model,
                context_note=context_note,
            )
        except Exception as exc:
            fm_scores = {}
            if ml_diagnostics is not None:
                ml_diagnostics["foundation_error"] = str(exc)

    # Institutional Factor Score per symbol (exact parity with CrossSectionalAlphaStrategy)
    raw_ready: List[Tuple[str, FeatureSnapshot, float, float]] = []
    for sym, snap in snaps.items():
        closes = closes_map[sym]
        vol = max(snap.realized_vol_20, 0.004)
        atr_pct = max(snap.atr_pct, 0.004)

        r_60_skip5 = (closes[-6] / max(closes[-65], 1e-9)) - 1.0 if len(closes) >= 65 else 0.0
        r_120_skip5 = (closes[-6] / max(closes[0], 1e-9)) - 1.0 if len(closes) >= 120 else r_60_skip5
        jt_mom = (0.60 * r_60_skip5 + 0.40 * r_120_skip5) / (vol * math.sqrt(60.0))

        ema200_dist = (snap.close - snap.ema_200) / max(snap.ema_200, 1e-9)
        macro_trend = (snap.price_vs_ema50 / atr_pct) * 0.25 + (ema200_dist / atr_pct) * 0.20
        smooth_trend = (snap.linreg_slope_pct / atr_pct) * max(0.05, snap.linreg_r2) * 1.5
        short_rev_guard = -0.35 * max(-2.5, min(2.5, snap.return_zscore_20))

        carry_score = 0.0
        if sym in deriv_by_sym:
            f_ann, f_z, _ = deriv_by_sym[sym].get(snap.ts_ns, (0.0, 0.0, 0.0))
            carry_score = -0.18 * max(-2.5, min(2.5, f_z)) - 0.006 * max(-60.0, min(60.0, f_ann))

        f_score = float(jt_mom + macro_trend + smooth_trend + short_rev_guard + carry_score)
        eff_vol = max(snap.realized_vol_20, snap.atr_pct * 0.5, 0.004)
        if math.isfinite(f_score) and math.isfinite(eff_vol):
            raw_ready.append((sym, snap, f_score, eff_vol))

    # Blend with ML ranker if fitted
    if ml_scores:
        vals = [x[2] for x in raw_ready]
        f_mean = sum(vals) / len(vals)
        f_std = math.sqrt(sum((v - f_mean) ** 2 for v in vals) / len(vals))
        w_ml = max(0.0, min(1.0, ml_blend_weight))
        ready = [
            (
                sym,
                snap,
                (1.0 - w_ml) * ((f_score - f_mean) / f_std if f_std > 1e-9 else 0.0)
                + w_ml * ml_scores.get(sym, 0.0),
                vol,
            )
            for sym, snap, f_score, vol in raw_ready
        ]
    else:
        ready = raw_ready

    # Optional blend with cross-sectionally z-scored Foundation Model risk-adjusted score
    if fm_scores and foundation_blend_weight > 0:
        fm_vals = [fm_scores[x[0]]["risk_adjusted_score"] for x in ready if x[0] in fm_scores]
        if len(fm_vals) >= 2:
            fm_mean = sum(fm_vals) / len(fm_vals)
            fm_std = math.sqrt(sum((v - fm_mean) ** 2 for v in fm_vals) / len(fm_vals))
            w_fm = max(0.0, min(0.5, foundation_blend_weight))
            ready = [
                (
                    sym,
                    snap,
                    (1.0 - w_fm) * score
                    + w_fm * (
                        (fm_scores[sym]["risk_adjusted_score"] - fm_mean) / fm_std
                        if (sym in fm_scores and fm_std > 1e-9)
                        else 0.0
                    ),
                    vol,
                )
                for sym, snap, score, vol in ready
            ]

    # Volatility targeting + graduated drawdown de-risking
    avg_bar_vol = sum(x[3] for x in ready) / len(ready)
    bars_yr = 365.0 if (asset_class == AssetClassType.CRYPTO and timeframe == "1d") else (
        2190.0 if asset_class == AssetClassType.CRYPTO else 252.0
    )
    est_ann_vol = avg_bar_vol * math.sqrt(bars_yr) * 0.72
    vol_scale = min(1.0, target_annual_vol / max(est_ann_vol, 0.05))
    dd_scale = 0.30 if current_dd_pct >= 0.10 else (0.60 if current_dd_pct >= 0.06 else 1.0)
    effective_gross = target_gross_exposure * vol_scale * dd_scale

    bull_count = sum(1 for _, s, _, _ in ready if s.close > s.ema_50)
    breadth = bull_count / len(ready)

    if not allow_shorting:
        long_budget = effective_gross
        short_budget = 0.0
    elif breadth >= 0.55:
        long_budget = effective_gross * 0.85
        short_budget = effective_gross * 0.15
    elif breadth <= 0.35:
        long_budget = effective_gross * 0.20
        short_budget = effective_gross * 0.80
    else:
        long_budget = effective_gross * 0.55
        short_budget = effective_gross * 0.45

    ready.sort(key=lambda x: x[2], reverse=True)
    long_cands = [x for x in ready[:top_k_long] if x[2] > 0.25 and x[1].close > x[1].ema_50]
    selected_longs = {x[0] for x in long_cands}

    short_cands = []
    if short_budget > 0 and bottom_k_short > 0:
        tail = [x for x in reversed(ready) if x[0] not in selected_longs]
        short_cands = [
            x for x in tail[:bottom_k_short]
            if x[2] < -0.35 and x[1].close < x[1].ema_50 and x[1].close < x[1].ema_200
        ]

    weights: Dict[str, float] = {sym: 0.0 for sym in data_by_sym}
    if long_cands:
        ivs = [1.0 / x[3] for x in long_cands]
        s_iv = sum(ivs)
        for (sym, _, _, _), iv in zip(long_cands, ivs):
            fm_scale = fm_scores[sym]["suggested_position_scale"] if sym in fm_scores else 1.0
            weights[sym] = round(min(max_single_weight, long_budget * (iv / s_iv) * fm_scale), 4)

    if short_cands:
        ivs = [1.0 / x[3] for x in short_cands]
        s_iv = sum(ivs)
        for (sym, _, _, _), iv in zip(short_cands, ivs):
            fm_scale = fm_scores[sym]["suggested_position_scale"] if sym in fm_scores else 1.0
            weights[sym] = round(-min(max_single_weight, short_budget * (iv / s_iv) * fm_scale), 4)

    diagnostics = {
        "asset_class": asset_class.value,
        "timeframe": timeframe,
        "breadth": round(breadth, 3),
        "est_ann_vol_pct": round(est_ann_vol * 100.0, 2),
        "vol_scale": round(vol_scale, 3),
        "dd_scale": round(dd_scale, 3),
        "effective_gross_exposure": round(effective_gross, 3),
        "rankings": [
            {
                "symbol": sym,
                "score": round(score, 3),
                "ml_score": round(ml_scores.get(sym, 0.0), 3) if ml_scores else None,
                "fm_score": round(fm_scores[sym]["risk_adjusted_score"], 3) if sym in fm_scores else None,
                "price": round(snap.close, 4),
                "regime": snap.regime.value,
                "target_weight": weights.get(sym, 0.0),
            }
            for sym, snap, score, _ in ready
        ],
        "latest_prices": latest_prices,
        "ml_metrics": ml_diagnostics,
        "foundation_models": fm_scores if fm_scores else None,
    }
    return weights, diagnostics
