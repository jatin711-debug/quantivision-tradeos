"""
Cross-sectional factor scoring and risk-parity allocation.

One implementation for the portfolio backtest and the live rebalancers. Both
hand in the same inputs (feature snapshots, closing prices, funding) and get
back the same weights, so "backtest-to-live parity" is a property of the code.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from nautilus_engine.config import AssetClassType, RiskGuardrailConfig
from nautilus_engine.features.streaming import FeatureSnapshot
from nautilus_engine.timeframes import bars_per_year

FundingPoint = Tuple[float, float, float]   # (annualised %, z-score, premium bps)

# Closes needed to measure the longest momentum window, including the current bar.
CLOSE_WINDOW = 126
MIN_PARTIAL_WINDOW = 25

MIN_BAR_VOL = 0.004
DIVERSIFICATION_FACTOR = 0.72
MIN_LONG_SCORE = 0.25
MAX_SHORT_SCORE = -0.35


@dataclass(frozen=True)
class Momentum:
    """Medium-term returns that skip the most recent week to avoid reversal."""

    mom_60_skip5: float
    mom_20: float
    mom_120_skip5: float

    def as_features(self) -> List[float]:
        return [self.mom_60_skip5, self.mom_20, self.mom_120_skip5]


MOMENTUM_FEATURES = ["mom_60_skip5", "mom_20", "mom_120_skip5"]


def momentum(closes: Sequence[float]) -> Momentum:
    """
    Momentum as of the last close in `closes`.

    The ML ranker's training panel, its live predictions and the factor score
    all call this, which is what keeps training and serving identical.
    """
    def window_return(newest: int, oldest: int) -> float:
        return closes[-1 - newest] / max(closes[-1 - oldest], 1e-9) - 1.0

    n = len(closes)
    if n > 65:
        mom_60 = window_return(5, 65)
    elif n >= MIN_PARTIAL_WINDOW:
        mom_60 = window_return(5, n - 1)
    else:
        mom_60 = 0.0
    return Momentum(
        mom_60_skip5=mom_60,
        mom_20=window_return(1, 21) if n > 21 else mom_60,
        mom_120_skip5=window_return(5, 125) if n > 125 else mom_60,
    )


@dataclass(frozen=True)
class AllocationConfig:
    """Selection, exposure and de-risking parameters."""

    bars_per_year: float
    top_k_long: int = 3
    bottom_k_short: int = 2
    allow_shorting: bool = True
    target_gross_exposure: float = 0.95
    target_annual_vol: float = 0.14
    max_single_weight: float = 0.30
    ml_blend_weight: float = 0.45
    foundation_blend_weight: float = 0.20
    derisk_dd_level_1: float = 0.03     # Cut to 60% exposure
    derisk_dd_level_2: float = 0.05     # Cut to 30% exposure

    @classmethod
    def from_risk(
        cls, risk: RiskGuardrailConfig, asset_class: AssetClassType, timeframe: str, **overrides
    ) -> "AllocationConfig":
        """Derive exposure limits from the account's guardrails so every path obeys them."""
        return cls(
            bars_per_year=bars_per_year(asset_class, timeframe),
            target_gross_exposure=min(cls.target_gross_exposure, risk.max_total_exposure_pct),
            max_single_weight=min(cls.max_single_weight, risk.max_position_notional_pct),
            # De-risk at 30% and 50% of the drawdown that trips the kill switch.
            derisk_dd_level_1=0.30 * risk.max_drawdown_pct,
            derisk_dd_level_2=0.50 * risk.max_drawdown_pct,
            **overrides,
        )


@dataclass(frozen=True)
class FoundationScore:
    """Optional overlay from a time-series foundation model."""

    risk_adjusted_score: float
    position_scale: float


@dataclass(frozen=True)
class Candidate:
    symbol: str
    snapshot: FeatureSnapshot
    score: float
    volatility: float


@dataclass(frozen=True)
class Allocation:
    weights: Dict[str, float]
    ranking: List[Candidate] = field(default_factory=list)
    breadth: float = 0.0
    est_annual_vol: float = 0.0
    vol_scale: float = 1.0
    dd_scale: float = 1.0
    gross_exposure: float = 0.0     # Budget before per-position caps, so the weights may use less


def factor_score(
    snapshot: FeatureSnapshot,
    closes: Sequence[float],
    funding: Optional[FundingPoint] = None,
) -> float:
    """Momentum, structural trend, trend quality, reversal guard and funding carry."""
    vol = max(snapshot.realized_vol_20, MIN_BAR_VOL)
    atr_pct = max(snapshot.atr_pct, MIN_BAR_VOL)
    mom = momentum(closes)

    risk_adjusted_momentum = (0.60 * mom.mom_60_skip5 + 0.40 * mom.mom_120_skip5) / (vol * math.sqrt(60.0))
    ema_200_distance = (snapshot.close - snapshot.ema_200) / max(snapshot.ema_200, 1e-9)
    macro_trend = (snapshot.price_vs_ema50 / atr_pct) * 0.25 + (ema_200_distance / atr_pct) * 0.20
    trend_quality = (snapshot.linreg_slope_pct / atr_pct) * max(0.05, snapshot.linreg_r2) * 1.5
    reversal_guard = -0.35 * _clip(snapshot.return_zscore_20, 2.5)

    carry = 0.0
    if funding is not None:
        funding_ann, funding_z, _ = funding
        carry = -0.18 * _clip(funding_z, 2.5) - 0.006 * _clip(funding_ann, 60.0)

    return risk_adjusted_momentum + macro_trend + trend_quality + reversal_guard + carry


def drawdown_scale(drawdown: float, cfg: AllocationConfig) -> float:
    """Cut exposure in steps while losses build, before the kill switch is reached."""
    if drawdown >= cfg.derisk_dd_level_2:
        return 0.30
    if drawdown >= cfg.derisk_dd_level_1:
        return 0.60
    return 1.0


def allocate(
    snapshots: Mapping[str, FeatureSnapshot],
    closes: Mapping[str, Sequence[float]],
    cfg: AllocationConfig,
    *,
    drawdown: float = 0.0,
    funding: Optional[Mapping[str, FundingPoint]] = None,
    ml_scores: Optional[Mapping[str, float]] = None,
    foundation_scores: Optional[Mapping[str, FoundationScore]] = None,
) -> Optional[Allocation]:
    """
    Rank the universe and return a target weight for every symbol in `snapshots`.

    Returns None when fewer than two symbols can be ranked. Callers must then
    leave positions alone rather than read it as "go flat".
    """
    funding = funding or {}
    candidates = _score_universe(snapshots, closes, funding)
    if len(candidates) < 2:
        return None
    if ml_scores:
        candidates = _blend(_zscored(candidates), ml_scores, cfg.ml_blend_weight)
    if foundation_scores:
        candidates = _blend_foundation(candidates, foundation_scores, cfg.foundation_blend_weight)
    ranking = sorted(candidates, key=lambda c: c.score, reverse=True)

    avg_bar_vol = sum(c.volatility for c in ranking) / len(ranking)
    est_annual_vol = avg_bar_vol * math.sqrt(cfg.bars_per_year) * DIVERSIFICATION_FACTOR
    vol_scale = min(1.0, cfg.target_annual_vol / max(est_annual_vol, 0.05))
    dd_scale = drawdown_scale(drawdown, cfg)
    gross = cfg.target_gross_exposure * vol_scale * dd_scale

    breadth = sum(c.snapshot.close > c.snapshot.ema_50 for c in ranking) / len(ranking)
    long_budget, short_budget = _split_budget(gross, breadth, cfg.allow_shorting)
    longs = [
        c for c in ranking[: cfg.top_k_long]
        if c.score > MIN_LONG_SCORE and c.snapshot.close > c.snapshot.ema_50
    ]
    shorts = _select_shorts(ranking, {c.symbol for c in longs}, cfg) if short_budget > 0 else []

    weights = {symbol: 0.0 for symbol in snapshots}
    for side, picks, budget in ((1.0, longs, long_budget), (-1.0, shorts, short_budget)):
        for symbol, weight in _risk_parity(picks, budget, cfg.max_single_weight, foundation_scores).items():
            weights[symbol] = side * weight

    return Allocation(
        weights=weights,
        ranking=ranking,
        breadth=breadth,
        est_annual_vol=est_annual_vol,
        vol_scale=vol_scale,
        dd_scale=dd_scale,
        gross_exposure=gross,
    )


def _clip(value: float, limit: float) -> float:
    return max(-limit, min(limit, value))


def _score_universe(
    snapshots: Mapping[str, FeatureSnapshot],
    closes: Mapping[str, Sequence[float]],
    funding: Mapping[str, FundingPoint],
) -> List[Candidate]:
    candidates = []
    for symbol, snapshot in snapshots.items():
        if not snapshot.initialized:
            continue
        score = factor_score(snapshot, closes[symbol], funding.get(symbol))
        volatility = max(snapshot.realized_vol_20, snapshot.atr_pct * 0.5, MIN_BAR_VOL)
        if math.isfinite(score) and math.isfinite(volatility):
            candidates.append(Candidate(symbol, snapshot, score, volatility))
    return candidates


def _zscores(values: Sequence[float]) -> List[float]:
    mean = sum(values) / len(values)
    std = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
    return [(v - mean) / std if std > 1e-9 else 0.0 for v in values]


def _zscored(candidates: List[Candidate]) -> List[Candidate]:
    scores = _zscores([c.score for c in candidates])
    return [replace(c, score=z) for c, z in zip(candidates, scores)]


def _blend(candidates: List[Candidate], overlay: Mapping[str, float], weight: float) -> List[Candidate]:
    w = max(0.0, min(1.0, weight))
    return [replace(c, score=(1.0 - w) * c.score + w * overlay.get(c.symbol, 0.0)) for c in candidates]


def _blend_foundation(
    candidates: List[Candidate],
    scores: Mapping[str, FoundationScore],
    weight: float,
) -> List[Candidate]:
    covered = [c.symbol for c in candidates if c.symbol in scores]
    if weight <= 0 or len(covered) < 2:
        return candidates
    overlay = dict(zip(covered, _zscores([scores[s].risk_adjusted_score for s in covered])))
    return _blend(candidates, overlay, min(0.5, weight))


def _split_budget(gross: float, breadth: float, allow_shorting: bool) -> Tuple[float, float]:
    """Tilt net exposure with market breadth."""
    if not allow_shorting:
        return gross, 0.0
    if breadth >= 0.55:
        long_share = 0.85
    elif breadth <= 0.35:
        long_share = 0.20
    else:
        long_share = 0.55
    return gross * long_share, gross * (1.0 - long_share)


def _select_shorts(ranking: List[Candidate], longs: set, cfg: AllocationConfig) -> List[Candidate]:
    """Only short names in an established downtrend."""
    tail = [c for c in reversed(ranking) if c.symbol not in longs][: cfg.bottom_k_short]
    return [
        c for c in tail
        if c.score < MAX_SHORT_SCORE
        and c.snapshot.close < c.snapshot.ema_50
        and c.snapshot.close < c.snapshot.ema_200
    ]


def _risk_parity(
    picks: List[Candidate],
    budget: float,
    max_weight: float,
    foundation_scores: Optional[Mapping[str, FoundationScore]],
) -> Dict[str, float]:
    """Split a budget in inverse proportion to volatility."""
    inverse_vol = {c.symbol: 1.0 / c.volatility for c in picks}
    total = sum(inverse_vol.values())
    weights = {}
    for symbol, share in inverse_vol.items():
        overlay = (foundation_scores or {}).get(symbol)
        scale = overlay.position_scale if overlay else 1.0
        weights[symbol] = min(max_weight, budget * share / total * scale)
    return weights
