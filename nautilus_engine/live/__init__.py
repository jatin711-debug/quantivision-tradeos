"""
Everything that runs against live markets.

- `paper`             simulated ledger behind the dashboard, no broker connection
- `node`              native NautilusTrader node for Binance
- `reconcile`         moves a broker account to the strategy's target weights
- `planning`          target weights to orders, pure functions
- `target_weights`    live data to target weights
- `risk_state`        drawdown and daily-loss baselines, kept across restarts
- `broker`            the contract the venue clients implement
- `alpaca_executor`, `binance_executor`   venue clients
- `book_executor`     trades the diversified book on Alpaca
- `paper_perps`       paper account for perpetual futures, with real quotes and funding
- `pair_executor`     trades the crypto pair in that paper account
"""

from nautilus_engine.live.alpaca_executor import AlpacaBrokerClient, AlpacaLiveExecutor
from nautilus_engine.live.binance_executor import BinanceLiveExecutor, BinanceTestnetClient
from nautilus_engine.live.broker import BrokerError, BrokerUnreachable, OrderIntent
from nautilus_engine.live.node import build_binance_trading_node
from nautilus_engine.live.paper import PaperExecutionLedger
from nautilus_engine.live.planning import RebalanceAborted
from nautilus_engine.live.reconcile import LIVE_GATE, PortfolioReconciler, RebalanceRequest
from nautilus_engine.live.risk_state import LiveRiskState

__all__ = [
    "AlpacaBrokerClient",
    "AlpacaLiveExecutor",
    "BinanceLiveExecutor",
    "BinanceTestnetClient",
    "BrokerError",
    "BrokerUnreachable",
    "LIVE_GATE",
    "LiveRiskState",
    "OrderIntent",
    "PaperExecutionLedger",
    "PortfolioReconciler",
    "RebalanceAborted",
    "RebalanceRequest",
    "build_binance_trading_node",
]
