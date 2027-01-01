"""Funding payments on perpetual positions, booked to the simulated account."""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Mapping, Optional

import pandas as pd
from nautilus_trader.backtest.config import SimulationModuleConfig
from nautilus_trader.backtest.modules import SimulationModule
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.objects import Money


class PerpetualFunding(SimulationModule):
    """
    Settles funding on every open position, at the times and rates given.

    A positive rate moves money from longs to shorts, as on a real exchange.
    Payments use the mid price of the simulated book when the settlement is due.
    """

    def __init__(self, rates: Mapping[InstrumentId, pd.Series]):
        super().__init__(SimulationModuleConfig())
        self._schedule = sorted(
            (int(ts.value), instrument_id, float(rate))
            for instrument_id, series in rates.items()
            for ts, rate in series.items()
        )
        self._next = 0
        self._received: Dict[InstrumentId, float] = defaultdict(float)

    def received(self, instrument_id: Optional[InstrumentId] = None) -> float:
        """Net funding received so far. Negative when more was paid than earned."""
        if instrument_id is not None:
            return self._received.get(instrument_id, 0.0)
        return sum(self._received.values())

    def process(self, ts_now: int) -> None:
        while self._next < len(self._schedule) and self._schedule[self._next][0] <= ts_now:
            _, instrument_id, rate = self._schedule[self._next]
            self._next += 1
            self._settle(instrument_id, rate)

    def _settle(self, instrument_id: InstrumentId, rate: float) -> None:
        positions: List = self.exchange.cache.positions_open(instrument_id=instrument_id)
        quantity = sum(position.signed_qty for position in positions)
        if quantity == 0.0:
            return
        price = self.exchange.get_book(instrument_id).midpoint()
        if price is None:
            return
        payment = -quantity * float(price) * rate
        currency = self.exchange.instruments[instrument_id].quote_currency
        self.exchange.adjust_account(Money(payment, currency))
        self._received[instrument_id] += payment

    def log_diagnostics(self, logger) -> None:
        logger.info(f"Net funding received: {self.received():.2f}")

    def reset(self) -> None:
        self._next = 0
        self._received.clear()
