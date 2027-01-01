"""
Moves a broker account to the strategy's target weights.

One reconciler serves every broker. A live run sends orders only after every
check has passed: credentials, TRADING_MODE, drawdown and daily-loss limits,
complete and current market data, and confirmed cancellation of old orders.
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional, Tuple

from nautilus_engine.config import RiskGuardrailConfig, get_settings
from nautilus_engine.data.catalog import MarketDataCatalog
from nautilus_engine.live.broker import (
    BrokerClient,
    BrokerError,
    BrokerUnreachable,
    Holding,
    OrderIntent,
)
from nautilus_engine.live.planning import PlanOptions, RebalanceAborted, cap_targets, plan_orders
from nautilus_engine.live.risk_state import LiveRiskState
from nautilus_engine.live.target_weights import compute_live_target_weights, load_live_universe
from nautilus_engine.trading.allocation import AllocationConfig
from nautilus_engine.trading.risk import BreachKind, EquityMonitor

logger = logging.getLogger(__name__)

STOPPED_BY_FLATTEN = "Stopped by an emergency flatten"
FAILED_STATUSES = frozenset({"REJECTED", "UNKNOWN", "SKIPPED"})


@dataclass(frozen=True)
class RebalanceRequest:
    symbols: Tuple[str, ...]
    timeframe: str = "1d"
    top_k_long: int = 3
    bottom_k_short: int = 0
    allow_shorting: bool = False
    use_ml: bool = True
    passive_orders: bool = True          # Rest at the touch instead of crossing the spread
    min_weight_change: float = 0.04
    dry_run: bool = True
    simulated_equity: float = 100_000.0  # Account size assumed by dry runs
    refresh_data: bool = True
    allow_synthetic: bool = False        # Dry runs only
    liquidate_unlisted: bool = False     # Also close holdings outside `symbols`


class RebalanceGate:
    """
    Serialises live order flow within this process.

    Only one rebalance runs at a time. An emergency flatten stops it before its
    next order and keeps new ones from starting until the flatten is done.
    """

    IN_FLIGHT_ORDER_WAIT = 3.0      # Seconds a flatten waits for an order being sent

    def __init__(self) -> None:
        self._rebalance_lock = threading.Lock()
        self._order_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._active_flattens = 0
        self._flatten_count = 0

    @contextmanager
    def rebalance(self) -> Iterator["RebalanceTicket"]:
        ticket = RebalanceTicket(self, self._flatten_count)
        if self._active_flattens:
            raise RebalanceAborted("An emergency flatten is running")
        if not self._rebalance_lock.acquire(blocking=False):
            raise RebalanceAborted("Another live rebalance is still running")
        try:
            yield ticket
        finally:
            self._rebalance_lock.release()

    @contextmanager
    def flatten(self) -> Iterator[None]:
        with self._state_lock:
            self._active_flattens += 1
            self._flatten_count += 1
        # An order already on its way must reach the broker before we cancel orders
        if self._order_lock.acquire(timeout=self.IN_FLIGHT_ORDER_WAIT):
            self._order_lock.release()
        try:
            yield
        finally:
            with self._state_lock:
                self._active_flattens -= 1


@dataclass(frozen=True)
class RebalanceTicket:
    """Permission to send orders. It expires when a flatten begins."""

    gate: RebalanceGate
    issued_at: int

    @property
    def revoked(self) -> bool:
        return self.gate._flatten_count != self.issued_at

    @contextmanager
    def order_slot(self) -> Iterator[bool]:
        """Yields whether the order may still be sent, and holds off a flatten until it is."""
        with self.gate._order_lock:
            yield not self.revoked


LIVE_GATE = RebalanceGate()


class PortfolioReconciler:
    def __init__(
        self,
        client: BrokerClient,
        risk: Optional[RiskGuardrailConfig] = None,
        risk_state: Optional[LiveRiskState] = None,
        catalog: Optional[MarketDataCatalog] = None,
        gate: RebalanceGate = LIVE_GATE,
    ):
        settings = get_settings()
        self.client = client
        self.risk = risk or settings.risk
        self.risk_state = risk_state or LiveRiskState(settings.live_state_path, self.risk)
        self.catalog = catalog
        self.gate = gate

    @property
    def account_key(self) -> str:
        """Identifies the account in the persisted risk state."""
        return f"{self.client.broker}:{self.client.mode}"

    def reconcile_portfolio(self, request: RebalanceRequest) -> Dict[str, Any]:
        """Plan a rebalance and, unless it is a dry run, send the orders."""
        if request.dry_run:
            return self._dry_run(request)
        self._require_live_ready(request)
        with self.gate.rebalance() as ticket:
            return self._live_run(request, ticket)

    def _dry_run(self, request: RebalanceRequest) -> Dict[str, Any]:
        targets, diagnostics = self._target_weights(request, drawdown=0.0)
        targets = cap_targets(targets, self.risk)
        orders = plan_orders(
            targets,
            holdings={},
            quotes={},
            last_prices=diagnostics["latest_prices"],
            rules=self.client.offline_symbol_rules(sorted(targets)),
            options=self._plan_options(request, request.simulated_equity),
        )
        for order in orders:
            order.status = "DRY_RUN"
        account = {
            "connected": self.client.is_configured,
            "mode": "dry_run",
            "equity": request.simulated_equity,
        }
        return self._result("dry_run", account, targets, diagnostics, orders, unmanaged={})

    def _live_run(self, request: RebalanceRequest, ticket: RebalanceTicket) -> Dict[str, Any]:
        account = self.client.get_account()
        equity = float(account["equity"])
        if equity <= 0:
            raise RebalanceAborted(f"Account equity is {equity:.2f}")

        monitor = self.risk_state.observe(
            self.account_key, equity, day_start_equity=account.get("day_start_equity"),
        )
        halt_reason = self._halt_reason(monitor, equity)
        if halt_reason:
            return self._halted_result(account, halt_reason)

        targets, diagnostics = self._target_weights(request, monitor.drawdown(equity))
        if diagnostics["missing_symbols"]:
            details = "; ".join(f"{s}: {why}" for s, why in diagnostics["missing_symbols"].items())
            raise RebalanceAborted(f"Incomplete market data, no orders sent. {details}")

        if ticket.revoked:
            raise RebalanceAborted(STOPPED_BY_FLATTEN)
        # Cancel before reading positions, so no old order can fill after the read.
        managed = set(targets)
        if request.liquidate_unlisted:
            managed |= {h.symbol for h in self.client.holdings().values() if h.tradable}
        self.client.cancel_open_orders(managed)

        holdings = self.client.holdings()
        unmanaged = {s: h for s, h in holdings.items() if s not in managed}
        targets = {symbol: targets.get(symbol, 0.0) for symbol in managed}
        targets = cap_targets(targets, self.risk, sum(h.notional for h in unmanaged.values()) / equity)

        symbols = sorted(targets)
        orders = plan_orders(
            targets,
            holdings=holdings,
            quotes=self.client.quotes(symbols),
            last_prices=diagnostics["latest_prices"],
            rules=self.client.symbol_rules(symbols),
            options=self._plan_options(request, equity),
        )
        self._submit(orders, ticket)
        return self._result(self.client.mode, account, targets, diagnostics, orders, unmanaged)

    def _require_live_ready(self, request: RebalanceRequest) -> None:
        if not self.client.is_configured:
            raise RebalanceAborted(f"No {self.client.broker} API credentials, cannot send real orders")
        if request.allow_synthetic:
            raise RebalanceAborted("Simulated data cannot be used to send real orders")
        if self.client.is_real_money:
            get_settings().require_live_mode(f"{self.client.broker} {self.client.mode}")

    def _halt_reason(self, monitor: EquityMonitor, equity: float) -> str:
        breach = monitor.check(equity)
        if breach is None:
            return ""
        if breach.kind is BreachKind.DRAWDOWN:
            remedy = f"Resume with: nautilus_cli.py live-risk --reset {self.account_key}"
        else:
            remedy = "Trading resumes on the next trading day"
        return f"{breach.message}. Open positions were left as they are. {remedy}"

    def _target_weights(
        self, request: RebalanceRequest, drawdown: float,
    ) -> Tuple[Dict[str, float], Dict[str, Any]]:
        asset_class = self.client.asset_class
        self.catalog = self.catalog or MarketDataCatalog()
        universe = load_live_universe(
            self.catalog,
            request.symbols,
            asset_class,
            request.timeframe,
            refresh=request.refresh_data,
            allow_synthetic=request.allow_synthetic,
        )
        config = AllocationConfig.from_risk(
            self.risk,
            asset_class,
            request.timeframe,
            top_k_long=request.top_k_long,
            bottom_k_short=request.bottom_k_short,
            allow_shorting=request.allow_shorting and self.client.supports_shorting,
        )
        return compute_live_target_weights(
            universe, asset_class, request.timeframe, config, use_ml=request.use_ml, drawdown=drawdown,
        )

    def _plan_options(self, request: RebalanceRequest, equity: float) -> PlanOptions:
        return PlanOptions(
            equity=equity,
            passive=request.passive_orders,
            min_weight_change=request.min_weight_change,
            allow_reversal=self.client.supports_reversal,
        )

    def _submit(self, orders: List[OrderIntent], ticket: RebalanceTicket) -> None:
        """Send the plan in order. The results are recorded on the orders themselves."""
        limit = self.risk.max_orders_per_minute
        for order in orders[:limit]:
            with ticket.order_slot() as allowed:
                if allowed:
                    self._place(order)
                else:
                    order.status, order.reason = "SKIPPED", STOPPED_BY_FLATTEN
        for order in orders[limit:]:
            order.status, order.reason = "SKIPPED", f"Over the limit of {limit} orders per minute"

    def _place(self, order: OrderIntent) -> None:
        try:
            order.order_id = self.client.place(order)
            order.status = "SUBMITTED"
        except BrokerUnreachable as exc:
            order.status = "UNKNOWN"
            order.reason = f"No confirmation, check open orders at the broker: {exc}"
        except BrokerError as exc:
            order.status, order.reason = "REJECTED", str(exc)
        if order.status != "SUBMITTED":
            logger.error("%s %s %s: %s", order.status, order.side, order.symbol, order.reason)

    def _halted_result(self, account: Dict[str, Any], reason: str) -> Dict[str, Any]:
        logger.error("Live rebalance halted for %s: %s", self.account_key, reason)
        return {
            "ok": False,
            "broker": self.client.broker,
            "mode": self.client.mode,
            "halted_by_risk": True,
            "reason": reason,
            "account": account,
            "orders": [],
            "timestamp": _now(),
        }

    def _result(
        self,
        mode: str,
        account: Dict[str, Any],
        targets: Dict[str, float],
        diagnostics: Dict[str, Any],
        orders: List[OrderIntent],
        unmanaged: Dict[str, Holding],
    ) -> Dict[str, Any]:
        return {
            "ok": not any(order.status in FAILED_STATUSES for order in orders),
            "broker": self.client.broker,
            "mode": mode,
            "account": account,
            "target_weights": targets,
            "missing_symbols": diagnostics["missing_symbols"],
            "unmanaged_positions": {s: round(h.notional, 2) for s, h in unmanaged.items()},
            "diagnostics": diagnostics,
            "orders": [order.to_dict() for order in orders],
            "timestamp": _now(),
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
