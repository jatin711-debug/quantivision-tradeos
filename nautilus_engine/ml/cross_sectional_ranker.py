"""
Institutional Purged Cross-Sectional ML Ranker (LightGBM + XGBoost Ensemble).

Predicts RELATIVE cross-sectional excess returns across a multi-asset basket
(removing market-beta noise that kills single-asset directional classifiers):

1. Per-asset causal features from compiled StreamingFeatureEngine (zero skew)
2. Cross-sectional percentile rank features at timestamp t across the basket
   (strictly causal: uses ONLY timestamp t across active symbols)
3. Target: Forward H-bar return minus cross-sectional median return, clipped &
   z-scored across symbols at timestamp t
4. Strictly Purged & Embargoed Chronological Split across the full panel
   (drops overlapping H + embargo timestamps across ALL symbols before val/test)
5. Evaluates true institutional quant metrics: Spearman Rank IC, ICIR, and
   Top-minus-Bottom decile/tertile spread strictly out-of-sample.
"""

from __future__ import annotations

import logging
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from scipy.stats import spearmanr
from xgboost import XGBRegressor

from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine

logger = logging.getLogger(__name__)

# Subset of key features ranked cross-sectionally across the universe at each timestamp
CROSS_SECTIONAL_RANK_COLS = [
    "mom_60_skip5",
    "mom_20",
    "roc_10",
    "price_vs_ema50",
    "linreg_slope_pct",
    "realized_vol_20",
    "rsi_14_norm",
    "volume_zscore_20",
    "atr_pct",
    "squeeze_momentum",
    "price_vs_poc_atr",
    "smc_premium_discount",
]


@dataclass
class CrossSectionalMLConfig:
    """Configuration for the PurgedCrossSectionalRanker."""

    forward_horizon_bars: int = 10      # Predict relative excess return over next H bars
    embargo_bars: int = 12              # Purge gap >= forward_horizon_bars
    val_fraction: float = 0.20          # Chronological validation tail (by unique timestamps)
    min_train_timestamps: int = 90
    n_estimators: int = 140
    max_depth: int = 4
    learning_rate: float = 0.035
    subsample: float = 0.80
    colsample_bytree: float = 0.75
    reg_alpha: float = 1.5
    reg_lambda: float = 3.0
    lgb_weight: float = 0.55
    xgb_weight: float = 0.45
    random_state: int = 42


@dataclass
class CrossSectionalMLMetrics:
    """Strictly out-of-sample cross-sectional ranking diagnostics."""

    train_rows: int = 0
    val_rows: int = 0
    purged_timestamps: int = 0
    val_mean_rank_ic: float = 0.0       # Mean per-date Spearman rank correlation
    val_icir: float = 0.0               # IC Information Ratio (mean IC / std IC)
    val_top_minus_bottom_bps: float = 0.0
    top_features: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return asdict(self)


def compute_symbol_panel_features(
    symbol: str,
    df: pd.DataFrame,
    warmup_bars: int = 65,
) -> pd.DataFrame:
    """
    Generate strictly causal per-bar features for one symbol using the exact
    StreamingFeatureEngine + medium-term skip-window momentum features.
    """
    engine = StreamingFeatureEngine(warmup_bars=min(55, warmup_bars))
    base_names = FeatureSnapshot.ml_feature_names()

    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    volumes = df["volume"].to_numpy(dtype=float)
    idx_vals = df.index

    rows: List[List[float]] = []
    valid_ts: List = []
    valid_close: List[float] = []

    for i in range(len(df)):
        ts = idx_vals[i]
        ts_ns = int(ts.value) if hasattr(ts, "value") else int(i)
        snap = engine.update_ohlcv(opens[i], highs[i], lows[i], closes[i], volumes[i], ts_ns)
        if snap.initialized and i >= warmup_bars:
            mom_60_skip5 = (closes[i - 5] / max(closes[i - 65], 1e-9)) - 1.0
            mom_20 = (closes[i - 1] / max(closes[i - 21], 1e-9)) - 1.0
            mom_120_skip5 = (
                (closes[i - 5] / max(closes[i - 125], 1e-9)) - 1.0
                if i >= 125
                else mom_60_skip5
            )
            vec = snap.to_ml_vector() + [mom_60_skip5, mom_20, mom_120_skip5]
            rows.append(vec)
            valid_ts.append(ts)
            valid_close.append(closes[i])

    cols = base_names + ["mom_60_skip5", "mom_20", "mom_120_skip5"]
    out = pd.DataFrame(rows, columns=cols)
    out["timestamp"] = valid_ts
    out["symbol"] = symbol.upper()
    out["close"] = valid_close
    return out


def add_cross_sectional_ranks(panel: pd.DataFrame) -> pd.DataFrame:
    """
    Add strictly causal per-timestamp cross-sectional percentile rank features in [0, 1].
    Works identically on historical multi-symbol panels and live single-timestamp dicts.
    """
    out = panel.copy()
    grouped = out.groupby("timestamp", sort=False)
    for col in CROSS_SECTIONAL_RANK_COLS:
        if col in out.columns:
            out[f"cs_rank_{col}"] = grouped[col].rank(pct=True) - 0.5
    return out


class PurgedCrossSectionalRanker:
    """
    Regularized LightGBM + XGBoost cross-sectional excess-return ranker.
    """

    def __init__(self, config: Optional[CrossSectionalMLConfig] = None):
        self.config = config or CrossSectionalMLConfig()
        self.feature_names: List[str] = (
            FeatureSnapshot.ml_feature_names()
            + ["mom_60_skip5", "mom_20", "mom_120_skip5"]
            + [f"cs_rank_{c}" for c in CROSS_SECTIONAL_RANK_COLS]
        )
        self.lgb_model: Optional[LGBMRegressor] = None
        self.xgb_model: Optional[XGBRegressor] = None
        self.metrics: CrossSectionalMLMetrics = CrossSectionalMLMetrics()
        self.is_fitted: bool = False

    def build_panel(
        self,
        data_by_symbol: Dict[str, pd.DataFrame],
        warmup_bars: int = 65,
    ) -> pd.DataFrame:
        """Build full causal multi-asset panel with cross-sectional relative targets."""
        frames: List[pd.DataFrame] = []
        h = self.config.forward_horizon_bars

        for sym, df in data_by_symbol.items():
            if len(df) < warmup_bars + h + 20:
                continue
            f = compute_symbol_panel_features(sym, df, warmup_bars=warmup_bars)
            # Forward H-bar return (strictly NaN for final H bars -> no leakage)
            f["fwd_ret"] = (f["close"].shift(-h) / f["close"]) - 1.0
            frames.append(f)

        if len(frames) < 2:
            raise ValueError("Need at least 2 symbols with sufficient bars to build cross-sectional panel.")

        panel = pd.concat(frames, ignore_index=True)
        panel = panel.sort_values(["timestamp", "symbol"]).reset_index(drop=True)
        panel = add_cross_sectional_ranks(panel)

        # Require at least 2 symbols present at each timestamp
        ts_counts = panel.groupby("timestamp")["symbol"].transform("count")
        panel = panel.loc[ts_counts >= 2].copy()

        # Cross-sectional excess return target (beats universe median at timestamp t)
        med_ret = panel.groupby("timestamp")["fwd_ret"].transform("median")
        std_ret = panel.groupby("timestamp")["fwd_ret"].transform("std").replace(0, np.nan)
        panel["excess_ret"] = panel["fwd_ret"] - med_ret
        panel["target_z"] = (panel["excess_ret"] / std_ret.fillna(0.01)).clip(-3.0, 3.0)

        # Drop rows without valid labels or non-finite features
        feat_finite = np.isfinite(panel[self.feature_names].to_numpy(dtype=float)).all(axis=1)
        panel = panel.loc[panel["target_z"].notna() & feat_finite].reset_index(drop=True)
        return panel

    def fit(self, data_by_symbol: Dict[str, pd.DataFrame], warmup_bars: int = 65) -> CrossSectionalMLMetrics:
        """
        Train cross-sectional ranker with strictly purged & embargoed timestamp splits.
        """
        panel = self.build_panel(data_by_symbol, warmup_bars=warmup_bars)
        unique_ts = np.sort(panel["timestamp"].unique())
        n_ts = len(unique_ts)
        purge_gap = max(self.config.forward_horizon_bars, self.config.embargo_bars)

        if n_ts < self.config.min_train_timestamps + purge_gap + 15:
            raise ValueError(
                f"Insufficient overlapping timestamps for purged panel training: got {n_ts}, "
                f"need >= {self.config.min_train_timestamps + purge_gap + 15}"
            )

        val_ts_count = max(15, int(n_ts * self.config.val_fraction))
        train_end_idx = n_ts - val_ts_count - purge_gap
        val_start_idx = n_ts - val_ts_count

        train_cutoff = unique_ts[train_end_idx - 1]
        val_start_ts = unique_ts[val_start_idx]
        assert train_cutoff < val_start_ts, "Chronological panel split violation!"

        train_df = panel.loc[panel["timestamp"] <= train_cutoff]
        val_df = panel.loc[panel["timestamp"] >= val_start_ts]

        X_train = train_df[self.feature_names]
        y_train = train_df["target_z"].to_numpy(dtype=float)

        self.lgb_model = LGBMRegressor(
            n_estimators=self.config.n_estimators,
            max_depth=self.config.max_depth,
            num_leaves=min(15, 2 ** self.config.max_depth - 1),
            learning_rate=self.config.learning_rate,
            subsample=self.config.subsample,
            colsample_bytree=self.config.colsample_bytree,
            reg_alpha=self.config.reg_alpha,
            reg_lambda=self.config.reg_lambda,
            min_child_samples=25,
            random_state=self.config.random_state,
            verbose=-1,
            n_jobs=1,
        )
        self.lgb_model.fit(X_train, y_train)

        self.xgb_model = XGBRegressor(
            n_estimators=self.config.n_estimators,
            max_depth=self.config.max_depth,
            learning_rate=self.config.learning_rate,
            subsample=self.config.subsample,
            colsample_bytree=self.config.colsample_bytree,
            reg_alpha=self.config.reg_alpha,
            reg_lambda=self.config.reg_lambda,
            min_child_weight=12,
            random_state=self.config.random_state,
            verbosity=0,
            n_jobs=1,
        )
        self.xgb_model.fit(X_train, y_train)
        self.is_fitted = True

        # Strictly Out-Of-Sample Rank IC & Top-Minus-Bottom Spread
        val_preds = self._predict_df(val_df[self.feature_names])
        val_eval = val_df[["timestamp", "symbol", "excess_ret"]].copy()
        val_eval["pred"] = val_preds

        ics: List[float] = []
        spreads_bps: List[float] = []
        for _, grp in val_eval.groupby("timestamp"):
            if len(grp) < 3:
                continue
            rho, _ = spearmanr(grp["pred"], grp["excess_ret"])
            if np.isfinite(rho):
                ics.append(float(rho))
            ordered = grp.sort_values("pred", ascending=False)
            k = max(1, len(ordered) // 3)
            spread = float(ordered.head(k)["excess_ret"].mean() - ordered.tail(k)["excess_ret"].mean())
            spreads_bps.append(spread * 10_000.0)

        mean_ic = float(np.mean(ics)) if ics else 0.0
        std_ic = float(np.std(ics)) if len(ics) > 1 else 0.0
        icir = (mean_ic / std_ic) if std_ic > 1e-9 else 0.0
        mean_spread = float(np.mean(spreads_bps)) if spreads_bps else 0.0

        lgb_imp = self.lgb_model.feature_importances_.astype(float)
        xgb_imp = self.xgb_model.feature_importances_.astype(float)
        lgb_imp /= lgb_imp.sum() + 1e-12
        xgb_imp /= xgb_imp.sum() + 1e-12
        comb = self.config.lgb_weight * lgb_imp + self.config.xgb_weight * xgb_imp
        top_idx = np.argsort(comb)[::-1][:10]
        top_feats = {self.feature_names[i]: round(float(comb[i]), 4) for i in top_idx}

        self.metrics = CrossSectionalMLMetrics(
            train_rows=len(train_df),
            val_rows=len(val_df),
            purged_timestamps=purge_gap,
            val_mean_rank_ic=round(mean_ic, 4),
            val_icir=round(icir, 3),
            val_top_minus_bottom_bps=round(mean_spread, 1),
            top_features=top_feats,
        )
        logger.info(
            "PurgedCrossSectionalRanker OOS: RankIC=%.4f ICIR=%.3f Top-Bot=%.1fbps (train=%d, val=%d, purged=%d)",
            self.metrics.val_mean_rank_ic,
            self.metrics.val_icir,
            self.metrics.val_top_minus_bottom_bps,
            self.metrics.train_rows,
            self.metrics.val_rows,
            self.metrics.purged_timestamps,
        )
        return self.metrics

    def _predict_df(self, X_df: pd.DataFrame) -> np.ndarray:
        if not self.is_fitted or self.lgb_model is None or self.xgb_model is None:
            return np.zeros(len(X_df), dtype=float)
        p_lgb = self.lgb_model.predict(X_df)
        p_xgb = self.xgb_model.predict(X_df)
        w_sum = self.config.lgb_weight + self.config.xgb_weight
        return (self.config.lgb_weight * p_lgb + self.config.xgb_weight * p_xgb) / w_sum

    def predict_universe(
        self,
        snapshots_by_symbol: Dict[str, FeatureSnapshot],
        closes_by_symbol: Dict[str, List[float]],
    ) -> Dict[str, float]:
        """
        Real-time / event-driven cross-sectional ranking across all active symbols
        inside CrossSectionalAlphaStrategy. Returns symbol -> z-scored ML alpha score.
        """
        if not self.is_fitted or len(snapshots_by_symbol) < 2:
            return {sym: 0.0 for sym in snapshots_by_symbol}

        base_names = FeatureSnapshot.ml_feature_names()
        rows: List[List[float]] = []
        syms: List[str] = []

        for sym, snap in snapshots_by_symbol.items():
            if not snap.initialized:
                continue
            closes = closes_by_symbol.get(sym, [])
            if len(closes) >= 65:
                mom_60_skip5 = (closes[-6] / max(closes[-65], 1e-9)) - 1.0
            elif len(closes) >= 20:
                mom_60_skip5 = (closes[-4] / max(closes[0], 1e-9)) - 1.0
            else:
                mom_60_skip5 = 0.0

            mom_20 = (closes[-2] / max(closes[-21], 1e-9)) - 1.0 if len(closes) >= 21 else mom_60_skip5
            mom_120_skip5 = (closes[-6] / max(closes[0], 1e-9)) - 1.0 if len(closes) >= 120 else mom_60_skip5

            vec = snap.to_ml_vector() + [mom_60_skip5, mom_20, mom_120_skip5]
            if all(math.isfinite(v) for v in vec):
                rows.append(vec)
                syms.append(sym)

        if len(syms) < 2:
            return {sym: 0.0 for sym in snapshots_by_symbol}

        df = pd.DataFrame(rows, columns=base_names + ["mom_60_skip5", "mom_20", "mom_120_skip5"])
        df["timestamp"] = 0
        df = add_cross_sectional_ranks(df)

        preds = self._predict_df(df[self.feature_names])
        std = float(np.std(preds))
        mean = float(np.mean(preds))
        z_preds = (preds - mean) / std if std > 1e-9 else np.zeros_like(preds)
        return {sym: float(z) for sym, z in zip(syms, z_preds)}

    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "config": self.config,
                "feature_names": self.feature_names,
                "lgb_model": self.lgb_model,
                "xgb_model": self.xgb_model,
                "metrics": self.metrics,
                "is_fitted": self.is_fitted,
            },
            p,
        )
        return p

    @classmethod
    def load(cls, path: str | Path) -> "PurgedCrossSectionalRanker":
        payload = joblib.load(Path(path))
        obj = cls(config=payload["config"])
        obj.feature_names = payload["feature_names"]
        obj.lgb_model = payload["lgb_model"]
        obj.xgb_model = payload["xgb_model"]
        obj.metrics = payload["metrics"]
        obj.is_fitted = payload["is_fitted"]
        return obj
