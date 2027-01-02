"""
Institutional Multi-Asset Cross-Sectional Portfolio Strategy on NautilusTrader.

Runs a whole basket inside one strategy and one margin account. This module
handles events and execution. What to hold is decided by
`nautilus_engine.trading.allocation`, which the live rebalancers share.

- Per-symbol compiled O(1) StreamingFeatureEngine
- Rebalances only on a complete cross-section, so every symbol is ranked and
  sized on a bar from the same timestamp
- Turnover deadband, graduated drawdown de-risking and a hard kill switch
- Market or post-only limit execution
"""

from __future__ import annotations

from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar, BarType, QuoteTick
from nautilus_trader.model.enums import LiquiditySide, OrderSide, PositionSide, TimeInForce
from nautilus_trader.model.events import OrderFilled, PositionClosed
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.trading.strategy import Strategy

from nautilus_engine.config import RiskGuardrailConfig
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.trading.allocation import CLOSE_WINDOW, AllocationConfig, FundingPoint, allocate
from nautilus_engine.trading.risk import EquityMonitor


class CrossSectionalPortfolioConfig(StrategyConfig, frozen=True):
    """Universe, cadence and execution settings for CrossSectionalAlphaStrategy."""

    instrument_ids: Tuple[str, ...]
    bar_types: Tuple[str, ...]
    is_crypto: bool = False
    warmup_bars: int = 65
    rebalance_every_bars: int = 5           # e.g., 5 daily bars (weekly) or 12 4h bars (48h)
    min_rebalance_delta_pct: float = 0.05   # Turnover deadband: ignore tiny <5% weight tweaks
    use_maker_rebalance: bool = False
    maker_offset_bps: float = 0.5
    max_drawdown_pct: float = RiskGuardrailConfig.max_drawdown_pct


class CrossSectionalAlphaStrategy(Strategy):
    """Multi-asset long/short strategy that trades towards allocator weights."""

    def __init__(
        self,
        config: CrossSectionalPortfolioConfig,
        allocation: AllocationConfig,
        derivatives_by_symbol: Optional[Dict[str, Dict[int, FundingPoint]]] = None,
        ml_ranker: Optional[Any] = None,
    ):
        super().__init__(config)
        self.cfg = config
        self.allocation_cfg = allocation
        self.instrument_ids: List[InstrumentId] = [InstrumentId.from_str(x) for x in config.instrument_ids]
        self.bar_types: List[BarType] = [BarType.from_str(x) for x in config.bar_types]
        self.derivatives_by_symbol = derivatives_by_symbol or {}
        self.ml_ranker = ml_ranker

        self.instruments: Dict[InstrumentId, Instrument] = {}
        self.feature_engines: Dict[InstrumentId, StreamingFeatureEngine] = {
            iid: StreamingFeatureEngine(warmup_bars=min(55, config.warmup_bars)) for iid in self.instrument_ids
        }
        self.close_history: Dict[InstrumentId, Deque[float]] = {
            iid: deque(maxlen=CLOSE_WINDOW) for iid in self.instrument_ids
        }
        self.latest_snapshots: Dict[InstrumentId, FeatureSnapshot] = {}
        self.last_quotes: Dict[InstrumentId, Tuple[float, float]] = {}

        # Portfolio clock: one step per timestamp, complete once every symbol has reported
        self._step_ts: int = 0
        self._step_marked: bool = True
        self._bar_steps: int = 0
        self._rebalance_due: bool = False

        self._initial_equity: float = 0.0
        self._equity_monitor = EquityMonitor(config.max_drawdown_pct, max_daily_loss_pct=float("inf"))
        self.kill_switch_active: bool = False
        self.kill_switch_reason: str = ""

        # Analytics & Attribution
        self.rebalance_count: int = 0
        self.equity_history: List[Tuple[int, float, float]] = []
        self.completed_trades: List[Dict[str, Any]] = []
        self.pnl_by_symbol: Dict[str, float] = {}
        self.maker_fills: int = 0
        self.taker_fills: int = 0

    def on_start(self) -> None:
        for iid, bt in zip(self.instrument_ids, self.bar_types):
            inst = self.cache.instrument(iid)
            if inst is None:
                self.log.warning(f"Instrument {iid} missing from cache; skipping")
                continue
            self.instruments[iid] = inst
            self.subscribe_bars(bt)
            self.subscribe_quote_ticks(iid)

        self._initial_equity = self._get_portfolio_equity()
        self._equity_monitor.rebase(self._initial_equity)

    def on_stop(self) -> None:
        if not self._step_marked:
            self._mark_to_market()
        self._flatten_all()

    def on_quote_tick(self, tick: QuoteTick) -> None:
        self.last_quotes[tick.instrument_id] = (float(tick.bid_price), float(tick.ask_price))

    def on_order_filled(self, event: OrderFilled) -> None:
        if event.liquidity_side == LiquiditySide.MAKER:
            self.maker_fills += 1
        else:
            self.taker_fills += 1

    def on_position_closed(self, event: PositionClosed) -> None:
        realized = float(event.realized_pnl.as_double()) if event.realized_pnl is not None else 0.0
        sym = str(event.instrument_id.symbol)
        self.pnl_by_symbol[sym] = self.pnl_by_symbol.get(sym, 0.0) + realized
        self.completed_trades.append(
            {
                "symbol": sym,
                "side": "LONG" if event.entry == OrderSide.BUY else "SHORT",
                "entry_price": float(event.avg_px_open),
                "exit_price": float(event.avg_px_close),
                "realized_pnl": round(realized, 2),
                "ts_opened": int(event.ts_opened),
                "ts_closed": int(event.ts_closed),
            }
        )

    def on_bar(self, bar: Bar) -> None:
        iid = bar.bar_type.instrument_id
        if iid not in self.instruments:
            return

        ts = int(bar.ts_event)
        if ts > self._step_ts:
            self._begin_step(ts)

        snap = self.feature_engines[iid].update_bar(bar)
        self.latest_snapshots[iid] = snap
        self.close_history[iid].append(snap.close)

        if self._cross_section_complete(ts):
            self._mark_to_market()
            if self._rebalance_due and not self.kill_switch_active:
                self._rebalance_due = False
                self._rebalance_portfolio()

    def _begin_step(self, ts: int) -> None:
        """Advance the clock. A step some symbol never reported for still updates risk."""
        if not self._step_marked:
            self._mark_to_market()
        self._step_ts = ts
        self._step_marked = False
        self._bar_steps += 1
        since_warmup = self._bar_steps - self.cfg.warmup_bars
        if since_warmup >= 0 and since_warmup % self.cfg.rebalance_every_bars == 0:
            self._rebalance_due = True

    def _cross_section_complete(self, ts: int) -> bool:
        return all(
            iid in self.latest_snapshots and self.latest_snapshots[iid].ts_ns == ts
            for iid in self.instruments
        )

    def _mark_to_market(self) -> None:
        self._step_marked = True
        equity = self._get_portfolio_equity()
        breach = self._equity_monitor.update(equity, day=None)
        drawdown = self._equity_monitor.drawdown(equity)
        self.equity_history.append((self._step_ts, round(equity, 2), round(drawdown, 5)))
        if breach is not None and not self.kill_switch_active:
            self.kill_switch_active = True
            self.kill_switch_reason = f"Portfolio {breach.message[0].lower()}{breach.message[1:]}"
            self._flatten_all()

    def _flatten_all(self) -> None:
        for iid in self.instruments:
            self.cancel_all_orders(iid)
            self.close_all_positions(iid)

    def _rebalance_portfolio(self) -> None:
        equity = self._get_portfolio_equity()
        if equity <= 0:
            return

        ids = {str(iid.symbol): iid for iid in self.instruments}
        snapshots = {sym: self.latest_snapshots[iid] for sym, iid in ids.items()}
        closes = {sym: list(self.close_history[iid]) for sym, iid in ids.items()}
        allocation = allocate(
            snapshots,
            closes,
            self.allocation_cfg,
            drawdown=self._equity_monitor.drawdown(equity),
            funding=self._funding_at(snapshots),
            ml_scores=self._ml_scores(snapshots, closes),
        )
        if allocation is None:
            return

        self.rebalance_count += 1
        for sym, weight in allocation.weights.items():
            self.cancel_all_orders(ids[sym])
            self._trade_towards(ids[sym], weight, snapshots[sym].close, equity)

    def _funding_at(self, snapshots: Dict[str, FeatureSnapshot]) -> Dict[str, FundingPoint]:
        points = {
            sym: self.derivatives_by_symbol.get(sym, {}).get(snap.ts_ns)
            for sym, snap in snapshots.items()
        }
        return {sym: point for sym, point in points.items() if point is not None}

    def _ml_scores(
        self, snapshots: Dict[str, FeatureSnapshot], closes: Dict[str, List[float]],
    ) -> Optional[Dict[str, float]]:
        if self.ml_ranker is None or not self.ml_ranker.is_fitted:
            return None
        return self.ml_ranker.predict_universe(snapshots, closes)

    def _trade_towards(self, iid: InstrumentId, target_w: float, price: float, equity: float) -> None:
        """Submit the order that moves one position to its target weight, if it is worth it."""
        current_qty = self._get_signed_position_qty(iid)
        if target_w == 0.0:
            if current_qty:
                self.close_all_positions(iid)
            return
        if abs(target_w - current_qty * price / equity) < self.cfg.min_rebalance_delta_pct:
            return

        inst = self.instruments[iid]
        delta = target_w * equity / price - current_qty
        size = abs(delta) if self.cfg.is_crypto else float(int(abs(delta)))
        min_qty = float(inst.min_quantity) if inst.min_quantity is not None else 1.0
        if size < min_qty or float(inst.make_qty(size)) <= 0:
            return

        side = OrderSide.BUY if delta > 0 else OrderSide.SELL
        if self.cfg.use_maker_rebalance:
            bid, ask = self.last_quotes.get(iid, (price, price))
            offset = self.cfg.maker_offset_bps / 10_000.0
            limit_px = bid * (1.0 - offset) if side == OrderSide.BUY else ask * (1.0 + offset)
            order = self.order_factory.limit(
                instrument_id=iid,
                order_side=side,
                quantity=inst.make_qty(size),
                price=inst.make_price(limit_px),
                time_in_force=TimeInForce.GTC,
                post_only=True,
            )
        else:
            order = self.order_factory.market(
                instrument_id=iid,
                order_side=side,
                quantity=inst.make_qty(size),
                time_in_force=TimeInForce.GTC,
            )
        self.submit_order(order)

    def _get_signed_position_qty(self, iid: InstrumentId) -> float:
        total = 0.0
        for pos in self.cache.positions_open(instrument_id=iid):
            q = float(pos.quantity)
            if pos.side == PositionSide.LONG:
                total += q
            elif pos.side == PositionSide.SHORT:
                total -= q
        return total

    def _get_portfolio_equity(self) -> float:
        if not self.instruments:
            return self._initial_equity or 100_000.0
        sample_inst = next(iter(self.instruments.values()))
        account = self.portfolio.account(sample_inst.id.venue)
        if account is None:
            return self._initial_equity or 100_000.0
        bal = account.balance_total(sample_inst.quote_currency)
        total = float(bal.as_double()) if bal is not None else 0.0

        # Mark all open positions to latest close
        for iid in self.instruments:
            snap = self.latest_snapshots.get(iid)
            if snap is None:
                continue
            for pos in self.cache.positions_open(instrument_id=iid):
                qty = float(pos.quantity)
                entry = float(pos.avg_px_open)
                if pos.side == PositionSide.LONG:
                    total += (snap.close - entry) * qty
                elif pos.side == PositionSide.SHORT:
                    total += (entry - snap.close) * qty
        return total
