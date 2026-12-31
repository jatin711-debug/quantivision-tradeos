"""
O(1) Order Flow Imbalance (OFI), Microprice & Toxic Flow Tracker.

Implements the exact Cont-Kukanov-Stoikov (2014) top-of-book Order Flow Imbalance:
    e_n = I(P_b >= P_b_prev)*q_b - I(P_b <= P_b_prev)*q_b_prev
        - I(P_a <= P_a_prev)*q_a + I(P_a >= P_a_prev)*q_a_prev

Combined with:
- Stoikov Volume-Weighted Microprice:
    P_micro = (P_ask * Q_bid + P_bid * Q_ask) / (Q_bid + Q_ask)
- Rolling OFI Z-score & Toxic Flow / Adverse-Selection Guard
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Deque, Optional

from nautilus_trader.model.data import QuoteTick


@dataclass(frozen=True)
class MicrostructureState:
    bid: float
    ask: float
    mid: float
    spread_bps: float
    microprice: float
    microprice_skew_bps: float   # (microprice - mid) / mid * 10_000
    ofi_window_sum: float
    ofi_zscore: float
    is_toxic: bool               # True when extreme one-sided flow threatens adverse selection


class OrderFlowImbalanceTracker:
    """
    Zero-allocation O(1) QuoteTick microstructure tracker for NautilusTrader strategies.
    """

    def __init__(self, window: int = 50, toxic_z_threshold: float = 2.5):
        self.window = window
        self.toxic_z_threshold = toxic_z_threshold

        self._prev_bid_px: Optional[float] = None
        self._prev_bid_sz: float = 0.0
        self._prev_ask_px: Optional[float] = None
        self._prev_ask_sz: float = 0.0

        self._ofi_buf: Deque[float] = deque(maxlen=window)
        self._ofi_sum: float = 0.0
        self._ofi_sum_sq: float = 0.0
        self.last_state: Optional[MicrostructureState] = None

    def update_quote(self, tick: QuoteTick) -> MicrostructureState:
        return self.update_raw(
            bid_px=float(tick.bid_price),
            bid_sz=float(tick.bid_size),
            ask_px=float(tick.ask_price),
            ask_sz=float(tick.ask_size),
        )

    def update_raw(
        self,
        bid_px: float,
        bid_sz: float,
        ask_px: float,
        ask_sz: float,
    ) -> MicrostructureState:
        mid = 0.5 * (bid_px + ask_px)
        spread_bps = ((ask_px - bid_px) / max(mid, 1e-12)) * 10_000.0

        tot_sz = bid_sz + ask_sz
        if tot_sz > 1e-12:
            microprice = (ask_px * bid_sz + bid_px * ask_sz) / tot_sz
        else:
            microprice = mid
        micro_skew_bps = ((microprice - mid) / max(mid, 1e-12)) * 10_000.0

        # Exact Cont-Kukanov-Stoikov OFI increment
        e_n = 0.0
        if self._prev_bid_px is not None and self._prev_ask_px is not None:
            bid_delta = (
                (bid_sz if bid_px >= self._prev_bid_px else 0.0)
                - (self._prev_bid_sz if bid_px <= self._prev_bid_px else 0.0)
            )
            ask_delta = (
                (ask_sz if ask_px <= self._prev_ask_px else 0.0)
                - (self._prev_ask_sz if ask_px >= self._prev_ask_px else 0.0)
            )
            e_n = bid_delta - ask_delta

        self._prev_bid_px = bid_px
        self._prev_bid_sz = bid_sz
        self._prev_ask_px = ask_px
        self._prev_ask_sz = ask_sz

        if len(self._ofi_buf) == self.window:
            old = self._ofi_buf[0]
            self._ofi_sum -= old
            self._ofi_sum_sq -= old * old
        self._ofi_buf.append(e_n)
        self._ofi_sum += e_n
        self._ofi_sum_sq += e_n * e_n

        n = len(self._ofi_buf)
        if n >= 5:
            mean = self._ofi_sum / n
            var = max(0.0, (self._ofi_sum_sq / n) - mean * mean)
            std = math.sqrt(var)
            ofi_z = (e_n - mean) / std if std > 1e-12 else 0.0
        else:
            ofi_z = 0.0

        state = MicrostructureState(
            bid=bid_px,
            ask=ask_px,
            mid=mid,
            spread_bps=spread_bps,
            microprice=microprice,
            microprice_skew_bps=micro_skew_bps,
            ofi_window_sum=self._ofi_sum,
            ofi_zscore=ofi_z,
            is_toxic=abs(ofi_z) >= self.toxic_z_threshold,
        )
        self.last_state = state
        return state
