"""
Trades the diversified book on one Alpaca account.

Run it once a day shortly after 00:00 UTC. Coins then trade straight away and
ETF orders wait for the next open, which is what the backtest assumes. Use an
account of its own: positions of another strategy count against the exposure
limit, and both would trade SPY.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, Optional, Tuple

from nautilus_engine.book.data import BookDataError, load_book_prices
from nautilus_engine.book.definition import COINS, SYMBOLS, BookMode, target_weights
from nautilus_engine.book.simulator import NO_TRADE_BAND
from nautilus_engine.config import RiskGuardrailConfig, get_settings
from nautilus_engine.live.alpaca_executor import AlpacaMultiAssetClient
from nautilus_engine.live.broker import BrokerClient
from nautilus_engine.live.planning import RebalanceAborted
from nautilus_engine.live.reconcile import PortfolioReconciler, RebalanceRequest

BROKER_SYMBOLS = {symbol: symbol for symbol in SYMBOLS} | {"BTCUSDT": "BTC/USD", "ETHUSDT": "ETH/USD"}


def book_request(**options: Any) -> RebalanceRequest:
    """A rebalance with the order type and trading band that the backtest assumes."""
    return RebalanceRequest(
        symbols=tuple(BROKER_SYMBOLS.values()), passive_orders=False, min_weight_change=NO_TRADE_BAND, **options,
    )


class BookExecutor(PortfolioReconciler):
    """
    Reconciles an Alpaca account with the book's target weights.

    Drawdown, daily-loss, total exposure and order-rate limits apply as usual.
    The limit per position applies to the coins only. It exists to cap single
    names, while the book's largest positions are SPY and Treasury bills.
    """

    def __init__(
        self,
        mode: BookMode,
        client: Optional[BrokerClient] = None,
        risk: Optional[RiskGuardrailConfig] = None,
        **kwargs: Any,
    ):
        risk = risk or get_settings().risk
        self.mode = mode
        self.coin_limit = risk.max_position_notional_pct
        super().__init__(
            client or AlpacaMultiAssetClient(), risk=replace(risk, max_position_notional_pct=1.0), **kwargs,
        )

    def _target_weights(
        self, request: RebalanceRequest, drawdown: float,
    ) -> Tuple[Dict[str, float], Dict[str, Any]]:
        try:
            prices = load_book_prices(self.catalog, refresh=request.refresh_data, require_current=True)
        except BookDataError as exc:
            raise RebalanceAborted(f"Incomplete market data, no orders sent. {exc}") from exc
        latest = target_weights(prices.closes, self.mode).iloc[-1]
        latest[list(COINS)] = latest[list(COINS)].clip(upper=self.coin_limit)
        last_prices = prices.closes.ffill().iloc[-1]
        return {BROKER_SYMBOLS[s]: round(float(weight), 4) for s, weight in latest.items()}, {
            "book": self.mode.value,
            "decided_on": f"{latest.name:%Y-%m-%d}",
            "missing_symbols": {},
            "latest_prices": {BROKER_SYMBOLS[s]: float(price) for s, price in last_prices.items()},
        }
