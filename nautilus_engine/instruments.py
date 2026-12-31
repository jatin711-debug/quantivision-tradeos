"""
Canonical NautilusTrader Instrument & BarType Factories.

Creates properly specified CurrencyPair (Crypto) and Equity (US Stocks)
instruments with accurate tick sizes, lot sizes, quote currencies, and
maker/taker fee schedules so backtest and live execution match 1:1.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Dict, Tuple

from nautilus_trader.model.currencies import USD, USDT
from nautilus_trader.model.data import BarSpecification, BarType
from nautilus_trader.model.enums import AggregationSource, BarAggregation, PriceType
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CurrencyPair, Equity, Instrument
from nautilus_trader.model.objects import Currency, Price, Quantity

from nautilus_engine.config import (
    AssetClassType,
    CRYPTO_FUTURES_COSTS,
    CRYPTO_SPOT_COSTS,
    ExecutionCostProfile,
    US_EQUITIES_COSTS,
)

# Precision metadata for common crypto pairs (price_precision, size_precision)
CRYPTO_SPECS: Dict[str, Tuple[int, int, str]] = {
    "BTCUSDT": (2, 5, "BTC"),
    "ETHUSDT": (2, 4, "ETH"),
    "SOLUSDT": (2, 2, "SOL"),
    "BNBUSDT": (2, 3, "BNB"),
    "XRPUSDT": (4, 1, "XRP"),
    "DOGEUSDT": (5, 0, "DOGE"),
    "AVAXUSDT": (2, 2, "AVAX"),
    "ADAUSDT": (4, 1, "ADA"),
    "LINKUSDT": (3, 2, "LINK"),
    "SUIUSDT": (4, 1, "SUI"),
}

TIMEFRAME_MAP: Dict[str, Tuple[int, BarAggregation]] = {
    "1s": (1, BarAggregation.SECOND),
    "5s": (5, BarAggregation.SECOND),
    "15s": (15, BarAggregation.SECOND),
    "1m": (1, BarAggregation.MINUTE),
    "3m": (3, BarAggregation.MINUTE),
    "5m": (5, BarAggregation.MINUTE),
    "15m": (15, BarAggregation.MINUTE),
    "30m": (30, BarAggregation.MINUTE),
    "1h": (1, BarAggregation.HOUR),
    "4h": (4, BarAggregation.HOUR),
    "1d": (1, BarAggregation.DAY),
}


def make_crypto_instrument(
    symbol: str = "BTCUSDT",
    venue_name: str = "BINANCE",
    cost_profile: ExecutionCostProfile | None = None,
    use_futures_fees: bool = True,
) -> CurrencyPair:
    """Build a canonical Nautilus CurrencyPair instrument."""
    sym_upper = symbol.upper().replace("-", "").replace("/", "")
    price_prec, size_prec, base_code = CRYPTO_SPECS.get(
        sym_upper,
        (2, 4, sym_upper.replace("USDT", "") or "BTC"),
    )
    profile = cost_profile or (CRYPTO_FUTURES_COSTS if use_futures_fees else CRYPTO_SPOT_COSTS)

    base_ccy = Currency.from_str(base_code)
    quote_ccy = USDT

    price_inc = f"{10 ** (-price_prec):.{price_prec}f}" if price_prec > 0 else "1"
    size_inc = f"{10 ** (-size_prec):.{size_prec}f}" if size_prec > 0 else "1"
    min_qty = size_inc

    return CurrencyPair(
        instrument_id=InstrumentId(Symbol(sym_upper), Venue(venue_name)),
        raw_symbol=Symbol(sym_upper),
        base_currency=base_ccy,
        quote_currency=quote_ccy,
        price_precision=price_prec,
        size_precision=size_prec,
        price_increment=Price.from_str(price_inc),
        size_increment=Quantity.from_str(size_inc),
        lot_size=None,
        max_quantity=Quantity.from_str("1000000"),
        min_quantity=Quantity.from_str(min_qty),
        max_notional=None,
        min_notional=None,
        max_price=Price.from_str("10000000.00" if price_prec == 2 else "1000000"),
        min_price=Price.from_str(price_inc),
        margin_init=Decimal("0.05"),
        margin_maint=Decimal("0.025"),
        maker_fee=Decimal(str(profile.maker_fee)),
        taker_fee=Decimal(str(profile.taker_fee)),
        ts_event=0,
        ts_init=0,
    )


def make_equity_instrument(
    symbol: str = "AAPL",
    venue_name: str = "XNAS",
    cost_profile: ExecutionCostProfile | None = None,
) -> Equity:
    """Build a canonical Nautilus US Equity instrument."""
    sym_upper = symbol.upper()
    profile = cost_profile or US_EQUITIES_COSTS

    return Equity(
        instrument_id=InstrumentId(Symbol(sym_upper), Venue(venue_name)),
        raw_symbol=Symbol(sym_upper),
        currency=USD,
        price_precision=2,
        price_increment=Price.from_str("0.01"),
        lot_size=Quantity.from_int(1),  # Allow odd-lot 1-share institutional/retail sizing
        isin=None,
        margin_init=Decimal("0.25"),
        margin_maint=Decimal("0.25"),
        maker_fee=Decimal(str(profile.maker_fee)),
        taker_fee=Decimal(str(profile.taker_fee)),
        ts_event=0,
        ts_init=0,
    )


def make_instrument(
    symbol: str,
    asset_class: AssetClassType,
    venue_name: str | None = None,
    cost_profile: ExecutionCostProfile | None = None,
    use_futures_fees: bool = True,
) -> Instrument:
    """Dispatch factory for Crypto or US Equity instruments."""
    if asset_class == AssetClassType.CRYPTO:
        return make_crypto_instrument(
            symbol=symbol,
            venue_name=venue_name or "BINANCE",
            cost_profile=cost_profile,
            use_futures_fees=use_futures_fees,
        )
    return make_equity_instrument(
        symbol=symbol,
        venue_name=venue_name or "XNAS",
        cost_profile=cost_profile,
    )


def make_bar_type(
    instrument_id: InstrumentId,
    timeframe: str = "15m",
    price_type: PriceType = PriceType.LAST,
    aggregation_source: AggregationSource = AggregationSource.EXTERNAL,
) -> BarType:
    """Create a canonical Nautilus BarType from a short timeframe string ('1m', '15m', '1h', '1d')."""
    tf = timeframe.lower()
    if tf not in TIMEFRAME_MAP:
        raise ValueError(f"Unsupported timeframe '{timeframe}'. Choose from {list(TIMEFRAME_MAP)}")
    step, agg = TIMEFRAME_MAP[tf]
    spec = BarSpecification(step=step, aggregation=agg, price_type=price_type)
    return BarType(
        instrument_id=instrument_id,
        bar_spec=spec,
        aggregation_source=aggregation_source,
    )
