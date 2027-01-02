"""The candle format shared by the live feed and the history endpoint."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict


def build_candle_payload(
    o: float,
    h: float,
    l: float,
    c: float,
    v: float,
    ts_ns: int,
    ind: Dict[str, Any],
) -> Dict[str, Any]:
    """One OHLCV bar with its indicators, in the shape the clients draw."""
    ts_sec = int(ts_ns // 1_000_000_000) if ts_ns > 0 else int(datetime.now(timezone.utc).timestamp())
    dt_str = datetime.fromtimestamp(ts_sec, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
    return {
        "time": dt_str,
        "timestamp": ts_sec,
        "open": round(o, 6),
        "high": round(h, 6),
        "low": round(l, 6),
        "close": round(c, 6),
        "volume": round(v, 4),
        "ema_fast": ind["ema_9"],
        "ema_slow": ind["ema_21"],
        "ema_50": ind["ema_50"],
        "ema_200": ind["ema_200"],
        "hma_20": ind["hma_20"],
        "vwap": ind["vwap"],
        "rsi": ind["rsi_14"],
        "macd": ind["macd"],
        "macd_signal": ind["macd_signal"],
        "bb_upper": ind["bb_upper"],
        "bb_middle": ind["bb_middle"],
        "bb_lower": ind["bb_lower"],
        "kc_upper": ind["kc_upper"],
        "kc_lower": ind["kc_lower"],
        "dc_upper": ind["dc_upper"],
        "dc_lower": ind["dc_lower"],
        "atr": ind["atr_14"],
        # Causal price action: SMC, fair value gaps, squeeze and volume profile
        "vp_poc": ind.get("vp_poc", 0.0),
        "vp_vah": ind.get("vp_vah", 0.0),
        "vp_val": ind.get("vp_val", 0.0),
        "smc_swing_high": ind.get("smc_swing_high", 0.0),
        "smc_swing_low": ind.get("smc_swing_low", 0.0),
        "smc_trend": ind.get("smc_trend", 0),
        "smc_event": ind.get("smc_event", 0),
        "liquidity_sweep": ind.get("liquidity_sweep", 0),
        "fvg_bull_level": ind.get("fvg_bull_level", 0.0),
        "fvg_bear_level": ind.get("fvg_bear_level", 0.0),
        "squeeze_on": ind.get("squeeze_on", False),
        "squeeze_momentum": ind.get("squeeze_momentum", 0.0),
        "squeeze_release": ind.get("squeeze_release", 0),
    }
