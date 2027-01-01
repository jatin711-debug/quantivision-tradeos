"""
How likely is it that a backtest's Sharpe ratio is more than luck?

Implements the probabilistic and the deflated Sharpe ratio of Bailey and López
de Prado (https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf). The
first corrects for a short, skewed or fat-tailed track record, the second also
for having picked the best of several attempts.
"""

from __future__ import annotations

import math
from statistics import NormalDist
from typing import Sequence

import numpy as np

EULER_GAMMA = 0.5772156649015329
MIN_RETURNS = 20
_NORMAL = NormalDist()


def best_sharpe_by_luck(trials: int, sharpe_std: float) -> float:
    """Highest Sharpe ratio to expect from `trials` independent strategies without any skill."""
    if trials <= 1:
        return 0.0
    return sharpe_std * (
        (1.0 - EULER_GAMMA) * _NORMAL.inv_cdf(1.0 - 1.0 / trials)
        + EULER_GAMMA * _NORMAL.inv_cdf(1.0 - 1.0 / (trials * math.e))
    )


def sharpe_confidence(returns: Sequence[float], trials: int = 1) -> float:
    """
    Probability, from 0 to 1, that the true Sharpe ratio is above zero.

    With `trials` above 1 the bar rises from zero to the best result that many
    skill-less attempts would have produced. 0.95 is the usual pass mark. Count
    every variant you looked at, including the ones you threw away.
    """
    r = np.asarray(returns, dtype=float)
    n = len(r)
    deviation = float(r.std(ddof=1)) if n >= MIN_RETURNS else 0.0
    if deviation < 1e-12:
        return 0.5      # Nothing to judge, so nothing is ruled in or out

    sharpe = float(r.mean()) / deviation
    z = (r - r.mean()) / r.std()
    skew, kurtosis = float((z ** 3).mean()), float((z ** 4).mean())
    spread = math.sqrt(max(1e-12, 1.0 - skew * sharpe + (kurtosis - 1.0) / 4.0 * sharpe ** 2))
    hurdle = best_sharpe_by_luck(trials, sharpe_std=1.0 / math.sqrt(n - 1))
    return _NORMAL.cdf((sharpe - hurdle) * math.sqrt(n - 1) / spread)
