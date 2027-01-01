"""
Native NautilusTrader `TradingNode` for Binance Spot and USDT-M Futures.

Runs the same strategy classes as the backtester against Binance Testnet or
mainnet. Mainnet additionally requires TRADING_MODE=live.
"""

from __future__ import annotations

from typing import List

from nautilus_trader.adapters.binance.common.enums import BinanceAccountType, BinanceEnvironment
from nautilus_trader.adapters.binance.config import (
    BinanceDataClientConfig,
    BinanceExecClientConfig,
)
from nautilus_trader.adapters.binance.factories import (
    BinanceLiveDataClientFactory,
    BinanceLiveExecClientFactory,
)
from nautilus_trader.config import (
    InstrumentProviderConfig,
    LiveExecEngineConfig,
    LiveRiskEngineConfig,
    LoggingConfig,
    TradingNodeConfig,
)
from nautilus_trader.live.node import TradingNode
from nautilus_trader.model.identifiers import InstrumentId

from nautilus_engine.config import (
    CRYPTO_FUTURES_COSTS,
    CRYPTO_SPOT_COSTS,
    EngineSettings,
    get_settings,
)
from nautilus_engine.instruments import make_bar_type
from nautilus_engine.strategies.adaptive_regime_strategy import (
    AdaptiveRegimeConfig,
    AdaptiveRegimeStrategy,
)
from nautilus_engine.strategies.base import risk_settings

VENUE = "BINANCE"
# Enough history for EMA-200 to settle before the first live signal
HISTORY_WARMUP_BARS = 300


def binance_instrument_id(symbol: str, futures: bool) -> InstrumentId:
    """Nautilus names Binance perpetuals `BTCUSDT-PERP`. Spot keeps the plain symbol."""
    suffix = "-PERP" if futures else ""
    return InstrumentId.from_str(f"{symbol.upper()}{suffix}.{VENUE}")


def build_node_config(
    instrument_ids: List[InstrumentId],
    settings: EngineSettings,
    *,
    testnet: bool,
    futures: bool,
) -> TradingNodeConfig:
    client = {
        "api_key": settings.binance_api_key,
        "api_secret": settings.binance_api_secret,
        "account_type": BinanceAccountType.USDT_FUTURES if futures else BinanceAccountType.SPOT,
        "environment": BinanceEnvironment.TESTNET if testnet else BinanceEnvironment.LIVE,
        "instrument_provider": InstrumentProviderConfig(load_ids=frozenset(instrument_ids)),
    }
    order_rate = f"{settings.risk.max_orders_per_minute}/00:01:00"
    return TradingNodeConfig(
        trader_id="INSTITUTIONAL-HFT-001",
        logging=LoggingConfig(log_level="INFO"),
        exec_engine=LiveExecEngineConfig(reconciliation=True),
        risk_engine=LiveRiskEngineConfig(
            bypass=False,
            max_order_submit_rate=order_rate,
            max_order_modify_rate=order_rate,
        ),
        data_clients={VENUE: BinanceDataClientConfig(**client)},
        exec_clients={VENUE: BinanceExecClientConfig(**client)},
    )


def build_binance_trading_node(
    symbols: List[str],
    timeframe: str = "15m",
    testnet: bool = True,
    futures: bool = True,
) -> TradingNode:
    """Build a ready-to-run node with one AdaptiveRegimeStrategy per symbol."""
    settings = get_settings()
    if not testnet:
        settings.require_live_mode("Binance mainnet")
    if not (settings.binance_api_key and settings.binance_api_secret):
        raise ValueError("Set BINANCE_API_KEY and BINANCE_API_SECRET to run a Binance trading node")

    instrument_ids = [binance_instrument_id(s, futures) for s in symbols]
    node = TradingNode(config=build_node_config(instrument_ids, settings, testnet=testnet, futures=futures))
    node.add_data_client_factory(VENUE, BinanceLiveDataClientFactory)
    node.add_exec_client_factory(VENUE, BinanceLiveExecClientFactory)

    costs = CRYPTO_FUTURES_COSTS if futures else CRYPTO_SPOT_COSTS
    for instrument_id in instrument_ids:
        node.trader.add_strategy(
            AdaptiveRegimeStrategy(
                config=AdaptiveRegimeConfig(
                    strategy_id=f"AdaptiveRegime-{instrument_id.symbol}",
                    instrument_id=str(instrument_id),
                    bar_type=str(make_bar_type(instrument_id, timeframe=timeframe)),
                    allow_shorting=futures,
                    use_quote_ticks=True,
                    history_warmup_bars=HISTORY_WARMUP_BARS,
                    record_telemetry=False,
                    **risk_settings(settings.risk, costs, maker_entry=True),
                )
            )
        )
    node.build()
    return node
