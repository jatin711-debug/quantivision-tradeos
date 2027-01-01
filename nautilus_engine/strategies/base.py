"""
Institutional Base Strategy for NautilusTrader.

Shared execution, volatility-targeted position sizing, ATR bracket & trailing
stop management, hard pre-trade risk guardrails, kill switch, and live/backtest
telemetry emission.

Every subclass runs 100% IDENTICAL code across BacktestEngine and Live TradingNode.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from nautilus_trader.config import StrategyConfig
from nautilus_trader.core.data import Data
from nautilus_trader.model.data import Bar, BarType, QuoteTick
from nautilus_trader.model.enums import LiquiditySide, OrderSide, PositionSide, TimeInForce
from nautilus_trader.model.events import OrderFilled, PositionChanged, PositionClosed, PositionOpened
from nautilus_trader.model.identifiers import ClientOrderId, InstrumentId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.objects import Quantity
from nautilus_trader.trading.strategy import Strategy

from nautilus_engine.config import ExecutionCostProfile, RiskGuardrailConfig
from nautilus_engine.features.ofi import OrderFlowImbalanceTracker
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.trading.costs import clears_costs, round_trip_cost_bps
from nautilus_engine.trading.exits import BracketState, ExitPolicy
from nautilus_engine.trading.risk import BreachKind, EquityMonitor, loss_cooldown_bars
from nautilus_engine.trading.signals import SignalDecision
from nautilus_engine.trading.sizing import EntryBracket, entry_bracket, risk_sized_quantity

NO_SIGNAL = SignalDecision(direction=0, confidence=0.0, stop_atr_mult=2.0, tp_atr_mult=3.0)
DAY_NANOS = 86_400_000_000_000


@dataclass
class TelemetryEvent:
    """Structured per-bar telemetry record for dashboard & post-trade analytics."""

    ts_ns: int
    symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    equity: float
    drawdown_pct: float
    position_side: str
    position_qty: float
    unrealized_pnl: float
    signal_direction: int
    signal_confidence: float
    signal_reason: str
    kill_switch_active: bool
    kill_switch_reason: str
    indicators: Dict[str, Any]


class InstitutionalStrategyConfig(StrategyConfig, frozen=True):
    """Base configuration shared by all institutional Nautilus strategies."""

    instrument_id: str
    bar_type: str
    allow_shorting: bool = True
    use_quote_ticks: bool = False
    use_order_flow: bool = False            # Needs real L1 quotes. Synthetic ones carry no flow.
    warmup_bars: int = 55
    history_warmup_bars: int = 0            # Live only: bars to request before trading starts

    # HFT-Style Maker-First Execution Controls
    use_maker_entries: bool = True          # Post-Only passive limit entry anchored at touch
    maker_offset_bps: float = 1.0           # Shade passive limit price inside/behind touch (bps)
    maker_timeout_bars: int = 2             # Cancel stale unfilled maker order to avoid adverse selection
    maker_fallback_to_market: bool = False  # If True, cross spread after timeout on high-conviction signals

    # Risk & position sizing guardrails. Build these with `risk_settings()`.
    risk_per_trade_pct: float = RiskGuardrailConfig.risk_per_trade_pct
    max_position_notional_pct: float = RiskGuardrailConfig.max_position_notional_pct
    max_daily_loss_pct: float = RiskGuardrailConfig.max_daily_loss_pct
    max_drawdown_pct: float = RiskGuardrailConfig.max_drawdown_pct
    cooldown_bars_after_loss: int = RiskGuardrailConfig.cooldown_bars_after_loss
    max_consecutive_losses: int = RiskGuardrailConfig.max_consecutive_losses
    min_reward_to_cost_ratio: float = RiskGuardrailConfig.min_reward_to_cost_ratio
    estimated_round_trip_cost_bps: float = 12.0  # Fees + full spread estimate

    # Trailing stop management. See ExitPolicy.
    enable_trailing_stop: bool = ExitPolicy.trailing_enabled
    breakeven_trigger_r: float = ExitPolicy.breakeven_trigger_r
    trailing_atr_mult: float = ExitPolicy.trailing_atr_mult
    max_holding_bars: int = ExitPolicy.max_holding_bars

    # Telemetry
    record_telemetry: bool = True

    def exit_policy(self) -> ExitPolicy:
        return ExitPolicy(
            breakeven_trigger_r=self.breakeven_trigger_r,
            trailing_atr_mult=self.trailing_atr_mult,
            max_holding_bars=self.max_holding_bars,
            trailing_enabled=self.enable_trailing_stop,
        )


def risk_settings(
    risk: RiskGuardrailConfig, costs: ExecutionCostProfile, *, maker_entry: bool,
) -> Dict[str, Any]:
    """Strategy config fields derived from the account's guardrails and venue costs."""
    return {
        "use_maker_entries": maker_entry,
        "risk_per_trade_pct": risk.risk_per_trade_pct,
        "max_position_notional_pct": risk.max_position_notional_pct,
        "max_daily_loss_pct": risk.max_daily_loss_pct,
        "max_drawdown_pct": risk.max_drawdown_pct,
        "cooldown_bars_after_loss": risk.cooldown_bars_after_loss,
        "max_consecutive_losses": risk.max_consecutive_losses,
        "min_reward_to_cost_ratio": risk.min_reward_to_cost_ratio,
        "estimated_round_trip_cost_bps": round_trip_cost_bps(costs, maker_entry=maker_entry),
    }


class InstitutionalStrategyBase(Strategy):
    """
    Production NautilusTrader Strategy base class with institutional controls.
    """

    def __init__(
        self,
        config: InstitutionalStrategyConfig,
        telemetry_callback: Optional[Callable[[TelemetryEvent], None]] = None,
    ):
        super().__init__(config)
        self.instrument_id = InstrumentId.from_str(config.instrument_id)
        self.bar_type = BarType.from_str(config.bar_type)
        self.instrument: Optional[Instrument] = None

        self.feature_engine = StreamingFeatureEngine(warmup_bars=config.warmup_bars)
        self.ofi_tracker = OrderFlowImbalanceTracker(window=50)
        self.telemetry_callback = telemetry_callback
        self.telemetry_history: List[TelemetryEvent] = []
        self.equity_history: List[tuple[int, float, float]] = []

        # Protective state of the open position, and the bracket awaiting a fill
        self._exit_policy = config.exit_policy()
        self._position: Optional[BracketState] = None
        self._pending_bracket: Optional[EntryBracket] = None

        # Maker-First passive order management
        self._pending_entry_order_id: Optional[ClientOrderId] = None
        self._pending_entry_bars: int = 0
        self.maker_fills: int = 0
        self.taker_fills: int = 0
        self.cancelled_stale_maker_orders: int = 0

        # Portfolio & Risk Guardrail State
        self._risk = RiskGuardrailConfig(
            cooldown_bars_after_loss=config.cooldown_bars_after_loss,
            max_consecutive_losses=config.max_consecutive_losses,
        )
        self._equity_monitor = EquityMonitor(config.max_drawdown_pct, config.max_daily_loss_pct)
        self._initial_equity: float = 0.0
        self._consecutive_losses: int = 0
        self._cooldown_remaining: int = 0
        self._kill_switch_active: bool = False
        self._kill_switch_reason: str = ""
        self._halted_by: Optional[BreachKind] = None
        self._last_bid: Optional[float] = None
        self._last_ask: Optional[float] = None

        # Trade stats
        self.completed_trades: List[Dict[str, Any]] = []
        self.blocked_signals_count: int = 0

    # ------------------------------------------------------------------
    # Nautilus Lifecycle Hooks
    # ------------------------------------------------------------------

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(self.instrument_id)
        if self.instrument is None:
            self.log.error(f"Instrument {self.instrument_id} not found in cache")
            self.stop()
            return

        self._initial_equity = self._get_account_equity()
        self._equity_monitor.rebase(self._initial_equity)

        if self.config.history_warmup_bars > 0:
            span = self.bar_type.spec.timedelta * self.config.history_warmup_bars
            self.request_bars(self.bar_type, start=self.clock.utc_now() - span)
        self.subscribe_bars(self.bar_type)
        if self.config.use_quote_ticks:
            self.subscribe_quote_ticks(self.instrument_id)

    def on_stop(self) -> None:
        self.cancel_all_orders(self.instrument_id)
        self.close_all_positions(self.instrument_id)

    def on_historical_data(self, data: Data) -> None:
        """Seed indicators from requested history. Never trades on it."""
        if isinstance(data, Bar) and data.bar_type == self.bar_type and self._is_new(data):
            self.feature_engine.update_bar(data)

    def on_quote_tick(self, tick: QuoteTick) -> None:
        self._last_bid = float(tick.bid_price)
        self._last_ask = float(tick.ask_price)
        if self.config.use_order_flow:
            self.ofi_tracker.update_quote(tick)

    def on_bar(self, bar: Bar) -> None:
        if not self._is_new(bar):
            return
        snap = self.feature_engine.update_bar(bar)

        # Update equity & daily/drawdown risk monitors
        equity = self._get_account_equity(mark_price=snap.close)
        self._update_risk_monitors(bar.ts_event, equity)

        # 1. Always manage open position stops/targets/kill-switch first
        self._manage_position(snap)

        # 1b. Manage any resting passive maker entry order (cancel stale quotes!)
        self._manage_pending_maker_order()

        # 2. Evaluate strategy alpha signal
        decision = NO_SIGNAL
        if snap.initialized and not self._kill_switch_active:
            if self._cooldown_remaining > 0:
                self._cooldown_remaining -= 1
            elif self._position is None and self._pending_entry_order_id is None:
                decision = self.evaluate_signal(snap)
                if decision.direction != 0:
                    self._try_enter_position(snap, decision, equity)

        # 3. Always record lightweight equity curve for exact Sharpe/Sortino/MaxDD
        drawdown = self._equity_monitor.drawdown(equity)
        self.equity_history.append((int(bar.ts_event), round(equity, 2), round(drawdown, 5)))

        # 4. Emit full indicator telemetry when requested
        if self.config.record_telemetry or self.telemetry_callback is not None:
            evt = self._build_telemetry_event(snap, equity, decision)
            if self.config.record_telemetry:
                self.telemetry_history.append(evt)
            if self.telemetry_callback is not None:
                self.telemetry_callback(evt)

    def _is_new(self, bar: Bar) -> bool:
        """History and the live stream can overlap. Count every bar once."""
        last = self.feature_engine.last_snapshot
        return last is None or bar.ts_event > last.ts_ns

    def on_order_filled(self, event: OrderFilled) -> None:
        if event.liquidity_side == LiquiditySide.MAKER:
            self.maker_fills += 1
        else:
            self.taker_fills += 1
        # A partial fill leaves the remainder resting, still subject to its timeout.
        if event.client_order_id == self._pending_entry_order_id:
            order = self.cache.order(event.client_order_id)
            if order is None or order.is_closed:
                self._clear_pending_entry()

    def on_position_opened(self, event: PositionOpened) -> None:
        """Anchor the stop and target to the actual fill, not the signal price."""
        if self._pending_bracket is None:
            self.log.error(f"Position {event.position_id} opened without a bracket; closing it")
            self.close_all_positions(self.instrument_id)
            return
        self._position = BracketState.open(
            direction=1 if event.side == PositionSide.LONG else -1,
            entry_price=float(event.avg_px_open),
            bracket=self._pending_bracket,
        )

    def on_position_changed(self, event: PositionChanged) -> None:
        if self._position is not None:
            self._position.entry_price = float(event.avg_px_open)

    def on_position_closed(self, event: PositionClosed) -> None:
        realized = float(event.realized_pnl.as_double()) if event.realized_pnl is not None else 0.0
        position = self._position
        self.completed_trades.append(
            {
                "position_id": str(event.position_id),
                "symbol": str(self.instrument_id.symbol),
                "side": "LONG" if event.entry == OrderSide.BUY else "SHORT",
                "entry_price": float(event.avg_px_open),
                "exit_price": float(event.avg_px_close),
                "realized_pnl": realized,
                "ts_opened": int(event.ts_opened),
                "ts_closed": int(event.ts_closed),
                "bars_held": position.bars_held if position else 0,
            }
        )
        if realized < 0:
            self._consecutive_losses += 1
            self._cooldown_remaining = loss_cooldown_bars(self._consecutive_losses, self._risk)
        else:
            self._consecutive_losses = 0
        self._position = None

    # ------------------------------------------------------------------
    # Subclass Hook
    # ------------------------------------------------------------------

    def evaluate_signal(self, snap: FeatureSnapshot) -> SignalDecision:
        """Override in strategy subclasses to generate alpha decisions."""
        raise NotImplementedError

    # ------------------------------------------------------------------
    # External Controls (Dashboard Kill Switch)
    # ------------------------------------------------------------------

    @property
    def kill_switch_active(self) -> bool:
        return self._kill_switch_active

    @property
    def kill_switch_reason(self) -> str:
        return self._kill_switch_reason

    def trigger_kill_switch(
        self, reason: str = "Manual Kill Switch", breach: Optional[BreachKind] = None,
    ) -> None:
        if self._kill_switch_active:
            return
        self._kill_switch_active = True
        self._kill_switch_reason = reason
        self._halted_by = breach
        self.log.warning(f"KILL SWITCH TRIGGERED: {reason}")
        self.cancel_all_orders(self.instrument_id)
        self.close_all_positions(self.instrument_id)

    def reset_kill_switch(self) -> None:
        self._clear_kill_switch()
        self._consecutive_losses = 0
        self._cooldown_remaining = 0
        self._equity_monitor.rebase(self._get_account_equity())

    def _clear_kill_switch(self) -> None:
        self._kill_switch_active = False
        self._kill_switch_reason = ""
        self._halted_by = None

    # ------------------------------------------------------------------
    # Risk, Sizing & Position Management
    # ------------------------------------------------------------------

    def _get_account_equity(self, mark_price: Optional[float] = None) -> float:
        if self.instrument is None:
            return self._initial_equity or 100_000.0
        account = self.portfolio.account(self.instrument_id.venue)
        if account is None:
            return self._initial_equity or 100_000.0
        quote_ccy = self.instrument.quote_currency
        bal = account.balance_total(quote_ccy)
        total = float(bal.as_double()) if bal is not None else 0.0

        # Add live unrealized PnL from open position
        open_positions = self.cache.positions_open(instrument_id=self.instrument_id)
        for pos in open_positions:
            px = mark_price or float(pos.avg_px_open)
            qty = float(pos.quantity)
            entry = float(pos.avg_px_open)
            if pos.side == PositionSide.LONG:
                total += (px - entry) * qty
            elif pos.side == PositionSide.SHORT:
                total += (entry - px) * qty
        return total

    def _update_risk_monitors(self, ts_ns: int, equity: float) -> None:
        if equity <= 0:
            return
        day = int(ts_ns // DAY_NANOS)
        # A daily-loss halt ends with the day. A drawdown halt needs an operator.
        if day != self._equity_monitor.day and self._halted_by is BreachKind.DAILY_LOSS:
            self._clear_kill_switch()
        breach = self._equity_monitor.update(equity, day)
        if breach is not None:
            self.trigger_kill_switch(breach.message, breach.kind)

    def _try_enter_position(
        self,
        snap: FeatureSnapshot,
        decision: SignalDecision,
        equity: float,
    ) -> None:
        if self.instrument is None or equity <= 0:
            return
        if decision.direction == -1 and not self.config.allow_shorting:
            return

        bracket = entry_bracket(snap.atr_14, snap.close, decision.stop_atr_mult, decision.tp_atr_mult)
        if not clears_costs(
            bracket.target_distance, snap.close,
            self.config.estimated_round_trip_cost_bps, self.config.min_reward_to_cost_ratio,
        ):
            self.blocked_signals_count += 1
            return

        quantity = risk_sized_quantity(
            equity=equity,
            price=snap.close,
            stop_distance=bracket.stop_distance,
            risk_pct=self.config.risk_per_trade_pct,
            size_scale=decision.size_scale,
            max_notional=equity * self.config.max_position_notional_pct,
        )

        # Respect instrument minimum quantity & precision
        min_qty = float(self.instrument.min_quantity) if self.instrument.min_quantity is not None else 1.0
        if quantity < min_qty:
            self.blocked_signals_count += 1
            return
        qty = self.instrument.make_qty(quantity)
        if float(qty) <= 0:
            return

        side = OrderSide.BUY if decision.direction == 1 else OrderSide.SELL
        self._pending_bracket = bracket
        if self.config.use_maker_entries:
            self._submit_maker_entry(side, qty, snap.close)
        else:
            self._submit_market(side, qty)

    def _submit_market(self, side: OrderSide, qty: Quantity) -> None:
        self.submit_order(
            self.order_factory.market(
                instrument_id=self.instrument_id,
                order_side=side,
                quantity=qty,
                time_in_force=TimeInForce.GTC,
            )
        )

    def _submit_maker_entry(self, side: OrderSide, qty: Quantity, close: float) -> None:
        """Rest a post-only order on the passive side of the touch to earn maker fees."""
        offset = self.config.maker_offset_bps / 10_000.0
        if side == OrderSide.BUY:
            limit_px = (self._last_bid or close) * (1.0 - offset)
        else:
            limit_px = (self._last_ask or close) * (1.0 + offset)
        order = self.order_factory.limit(
            instrument_id=self.instrument_id,
            order_side=side,
            quantity=qty,
            price=self.instrument.make_price(limit_px),
            time_in_force=TimeInForce.GTC,
            post_only=True,
        )
        self._pending_entry_order_id = order.client_order_id
        self._pending_entry_bars = 0
        self.submit_order(order)

    def _clear_pending_entry(self) -> None:
        self._pending_entry_order_id = None
        self._pending_entry_bars = 0

    def _flow_is_against(self, side: OrderSide) -> bool:
        flow = self.ofi_tracker.last_state
        if flow is None or not flow.is_toxic:
            return False
        return flow.ofi_zscore < -2.5 if side == OrderSide.BUY else flow.ofi_zscore > 2.5

    def _manage_pending_maker_order(self) -> None:
        """Cancel stale unfilled passive limit orders to avoid adverse selection."""
        if self._pending_entry_order_id is None:
            return
        order = self.cache.order(self._pending_entry_order_id)
        if order is None or order.is_closed:
            self._clear_pending_entry()
            return

        self._pending_entry_bars += 1
        toxic = self._flow_is_against(order.side)
        expired = self._pending_entry_bars >= self.config.maker_timeout_bars
        if not (self._kill_switch_active or toxic or expired):
            return

        side, remaining = order.side, order.leaves_qty
        self.cancel_order(order)
        self.cancelled_stale_maker_orders += 1
        self._clear_pending_entry()
        if self.config.maker_fallback_to_market and not self._kill_switch_active and not toxic:
            self._submit_market(side, remaining)

    def _manage_position(self, snap: FeatureSnapshot) -> None:
        if self._position is None:
            return
        if not self.cache.positions_open(instrument_id=self.instrument_id):
            self._position = None
            return

        exit_reason = self._position.advance(
            high=snap.high,
            low=snap.low,
            close=snap.close,
            atr=snap.atr_14,
            policy=self._exit_policy,
            round_trip_bps=self.config.estimated_round_trip_cost_bps,
        )
        if exit_reason is not None:
            # A partly filled entry must not keep buying into a position being closed.
            self.cancel_all_orders(self.instrument_id)
            self.close_all_positions(self.instrument_id)

    def _build_telemetry_event(
        self,
        snap: FeatureSnapshot,
        equity: float,
        decision: SignalDecision,
    ) -> TelemetryEvent:
        dd_pct = self._equity_monitor.drawdown(equity)
        open_positions = self.cache.positions_open(instrument_id=self.instrument_id)
        pos_side = "FLAT"
        pos_qty = 0.0
        unrl = 0.0
        if open_positions:
            pos = open_positions[0]
            pos_side = "LONG" if pos.side == PositionSide.LONG else "SHORT"
            pos_qty = float(pos.quantity)
            entry = float(pos.avg_px_open)
            unrl = (snap.close - entry) * pos_qty if pos.side == PositionSide.LONG else (entry - snap.close) * pos_qty

        return TelemetryEvent(
            ts_ns=snap.ts_ns,
            symbol=str(self.instrument_id.symbol),
            open=snap.open,
            high=snap.high,
            low=snap.low,
            close=snap.close,
            volume=snap.volume,
            equity=round(equity, 2),
            drawdown_pct=round(dd_pct, 5),
            position_side=pos_side,
            position_qty=pos_qty,
            unrealized_pnl=round(unrl, 2),
            signal_direction=decision.direction,
            signal_confidence=round(decision.confidence, 4),
            signal_reason=decision.reason,
            kill_switch_active=self._kill_switch_active,
            kill_switch_reason=self._kill_switch_reason,
            indicators=snap.to_dashboard_dict(),
        )
