"""
Daily trading rules with published, fixed parameters.

Each rule takes closing prices (one column per asset, one row per trading day)
and returns the weight to hold after each close: long only, at most 1 in total.
A row depends on that day and earlier ones only, so the last row of a live run
equals the same row of a later backtest.

None of the parameters were tuned here. Change one and the results in
docs/strategy_validation.md no longer describe the rule.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

COIN_DAYS = 365
ETF_DAYS = 252

# Zarattini, Pagani and Barbon (2025), "Catching Crypto Trends"
BREAKOUT_LOOKBACKS = (5, 10, 20, 30, 60, 90, 150, 250, 360)
RESIZE_BAND = 0.20
COIN_VOL_TARGET = 0.25
COIN_VOL_DAYS = 90

# Han, Kang and Ryu, time-series momentum in cryptocurrencies
MOMENTUM_DAYS = 28
MOMENTUM_HOLD_DAYS = 5

# Time-series momentum over 1, 3 and 12 months (after Moskowitz, Ooi and Pedersen, 2012)
ETF_TREND_WINDOWS = (21, 63, 252)
ETF_VOL_TARGET = 0.10
ETF_VOL_DAYS = 60
ETF_TREND_HOLD_DAYS = 21
ETF_TREND_LEVERAGE = 2.0    # Lifts eight partly offsetting positions back to about the target

# Connors, RSI-2
DIP_RSI = 10.0
DIP_TREND_DAYS = 200
DIP_EXIT_DAYS = 5

# Volatility-managed equity
EQUITY_VOL_TARGET = 0.15
EQUITY_VOL_DAYS = 20
EQUITY_RESIZE_BAND = 0.10


def coin_breakout(closes: pd.DataFrame) -> pd.DataFrame:
    """Average of nine channel breakouts per coin, sized by volatility. Coins share capital equally."""
    return closes.apply(_breakout_ensemble) / closes.shape[1]


def coin_momentum(closes: pd.DataFrame) -> pd.DataFrame:
    """Hold a coin while it is above its price of 28 days ago, sized by volatility, phased over 5 days."""
    size = (COIN_VOL_TARGET / _volatility(closes, COIN_VOL_DAYS, COIN_DAYS)).clip(upper=1.0)
    rising = closes > closes.shift(MOMENTUM_DAYS)
    weights = size.where(rising, 0.0).rolling(MOMENTUM_HOLD_DAYS, min_periods=1).mean()
    return weights.fillna(0.0) / closes.shape[1]


def coin_trend(closes: pd.DataFrame) -> pd.DataFrame:
    return 0.5 * (coin_breakout(closes) + coin_momentum(closes))


def etf_trend(closes: pd.DataFrame) -> pd.DataFrame:
    """
    Hold each asset class in proportion to its 1, 3 and 12 month trend.

    Positions follow the average target of the past month, as if a 21st of the
    capital were rebalanced every day. Rebalancing all of it on one day of the
    month is a lottery: the choice of day moved the Sharpe ratio for 2024 to
    2026 between 0.26 and 0.84.
    """
    score = sum(np.sign(closes / closes.shift(days) - 1.0) for days in ETF_TREND_WINDOWS)
    score = (score / len(ETF_TREND_WINDOWS)).clip(lower=0.0)
    size = ETF_VOL_TARGET / _volatility(closes, ETF_VOL_DAYS, ETF_DAYS)
    weights = ETF_TREND_LEVERAGE * score * size / closes.shape[1]
    weights = weights.div(weights.sum(axis=1).clip(lower=1.0), axis=0)
    return weights.rolling(ETF_TREND_HOLD_DAYS, min_periods=1).mean().fillna(0.0)


def dip_buying(closes: pd.DataFrame) -> pd.DataFrame:
    """Buy a sharp two-day drop inside an uptrend, sell on the first close above the 5-day average."""
    return closes.apply(_dip_position) / closes.shape[1]


def volatility_target(closes: pd.DataFrame) -> pd.DataFrame:
    """Hold less when volatility is above target, never more than 100%."""
    target = (EQUITY_VOL_TARGET / _volatility(closes, EQUITY_VOL_DAYS, ETF_DAYS)).clip(upper=1.0)
    return target.apply(_resize_outside_band) / closes.shape[1]


def _volatility(closes: pd.DataFrame, days: int, per_year: int) -> pd.DataFrame:
    return closes.pct_change(fill_method=None).rolling(days).std() * math.sqrt(per_year)


def _breakout_ensemble(close: pd.Series) -> pd.Series:
    size = (COIN_VOL_TARGET / _volatility(close.to_frame(), COIN_VOL_DAYS, COIN_DAYS).iloc[:, 0]).clip(upper=1.0)
    positions = [_breakout(close, lookback, size.to_numpy()) for lookback in BREAKOUT_LOOKBACKS]
    return pd.Series(np.mean(positions, axis=0), index=close.index)


def _breakout(close: pd.Series, lookback: int, size: np.ndarray) -> np.ndarray:
    """Enter at the channel high. Leave at a stop that follows the channel midpoint upwards."""
    channel = close.rolling(lookback)
    high = channel.max().to_numpy()
    middle = (high + channel.min().to_numpy()) / 2.0
    price = close.to_numpy()

    out = np.zeros(len(price))
    held, stop = 0.0, math.nan
    for i in range(len(price)):
        if not (math.isfinite(middle[i]) and math.isfinite(size[i])):
            held = 0.0
            continue
        if held and price[i] <= stop:
            held = 0.0
        elif held:
            stop = max(stop, middle[i])
            if abs(size[i] / held - 1.0) > RESIZE_BAND:
                held = size[i]
        if not held and price[i] == high[i] and price[i] > middle[i]:
            held, stop = size[i], middle[i]
        out[i] = held
    return out


def _dip_position(close: pd.Series) -> pd.Series:
    change = close.diff()
    gain = change.clip(lower=0.0).ewm(alpha=0.5, adjust=False).mean()
    loss = (-change.clip(upper=0.0)).ewm(alpha=0.5, adjust=False).mean()
    rsi = 100.0 - 100.0 / (1.0 + gain / loss.replace(0.0, 1e-12))
    buy = ((rsi < DIP_RSI) & (close > close.rolling(DIP_TREND_DAYS).mean())).to_numpy()
    leave = (close > close.rolling(DIP_EXIT_DAYS).mean()).to_numpy()

    out = np.zeros(len(close))
    held = 0.0
    for i in range(len(out)):
        if held and leave[i]:
            held = 0.0
        elif not held and buy[i]:
            held = 1.0
        out[i] = held
    return pd.Series(out, index=close.index)


def _resize_outside_band(target: pd.Series) -> pd.Series:
    out = np.zeros(len(target))
    held = 0.0
    for i, wanted in enumerate(target.to_numpy()):
        if math.isfinite(wanted) and abs(wanted - held) > EQUITY_RESIZE_BAND * held:
            held = wanted
        out[i] = held
    return pd.Series(out, index=target.index)
