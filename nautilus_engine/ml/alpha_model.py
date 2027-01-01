"""
Institutional Leak-Free ML Alpha Pipeline (Triple-Barrier + Purged Time-Series CV).

Fixes every classic quant ML failure mode:
1. ZERO training-serving skew: computes features via StreamingFeatureEngine
   (the exact same compiled O(1) engine used live inside NautilusTrader).
2. ZERO look-ahead leakage: uses purged & embargoed chronological splits
   (drops overlapping triple-barrier horizon bars at split boundaries).
3. Triple-barrier labeling (Lopez de Prado): aligns ML target with actual
   ATR stop-loss / take-profit execution instead of noisy 1-bar return sign.
4. No silent fillna(0) corruption: drops warmup rows cleanly and preserves
   tree-native missing-value handling.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.metrics import accuracy_score, brier_score_loss, roc_auc_score
from xgboost import XGBClassifier

from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.ml.persistence import load_model, save_model

logger = logging.getLogger(__name__)


@dataclass
class AlphaModelConfig:
    """Configuration for the Purged ML Alpha Ensemble."""

    horizon_bars: int = 12             # Vertical barrier (max holding bars)
    tp_atr_mult: float = 2.0           # Upper barrier: +2.0 * ATR
    sl_atr_mult: float = 1.2           # Lower barrier: -1.2 * ATR
    embargo_bars: int = 16             # Embargo gap after train set (>= horizon)
    val_fraction: float = 0.20         # Chronological validation tail
    min_train_samples: int = 120
    n_estimators: int = 160
    max_depth: int = 4
    learning_rate: float = 0.03
    subsample: float = 0.80
    colsample_bytree: float = 0.80
    reg_alpha: float = 1.0
    reg_lambda: float = 2.0
    lgb_weight: float = 0.55
    xgb_weight: float = 0.45
    random_state: int = 42


@dataclass
class AlphaModelMetrics:
    """
    Metrics on the validation tail held out of training.

    That tail sits inside the data given to `fit`. For performance on a later,
    truly unseen period use `PurgedAlphaEnsemble.score`.
    """

    train_samples: int = 0
    val_samples: int = 0
    purged_samples: int = 0
    val_auc: float = 0.5
    val_accuracy: float = 0.5
    val_brier: float = 0.25
    val_positive_rate: float = 0.5
    avg_win_atr: float = 2.0            # Mean result of winning training labels, in ATR
    avg_loss_atr: float = 1.2           # Mean result of losing training labels, in ATR
    base_rate: float = 0.375            # Share of winning training labels
    top_features: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return asdict(self)


def triple_barrier_outcomes(
    df: pd.DataFrame,
    atr_series: pd.Series,
    horizon_bars: int = 12,
    tp_atr_mult: float = 2.0,
    sl_atr_mult: float = 1.2,
) -> pd.Series:
    """
    Result, in ATR multiples, of buying each close and exiting at the first of:

    - the upper barrier, for +tp_atr_mult
    - the lower barrier, for -sl_atr_mult (assumed first if one bar spans both)
    - the close `horizon_bars` later, for whatever the move was worth

    NaN for the final `horizon_bars` rows, whose future is not known yet.
    """
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    atrs = atr_series.to_numpy(dtype=float)
    n = len(df)

    outcomes = np.full(n, np.nan, dtype=float)
    for i in range(n - horizon_bars):
        entry = closes[i]
        atr = max(atrs[i], entry * 0.001)
        upper = entry + tp_atr_mult * atr
        lower = entry - sl_atr_mult * atr

        outcome = (closes[i + horizon_bars] - entry) / atr
        for j in range(i + 1, i + horizon_bars + 1):
            if lows[j] <= lower:
                outcome = -sl_atr_mult
                break
            if highs[j] >= upper:
                outcome = tp_atr_mult
                break
        outcomes[i] = outcome

    return pd.Series(outcomes, index=df.index, name="outcome_atr")


def create_triple_barrier_labels(
    df: pd.DataFrame,
    atr_series: pd.Series,
    horizon_bars: int = 12,
    tp_atr_mult: float = 2.0,
    sl_atr_mult: float = 1.2,
) -> pd.Series:
    """1 where the triple-barrier outcome is a gain, 0 where it is not, NaN where unknown."""
    outcomes = triple_barrier_outcomes(df, atr_series, horizon_bars, tp_atr_mult, sl_atr_mult)
    return (outcomes > 0).astype(float).where(outcomes.notna()).rename("target")


class PurgedAlphaEnsemble:
    """
    Regularized LightGBM + XGBoost ensemble trained on strictly causal
    StreamingFeatureEngine outputs with purged & embargoed chronological splits.
    """

    def __init__(self, config: Optional[AlphaModelConfig] = None):
        self.config = config or AlphaModelConfig()
        self.feature_names: List[str] = FeatureSnapshot.ml_feature_names()
        self.lgb_model: Optional[LGBMClassifier] = None
        self.xgb_model: Optional[XGBClassifier] = None
        self.metrics: AlphaModelMetrics = AlphaModelMetrics()
        self.is_fitted: bool = False

    def build_dataset(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.Series]:
        """Generate causal features and the triple-barrier outcome, in ATR, of each bar."""
        engine = StreamingFeatureEngine(warmup_bars=55)
        rows: List[List[float]] = []
        atrs: List[float] = []
        valid_idx: List = []

        opens = df["open"].to_numpy(dtype=float)
        highs = df["high"].to_numpy(dtype=float)
        lows = df["low"].to_numpy(dtype=float)
        closes = df["close"].to_numpy(dtype=float)
        volumes = df["volume"].to_numpy(dtype=float)

        for i in range(len(df)):
            ts = df.index[i]
            ts_ns = int(ts.value) if hasattr(ts, "value") else int(i)
            snap = engine.update_ohlcv(opens[i], highs[i], lows[i], closes[i], volumes[i], ts_ns)
            if snap.initialized:
                rows.append(snap.to_ml_vector())
                atrs.append(snap.atr_14)
                valid_idx.append(ts)

        X = pd.DataFrame(rows, index=valid_idx, columns=self.feature_names)
        atr_s = pd.Series(atrs, index=valid_idx)
        aligned_df = df.loc[valid_idx]

        outcomes = triple_barrier_outcomes(
            aligned_df,
            atr_s,
            horizon_bars=self.config.horizon_bars,
            tp_atr_mult=self.config.tp_atr_mult,
            sl_atr_mult=self.config.sl_atr_mult,
        )

        # Drop rows without valid labels or with infinite feature values
        mask = outcomes.notna() & np.isfinite(X.to_numpy()).all(axis=1)
        return X.loc[mask], outcomes.loc[mask]

    def fit(self, df: pd.DataFrame) -> AlphaModelMetrics:
        """
        Train LightGBM + XGBoost using a purged & embargoed chronological split.
        """
        X, outcomes = self.build_dataset(df)
        y = (outcomes > 0).astype(int)
        n = len(X)
        purge_gap = max(self.config.horizon_bars, self.config.embargo_bars)

        if n < self.config.min_train_samples + purge_gap + 30:
            raise ValueError(
                f"Insufficient samples for purged training: got {n}, "
                f"need >= {self.config.min_train_samples + purge_gap + 30}"
            )

        val_size = max(30, int(n * self.config.val_fraction))
        train_end = n - val_size - purge_gap
        val_start = n - val_size

        X_train, y_train = X.iloc[:train_end], y.iloc[:train_end]
        X_val, y_val = X.iloc[val_start:], y.iloc[val_start:]

        # Verify strict chronological separation with purge gap
        assert X_train.index[-1] < X_val.index[0], "Chronological split violation!"

        self.lgb_model = LGBMClassifier(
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

        self.xgb_model = XGBClassifier(
            n_estimators=self.config.n_estimators,
            max_depth=self.config.max_depth,
            learning_rate=self.config.learning_rate,
            subsample=self.config.subsample,
            colsample_bytree=self.config.colsample_bytree,
            reg_alpha=self.config.reg_alpha,
            reg_lambda=self.config.reg_lambda,
            min_child_weight=10,
            eval_metric="logloss",
            random_state=self.config.random_state,
            verbosity=0,
            n_jobs=1,
        )
        self.xgb_model.fit(X_train, y_train)
        self.is_fitted = True

        val_probs = self.predict_proba_matrix(X_val.to_numpy(dtype=float))
        val_preds = (val_probs >= 0.5).astype(int)

        auc = _auc(y_val, val_probs)
        acc = float(accuracy_score(y_val, val_preds))
        brier = float(brier_score_loss(y_val, val_probs))

        # Combine normalized feature importances
        lgb_imp = self.lgb_model.feature_importances_.astype(float)
        xgb_imp = self.xgb_model.feature_importances_.astype(float)
        lgb_imp /= lgb_imp.sum() + 1e-12
        xgb_imp /= xgb_imp.sum() + 1e-12
        comb = self.config.lgb_weight * lgb_imp + self.config.xgb_weight * xgb_imp
        top_idx = np.argsort(comb)[::-1][:10]
        top_feats = {self.feature_names[i]: round(float(comb[i]), 4) for i in top_idx}

        self.metrics = AlphaModelMetrics(
            train_samples=len(X_train),
            val_samples=len(X_val),
            purged_samples=purge_gap,
            val_auc=round(auc, 4),
            val_accuracy=round(acc, 4),
            val_brier=round(brier, 4),
            val_positive_rate=round(float(y_val.mean()), 4),
            **_payoff_profile(outcomes.iloc[:train_end], self.config),
            top_features=top_feats,
        )
        logger.info(
            "PurgedAlphaEnsemble validation: AUC=%.4f Acc=%.4f Brier=%.4f (train=%d, purged=%d, val=%d)",
            self.metrics.val_auc,
            self.metrics.val_accuracy,
            self.metrics.val_brier,
            self.metrics.train_samples,
            self.metrics.purged_samples,
            self.metrics.val_samples,
        )
        return self.metrics

    def predict_proba_matrix(self, X_mat: np.ndarray) -> np.ndarray:
        """Fast batch probability prediction (P(class=1))."""
        if not self.is_fitted or self.lgb_model is None or self.xgb_model is None:
            return np.full(len(X_mat), 0.5, dtype=float)
        X_df = pd.DataFrame(X_mat, columns=self.feature_names)
        p_lgb = self.lgb_model.predict_proba(X_df)[:, 1]
        p_xgb = self.xgb_model.predict_proba(X_df)[:, 1]
        w_sum = self.config.lgb_weight + self.config.xgb_weight
        return (self.config.lgb_weight * p_lgb + self.config.xgb_weight * p_xgb) / w_sum

    def score(self, df: pd.DataFrame, start: pd.Timestamp) -> float:
        """AUC from `start` onwards. Earlier bars only warm up features."""
        X, outcomes = self.build_dataset(df)
        unseen = X.index >= start
        if not unseen.any():
            return 0.5
        probs = self.predict_proba_matrix(X.loc[unseen].to_numpy(dtype=float))
        return round(_auc((outcomes.loc[unseen] > 0).astype(int), probs), 4)

    def predict_snapshot(self, snapshot: FeatureSnapshot) -> Tuple[float, float]:
        """
        Real-time single-bar inference inside a NautilusTrader Strategy.
        Returns (P(long wins), expected move in ATR multiples, signed).
        """
        if not self.is_fitted or not snapshot.initialized:
            return 0.5, 0.0
        vec = np.asarray([snapshot.to_ml_vector()], dtype=float)
        if not np.isfinite(vec).all():
            return 0.5, 0.0
        prob = float(self.predict_proba_matrix(vec)[0])
        return prob, self.expected_move_atr(prob)

    def expected_move_atr(self, prob: float) -> float:
        """
        Convert a win probability into an expected move.

        The barriers are asymmetric, so 50% is not the neutral probability. A
        long that risks 1.2 ATR to make 2.0 breaks even near 38%. Working in
        expected ATR treats longs and shorts alike whatever the barriers are.

        The raw expectation also contains the average drift of the training
        data. Requiring the sign and size to hold relative to that average
        stops an unskilled model from simply inheriting the drift.
        """
        move = self._expectation(prob)
        skill = move - self._expectation(self.metrics.base_rate)
        if move * skill <= 0:
            return 0.0
        return move if abs(move) < abs(skill) else skill

    def _expectation(self, prob: float) -> float:
        return prob * self.metrics.avg_win_atr - (1.0 - prob) * self.metrics.avg_loss_atr

    def save(self, path: str | Path) -> Path:
        return save_model(self, path)

    @classmethod
    def load(cls, path: str | Path) -> "PurgedAlphaEnsemble":
        return load_model(cls, path)


def _auc(labels: pd.Series, probs: np.ndarray) -> float:
    return float(roc_auc_score(labels, probs)) if labels.nunique() > 1 else 0.5


def _payoff_profile(outcomes: pd.Series, config: AlphaModelConfig) -> Dict[str, float]:
    """What winning and losing labels were actually worth, including timeouts."""
    wins, losses = outcomes[outcomes > 0], outcomes[outcomes <= 0]
    return {
        "avg_win_atr": round(float(wins.mean()) if len(wins) else config.tp_atr_mult, 4),
        "avg_loss_atr": round(-float(losses.mean()) if len(losses) else config.sl_atr_mult, 4),
        "base_rate": round(len(wins) / len(outcomes), 4),
    }
