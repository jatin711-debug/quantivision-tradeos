"""The signal contract between alpha logic and every execution path."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SignalDecision:
    """Alpha signal emitted on each completed bar."""

    direction: int          # +1 = LONG, -1 = SHORT, 0 = HOLD/NONE
    confidence: float       # [0.0, 1.0]
    stop_atr_mult: float    # Initial stop distance in ATR multiples
    tp_atr_mult: float      # Initial take-profit distance in ATR multiples
    reason: str = ""
    size_scale: float = 1.0 # Optional conviction/volatility multiplier (0..1]
