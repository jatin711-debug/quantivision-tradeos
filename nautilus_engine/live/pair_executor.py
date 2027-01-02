"""
Trades the crypto pair in a paper account.

Run it once a day shortly after 00:00 UTC, when the day's candles are complete.
The backtest trades at that moment too.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, Optional, Tuple

from nautilus_engine.config import RiskGuardrailConfig, get_settings
from nautilus_engine.crypto_pair import load_pair_market, pair_weights
from nautilus_engine.live.paper_perps import PaperPerpsAccount
from nautilus_engine.live.planning import RebalanceAborted
from nautilus_engine.live.reconcile import PortfolioReconciler, RebalanceRequest

NO_TRADE_BAND = 0.001               # A day's renewal moves a position by about 0.25% of equity
MAX_ORDERS = 200                    # About 50 markets are held, and as many could be replaced
NO_LIMIT = 1.0


class PairExecutor(PortfolioReconciler):
    """
    Reconciles a paper account with the pair's target weights.

    Position and exposure limits apply as usual. The drawdown and daily-loss
    stops don't: no money is at risk, the tested rules have no such stop, and a
    pause would make the record useless for judging them.
    """

    client: PaperPerpsAccount

    def __init__(self, account: PaperPerpsAccount, risk: Optional[RiskGuardrailConfig] = None, **kwargs: Any):
        limits = replace(
            risk or get_settings().risk,
            max_drawdown_pct=NO_LIMIT,
            max_daily_loss_pct=NO_LIMIT,
            max_orders_per_minute=MAX_ORDERS,
        )
        super().__init__(account, risk=limits, **kwargs)

    def rebalance(self) -> Dict[str, Any]:
        """Settle the account, trade it to today's targets and record the day."""
        result = self.reconcile_portfolio(RebalanceRequest(
            symbols=(),             # The rules pick the markets
            passive_orders=False,
            min_weight_change=NO_TRADE_BAND,
            liquidate_unlisted=True,
            dry_run=False,
        ))
        self.client.record_day()
        return result

    def _target_weights(
        self, request: RebalanceRequest, drawdown: float,
    ) -> Tuple[Dict[str, float], Dict[str, Any]]:
        market = load_pair_market(self.client.data, now=self.client.now())
        latest = pair_weights(market).iloc[-1].round(6)     # Opposite positions cancel to exactly zero
        latest = latest[latest != 0.0]
        if latest.empty:
            raise RebalanceAborted("The rules found too few markets to rank. Positions were left as they are")
        return {symbol: float(weight) for symbol, weight in latest.items()}, {
            "decided_on": f"{latest.name:%Y-%m-%d}",
            "missing_symbols": {},
            "latest_prices": {symbol: float(market.closes[symbol].iloc[-1]) for symbol in latest.index},
        }
