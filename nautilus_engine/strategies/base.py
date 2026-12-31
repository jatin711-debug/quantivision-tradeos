"""
Institutional Base Strategy for NautilusTrader.

Shared execution, volatility-targeted position sizing, ATR bracket & trailing
stop management, hard pre-trade risk guardrails, kill switch, and live/backtest
telemetry emission.

Every subclass runs 100% IDENTICAL code across BacktestEngine and Live TradingNode.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Deque, Dict, List, Optional

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar, BarType, QuoteTick
from nautilus_trader.model.enums import LiquiditySide, OrderSide, PositionSide, TimeInForce
from nautilus_trader.model.events import OrderFilled, PositionClosed, PositionOpened
from nautilus_trader.model.identifiers import ClientOrderId, InstrumentId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.objects import Price, Quantity
from nautilus_trader.trading.strategy import Strategy

from nautilus_engine.features.ofi import OrderFlowImbalanceTracker
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine


@dataclass(frozen=True)
class SignalDecision:
    """Alpha signal emitted by a strategy subclass on each bar."""

    direction: int          # +1 = LONG, -1 = SHORT, 0 = HOLD/NONE
    confidence: float       # [0.0, 1.0]
    stop_atr_mult: float    # Initial stop distance in ATR multiples
    tp_atr_mult: float      # Initial take-profit distance in ATR multiples
    reason: str = ""
    size_scale: float = 1.0 # Optional conviction/volatility multiplier (0..1]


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
    warmup_bars: int = 55

    # HFT-Style Maker-First Execution Controls
    use_maker_entries: bool = True          # Post-Only passive limit entry anchored at touch
    maker_offset_bps: float = 1.0           # Shade passive limit price inside/behind touch (bps)
    maker_timeout_bars: int = 2             # Cancel stale unfilled maker order to avoid adverse selection
    maker_fallback_to_market: bool = False  # If True, cross spread after timeout on high-conviction signals

    # Risk & Position Sizing Guardrails
    risk_per_trade_pct: float = 0.01
    max_position_notional_pct: float = 0.25
    max_daily_loss_pct: float = 0.03
    max_drawdown_pct: float = 0.12
    cooldown_bars_after_loss: int = 3
    max_consecutive_losses: int = 4
    min_reward_to_cost_ratio: float = 2.0
    estimated_round_trip_cost_bps: float = 12.0  # Fees + full spread estimate

    # Trailing Stop Management
    enable_trailing_stop: bool = True
    breakeven_trigger_r: float = 1.5        # Move stop to breakeven at +1.5R (avoid choking winners)
    trailing_atr_mult: float = 2.5          # Trail 2.5x ATR behind peak favorable price
    max_holding_bars: int = 120             # Time-stop exit to avoid dead capital

    # Telemetry
    record_telemetry: bool = True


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

        # Active position tracking (mirrors venue position with ATR stop/target state)
        self._active_side: Optional[PositionSide] = None
        self._entry_price: float = 0.0
        self._stop_price: float = 0.0
        self._initial_risk_per_unit: float = 0.0
        self._take_profit_price: float = 0.0
        self._pending_stop_dist: float = 0.0
        self._pending_tp_dist: float = 0.0
        self._peak_price: float = 0.0
        self._trough_price: float = 0.0
        self._bars_in_position: int = 0
        self._trailing_active: bool = False

        # Maker-First passive order management
        self._pending_entry_order_id: Optional[ClientOrderId] = None
        self._pending_entry_bars: int = 0
        self._pending_entry_side: Optional[OrderSide] = None
        self._pending_entry_qty: Optional[Quantity] = None
        self.maker_fills: int = 0
        self.taker_fills: int = 0
        self.cancelled_stale_maker_orders: int = 0

        # Portfolio & Risk Guardrail State
        self._initial_equity: float = 0.0
        self._peak_equity: float = 0.0
        self._day_start_equity: float = 0.0
        self._current_day_ordinal: int = -1
        self._consecutive_losses: int = 0
        self._cooldown_remaining: int = 0
        self._kill_switch_active: bool = False
        self._kill_switch_reason: str = ""
        self._order_timestamps_ns: Deque[int] = deque(maxlen=64)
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
        self._peak_equity = self._initial_equity
        self._day_start_equity = self._initial_equity

        self.subscribe_bars(self.bar_type)
        if self.config.use_quote_ticks:
            self.subscribe_quote_ticks(self.instrument_id)

    def on_stop(self) -> None:
        self.cancel_all_orders(self.instrument_id)
        self.close_all_positions(self.instrument_id)

    def on_quote_tick(self, tick: QuoteTick) -> None:
        self._last_bid = float(tick.bid_price)
        self._last_ask = float(tick.ask_price)
        self.ofi_tracker.update_quote(tick)

    def on_bar(self, bar: Bar) -> None:
        snap = self.feature_engine.update_bar(bar)
        close = snap.close

        # Update equity & daily/drawdown risk monitors
        equity = self._get_account_equity(mark_price=close)
        self._update_risk_monitors(bar.ts_event, equity)

        # 1. Always manage open position stops/targets/kill-switch first
        self._sync_and_manage_position(snap)

        # 1b. Manage any resting passive maker entry order (cancel stale quotes!)
        self._manage_pending_maker_order(snap)

        # 2. Evaluate strategy alpha signal
        decision = SignalDecision(direction=0, confidence=0.0, stop_atr_mult=2.0, tp_atr_mult=3.0)
        if snap.initialized and not self._kill_switch_active:
            if self._cooldown_remaining > 0:
                self._cooldown_remaining -= 1
            elif self._active_side is None and self._pending_entry_order_id is None:
                decision = self.evaluate_signal(snap)
                if decision.direction != 0:
                    self._try_enter_position(snap, decision, equity)

        # 3. Always record lightweight equity curve for exact Sharpe/Sortino/MaxDD
        dd_pct = (
            (self._peak_equity - equity) / max(self._peak_equity, 1e-9)
            if self._peak_equity > 0
            else 0.0
        )
        self.equity_history.append((int(bar.ts_event), round(equity, 2), round(dd_pct, 5)))

        # 4. Emit full indicator telemetry when requested
        if self.config.record_telemetry or self.telemetry_callback is not None:
            evt = self._build_telemetry_event(snap, equity, decision)
            if self.config.record_telemetry:
                self.telemetry_history.append(evt)
            if self.telemetry_callback is not None:
                self.telemetry_callback(evt)

    def on_order_filled(self, event: OrderFilled) -> None:
        self._order_timestamps_ns.append(event.ts_event)
        if event.liquidity_side == LiquiditySide.MAKER:
            self.maker_fills += 1
        else:
            self.taker_fills += 1
        if self._pending_entry_order_id is not None and event.client_order_id == self._pending_entry_order_id:
            self._pending_entry_order_id = None
            self._pending_entry_bars = 0
            self._pending_entry_side = None
            self._pending_entry_qty = None

    def on_position_opened(self, event: PositionOpened) -> None:
        self._active_side = event.side
        self._entry_price = float(event.avg_px_open)
        self._peak_price = self._entry_price
        self._trough_price = self._entry_price
        self._bars_in_position = 0
        self._trailing_active = False
        # Re-anchor exact stop & target around actual fill price
        if self._pending_stop_dist > 0 and self._pending_tp_dist > 0:
            if event.side == PositionSide.LONG:
                self._stop_price = self._entry_price - self._pending_stop_dist
                self._take_profit_price = self._entry_price + self._pending_tp_dist
            else:
                self._stop_price = self._entry_price + self._pending_stop_dist
                self._take_profit_price = self._entry_price - self._pending_tp_dist
            self._initial_risk_per_unit = self._pending_stop_dist

    def on_position_closed(self, event: PositionClosed) -> None:
        realized = float(event.realized_pnl.as_double()) if event.realized_pnl is not None else 0.0
        self.completed_trades.append(
            {
                "position_id": str(event.position_id),
                "symbol": str(self.instrument_id.symbol),
                "side": "LONG" if self._active_side == PositionSide.LONG else "SHORT",
                "entry_price": self._entry_price,
                "exit_price": float(event.avg_px_close),
                "realized_pnl": realized,
                "ts_opened": int(event.ts_opened),
                "ts_closed": int(event.ts_closed),
                "bars_held": self._bars_in_position,
            }
        )
        if realized < 0:
            self._consecutive_losses += 1
            self._cooldown_remaining = self.config.cooldown_bars_after_loss
            if self._consecutive_losses >= self.config.max_consecutive_losses:
                self._cooldown_remaining = max(self._cooldown_remaining, self.config.cooldown_bars_after_loss * 3)
        else:
            self._consecutive_losses = 0

        self._active_side = None
        self._entry_price = 0.0
        self._stop_price = 0.0
        self._take_profit_price = 0.0
        self._initial_risk_per_unit = 0.0
        self._bars_in_position = 0
        self._trailing_active = False

    # ------------------------------------------------------------------
    # Subclass Hook
    # ------------------------------------------------------------------

    def evaluate_signal(self, snap: FeatureSnapshot) -> SignalDecision:
        """Override in strategy subclasses to generate alpha decisions."""
        raise NotImplementedError

    # ------------------------------------------------------------------
    # External Controls (Dashboard Kill Switch)
    # ------------------------------------------------------------------

    def trigger_kill_switch(self, reason: str = "Manual Kill Switch") -> None:
        if not self._kill_switch_active:
            self._kill_switch_active = True
            self._kill_switch_reason = reason
            self.log.warning(f"KILL SWITCH TRIGGERED: {reason}")
            self.cancel_all_orders(self.instrument_id)
            self.close_all_positions(self.instrument_id)

    def reset_kill_switch(self) -> None:
        self._kill_switch_active = False
        self._kill_switch_reason = ""
        self._consecutive_losses = 0
        self._cooldown_remaining = 0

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
        if self._initial_equity <= 0:
            self._initial_equity = equity
            self._peak_equity = equity
            self._day_start_equity = equity

        day_ordinal = int(ts_ns // 86_400_000_000_000)
        if day_ordinal != self._current_day_ordinal:
            self._current_day_ordinal = day_ordinal
            self._day_start_equity = equity
            # Auto-clear daily loss pause on new trading day (keep max-DD kill switch sticky)
            if self._kill_switch_active and "Daily loss" in self._kill_switch_reason:
                self._kill_switch_active = False
                self._kill_switch_reason = ""

        if equity > self._peak_equity:
            self._peak_equity = equity

        dd_pct = (self._peak_equity - equity) / max(self._peak_equity, 1e-9)
        daily_loss_pct = (self._day_start_equity - equity) / max(self._day_start_equity, 1e-9)

        if dd_pct >= self.config.max_drawdown_pct:
            self.trigger_kill_switch(
                f"Max drawdown breached ({dd_pct:.2%} >= {self.config.max_drawdown_pct:.2%})"
            )
        elif daily_loss_pct >= self.config.max_daily_loss_pct:
            self.trigger_kill_switch(
                f"Daily loss limit breached ({daily_loss_pct:.2%} >= {self.config.max_daily_loss_pct:.2%})"
            )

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

        atr = max(snap.atr_14, snap.close * 0.001)
        stop_dist = atr * decision.stop_atr_mult
        tp_dist = atr * decision.tp_atr_mult

        # Institutional Fee-Edge Gate: refuse trades whose TP doesn't clear costs
        expected_tp_bps = (tp_dist / max(snap.close, 1e-9)) * 10_000.0
        min_required_bps = self.config.estimated_round_trip_cost_bps * self.config.min_reward_to_cost_ratio
        if expected_tp_bps < min_required_bps:
            self.blocked_signals_count += 1
            return

        # Volatility-targeted risk sizing capped by max notional fraction
        risk_dollars = equity * self.config.risk_per_trade_pct * max(0.1, min(1.0, decision.size_scale))
        qty_by_risk = risk_dollars / max(stop_dist, 1e-9)
        max_notional = equity * self.config.max_position_notional_pct
        qty_by_notional = max_notional / max(snap.close, 1e-9)
        raw_qty = min(qty_by_risk, qty_by_notional)

        # Respect instrument minimum quantity & precision
        min_qty = float(self.instrument.min_quantity) if self.instrument.min_quantity is not None else 1.0
        if raw_qty < min_qty:
            self.blocked_signals_count += 1
            return

        qty = self.instrument.make_qty(raw_qty)
        if float(qty) <= 0:
            return

        side = OrderSide.BUY if decision.direction == 1 else OrderSide.SELL
        self._pending_stop_dist = stop_dist
        self._pending_tp_dist = tp_dist
        self._initial_risk_per_unit = stop_dist

        if self.config.use_maker_entries:
            # Passive Post-Only Limit anchored strictly on the maker side of touch
            # Avoids crossing spread and qualifies for maker fee schedule
            offset_mult = self.config.maker_offset_bps / 10_000.0
            if side == OrderSide.BUY:
                ref_px = self._last_bid if (self._last_bid and self._last_bid > 0) else snap.close
                limit_px = ref_px * (1.0 - offset_mult)
                self._stop_price = limit_px - stop_dist
                self._take_profit_price = limit_px + tp_dist
            else:
                ref_px = self._last_ask if (self._last_ask and self._last_ask > 0) else snap.close
                limit_px = ref_px * (1.0 + offset_mult)
                self._stop_price = limit_px + stop_dist
                self._take_profit_price = limit_px - tp_dist

            price_obj = self.instrument.make_price(limit_px)
            order = self.order_factory.limit(
                instrument_id=self.instrument_id,
                order_side=side,
                quantity=qty,
                price=price_obj,
                time_in_force=TimeInForce.GTC,
                post_only=True,
            )
            self._pending_entry_order_id = order.client_order_id
            self._pending_entry_bars = 0
            self._pending_entry_side = side
            self._pending_entry_qty = qty
            self.submit_order(order)
        else:
            order = self.order_factory.market(
                instrument_id=self.instrument_id,
                order_side=side,
                quantity=qty,
                time_in_force=TimeInForce.GTC,
            )
            if decision.direction == 1:
                self._stop_price = snap.close - stop_dist
                self._take_profit_price = snap.close + tp_dist
            else:
                self._stop_price = snap.close + stop_dist
                self._take_profit_price = snap.close - tp_dist
            self.submit_order(order)

    def _manage_pending_maker_order(self, snap: FeatureSnapshot) -> None:
        """Cancel stale unfilled passive limit orders to avoid adverse selection."""
        if self._pending_entry_order_id is None:
            return
        order = self.cache.order(self._pending_entry_order_id)
        if order is None or order.is_closed:
            self._pending_entry_order_id = None
            self._pending_entry_bars = 0
            self._pending_entry_side = None
            self._pending_entry_qty = None
            return

        self._pending_entry_bars += 1
        # Cancel immediately if kill-switch active, toxic adverse flow against us, or TTL expired
        ofi_state = self.ofi_tracker.last_state
        toxic_against = False
        if ofi_state is not None and ofi_state.is_toxic:
            if self._pending_entry_side == OrderSide.BUY and ofi_state.ofi_zscore < -2.5:
                toxic_against = True
            elif self._pending_entry_side == OrderSide.SELL and ofi_state.ofi_zscore > 2.5:
                toxic_against = True

        if self._kill_switch_active or toxic_against or self._pending_entry_bars >= self.config.maker_timeout_bars:
            side = self._pending_entry_side
            qty = self._pending_entry_qty
            self.cancel_order(order)
            self.cancelled_stale_maker_orders += 1
            self._pending_entry_order_id = None
            self._pending_entry_bars = 0
            self._pending_entry_side = None
            self._pending_entry_qty = None

            if (
                self.config.maker_fallback_to_market
                and not self._kill_switch_active
                and not toxic_against
                and side is not None
                and qty is not None
            ):
                mkt = self.order_factory.market(
                    instrument_id=self.instrument_id,
                    order_side=side,
                    quantity=qty,
                    time_in_force=TimeInForce.GTC,
                )
                self.submit_order(mkt)

    def _sync_and_manage_position(self, snap: FeatureSnapshot) -> None:
        if self._active_side is None:
            return

        open_positions = self.cache.positions_open(instrument_id=self.instrument_id)
        if not open_positions:
            self._active_side = None
            return

        self._bars_in_position += 1
        atr = max(snap.atr_14, snap.close * 0.001)
        should_close = False

        if self._active_side == PositionSide.LONG:
            self._peak_price = max(self._peak_price, snap.high)

            # Check conservative stop first, then target
            if snap.low <= self._stop_price or snap.close <= self._stop_price:
                should_close = True
            elif snap.high >= self._take_profit_price or snap.close >= self._take_profit_price:
                should_close = True
            elif self.config.enable_trailing_stop and self._initial_risk_per_unit > 0:
                r_mult = (self._peak_price - self._entry_price) / self._initial_risk_per_unit
                if r_mult >= self.config.breakeven_trigger_r:
                    self._trailing_active = True
                    # Move at least to breakeven + fees, or ATR trail behind peak
                    be_stop = self._entry_price * (1.0 + self.config.estimated_round_trip_cost_bps / 10_000.0)
                    trail_stop = self._peak_price - atr * self.config.trailing_atr_mult
                    self._stop_price = max(self._stop_price, be_stop, trail_stop)

        elif self._active_side == PositionSide.SHORT:
            self._trough_price = min(self._trough_price, snap.low) if self._trough_price > 0 else snap.low

            if snap.high >= self._stop_price or snap.close >= self._stop_price:
                should_close = True
            elif snap.low <= self._take_profit_price or snap.close <= self._take_profit_price:
                should_close = True
            elif self.config.enable_trailing_stop and self._initial_risk_per_unit > 0:
                r_mult = (self._entry_price - self._trough_price) / self._initial_risk_per_unit
                if r_mult >= self.config.breakeven_trigger_r:
                    self._trailing_active = True
                    be_stop = self._entry_price * (1.0 - self.config.estimated_round_trip_cost_bps / 10_000.0)
                    trail_stop = self._trough_price + atr * self.config.trailing_atr_mult
                    self._stop_price = min(self._stop_price, be_stop, trail_stop)

        # Time stop to prevent dead capital sitting sideways
        if self._bars_in_position >= self.config.max_holding_bars:
            should_close = True

        if should_close:
            self.close_all_positions(self.instrument_id)

    def _build_telemetry_event(
        self,
        snap: FeatureSnapshot,
        equity: float,
        decision: SignalDecision,
    ) -> TelemetryEvent:
        dd_pct = (
            (self._peak_equity - equity) / max(self._peak_equity, 1e-9)
            if self._peak_equity > 0
            else 0.0
        )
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
