"""
Assembles a NautilusTrader BacktestEngine: venue, instruments and market data.

Event order around a bar boundary, which decides where orders fill:

1. close quote, so strategies see a current touch
2. bar, which matches resting orders and runs the strategy
3. open quote of the next bar, after the venue latency

A market order sent on a bar's close therefore trades at the next bar's open,
half a spread away from it.

Funding is settled on perpetual futures only: crypto backtests that pay futures
fees. Spot and equity positions have none.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Mapping, Optional

import pandas as pd
from nautilus_trader.backtest.config import BacktestEngineConfig
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.models import FillModel, LatencyModel, MakerTakerFeeModel
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD, USDT
from nautilus_trader.model.data import BarType
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.objects import Money

from nautilus_engine.backtest.funding import PerpetualFunding
from nautilus_engine.config import AssetClassType, BacktestSettings, ExecutionCostProfile
from nautilus_engine.data.catalog import ohlcv_to_nautilus_bars, ohlcv_to_quote_ticks
from nautilus_engine.instruments import make_instrument

VENUES = {AssetClassType.CRYPTO: "BINANCE", AssetClassType.EQUITIES: "XNAS"}

# Gap between an order reaching the venue and the quote it fills against
OPEN_QUOTE_MARGIN_NS = 10_000_000
FILL_MODEL_SEED = 42


@dataclass(frozen=True)
class BacktestSetup:
    engine: BacktestEngine
    costs: ExecutionCostProfile
    instruments: Dict[str, Instrument]
    bar_types: Dict[str, BarType]
    funding: Optional[PerpetualFunding] = None      # None: this market has no funding

    def funding_received(self, symbol: Optional[str] = None) -> float:
        if self.funding is None:
            return 0.0
        return self.funding.received(self.instruments[symbol].id if symbol else None)


def build_backtest(
    settings: BacktestSettings,
    frames: Mapping[str, pd.DataFrame],
    asset_class: AssetClassType,
    timeframe: str,
    funding: Optional[Mapping[str, pd.DataFrame]] = None,
) -> BacktestSetup:
    """
    Create an engine loaded with every symbol in `frames` on one margin account.

    `funding` holds the history from `fetch_funding_history` per symbol.
    """
    costs = settings.resolved_cost_profile(asset_class)
    venue = VENUES[asset_class]
    instruments: Dict[str, Instrument] = {
        symbol: make_instrument(
            symbol=symbol,
            asset_class=asset_class,
            venue_name=venue,
            cost_profile=costs,
            use_futures_fees=settings.use_futures_fees,
        )
        for symbol in frames
    }
    settlements = None
    if settings.trades_perpetuals(asset_class):
        settlements = PerpetualFunding({
            instruments[symbol].id: history["funding_rate_8h"]
            for symbol, history in (funding or {}).items()
            if symbol in instruments and not history.empty
        })
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(log_level="ERROR")))
    engine.add_venue(
        venue=Venue(venue),
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        starting_balances=[
            Money(settings.initial_capital, USDT if asset_class == AssetClassType.CRYPTO else USD)
        ],
        fill_model=FillModel(
            prob_fill_on_limit=costs.fill_limit_prob,
            prob_slippage=costs.slippage_prob,
            random_seed=FILL_MODEL_SEED,
        ),
        fee_model=MakerTakerFeeModel(),
        latency_model=LatencyModel(
            base_latency_nanos=costs.base_latency_nanos,
            insert_latency_nanos=costs.insert_latency_nanos,
            cancel_latency_nanos=costs.cancel_latency_nanos,
        ),
        bar_execution=True,
        bar_adaptive_high_low_ordering=True,
        trade_execution=True,
        modules=[settlements] if settlements else None,
    )

    bar_types: Dict[str, BarType] = {}
    for symbol, frame in frames.items():
        instrument = instruments[symbol]
        engine.add_instrument(instrument)
        bar_type, bars = ohlcv_to_nautilus_bars(frame, instrument, timeframe=timeframe)
        quotes = ohlcv_to_quote_ticks(
            frame,
            instrument,
            timeframe=timeframe,
            half_spread_bps=costs.half_spread_bps,
            open_delay_ns=costs.order_arrival_nanos + OPEN_QUOTE_MARGIN_NS,
        )
        engine.add_data(bars)
        engine.add_data(quotes)
        bar_types[symbol] = bar_type
    return BacktestSetup(engine, costs, instruments, bar_types, settlements)
