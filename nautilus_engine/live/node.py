"""
Live & Paper Trading Execution Layer for NautilusTrader.

Provides two production paths using the EXACT same strategies & StreamingFeatureEngine:
1. Native Nautilus `TradingNode` for Binance Spot/Futures (Testnet & Live)
2. Unified `PaperExecutionLedger` — real-time institutional paper matching engine
   with bid-ask spread crossing, maker/taker fees, cash/margin accounting,
   ATR trailing stops, and hard drawdown/daily-loss kill switches for BOTH
   Crypto (free Binance public WebSocket) and US Equities (free Alpaca IEX /
   Finnhub WebSocket / Yahoo fallback).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4
from typing import Any, Dict, List, Optional

from nautilus_trader.adapters.binance.common.enums import BinanceAccountType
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
    LoggingConfig,
    RiskEngineConfig,
    TradingNodeConfig,
)
from nautilus_trader.live.node import TradingNode

from nautilus_engine.config import (
    AssetClassType,
    CRYPTO_FUTURES_COSTS,
    ExecutionCostProfile,
    RiskGuardrailConfig,
    US_EQUITIES_COSTS,
    get_settings,
)
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.instruments import make_bar_type, make_instrument
from nautilus_engine.strategies.adaptive_regime_strategy import (
    AdaptiveRegimeConfig,
    AdaptiveRegimeStrategy,
)
from nautilus_engine.strategies.base import SignalDecision

logger = logging.getLogger(__name__)


def build_binance_trading_node(
    symbols: List[str],
    timeframe: str = "15m",
    testnet: bool = True,
    futures: bool = True,
) -> TradingNode:
    """
    Construct a native NautilusTrader live/testnet TradingNode for Binance
    wired with hard RiskEngine limits and AdaptiveRegimeStrategy.
    """
    settings = get_settings()
    account_type = BinanceAccountType.USDT_FUTURES if futures else BinanceAccountType.SPOT
    instrument_ids = tuple(f"{s.upper()}.BINANCE" for s in symbols)

    node_config = TradingNodeConfig(
        trader_id="INSTITUTIONAL-HFT-001",
        logging=LoggingConfig(log_level="INFO"),
        exec_engine=LiveExecEngineConfig(reconciliation=True),
        risk_engine=RiskEngineConfig(
            bypass=False,
            max_order_submit_rate="10/00:00:01",
            max_order_modify_rate="10/00:00:01",
        ),
        data_clients={
            "BINANCE": BinanceDataClientConfig(
                api_key=settings.binance_api_key or None,
                api_secret=settings.binance_api_secret or None,
                account_type=account_type,
                testnet=testnet,
                instrument_provider=InstrumentProviderConfig(load_ids=frozenset(instrument_ids)),
            ),
        },
        exec_clients={
            "BINANCE": BinanceExecClientConfig(
                api_key=settings.binance_api_key or None,
                api_secret=settings.binance_api_secret or None,
                account_type=account_type,
                testnet=testnet,
                instrument_provider=InstrumentProviderConfig(load_ids=frozenset(instrument_ids)),
            ),
        },
    )

    node = TradingNode(config=node_config)
    node.add_data_client_factory("BINANCE", BinanceLiveDataClientFactory)
    node.add_exec_client_factory("BINANCE", BinanceLiveExecClientFactory)

    for sym in symbols:
        inst = make_instrument(sym, AssetClassType.CRYPTO, venue_name="BINANCE", use_futures_fees=futures)
        bar_type = make_bar_type(inst.id, timeframe=timeframe)
        strat_cfg = AdaptiveRegimeConfig(
            instrument_id=str(inst.id),
            bar_type=str(bar_type),
            allow_shorting=futures,
            max_daily_loss_pct=settings.risk.max_daily_loss_pct,
            max_drawdown_pct=settings.risk.max_drawdown_pct,
            max_position_notional_pct=settings.risk.max_position_notional_pct,
            risk_per_trade_pct=settings.risk.risk_per_trade_pct,
        )
        node.trader.add_strategy(AdaptiveRegimeStrategy(config=strat_cfg))

    node.build()
    return node


# =============================================================================
# UNIFIED INSTITUTIONAL PAPER EXECUTION LEDGER (CRYPTO + US EQUITIES)
# =============================================================================

@dataclass
class PaperPosition:
    id: str
    symbol: str
    side: str               # "LONG" | "SHORT"
    entry_price: float
    qty: float
    stop_loss: float
    take_profit: float
    initial_risk: float
    entry_time: str
    entry_fee: float
    unrealized_pnl: float = 0.0
    peak_price: float = 0.0
    trough_price: float = 0.0
    trailing_active: bool = False
    bars_held: int = 0
    reason: str = ""
    source: str = "unknown"
    entry_bar_ns: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "side": self.side,
            "entry_price": round(self.entry_price, 6),
            "size": round(self.qty, 6),
            "stop_loss": round(self.stop_loss, 6),
            "take_profit": round(self.take_profit, 6),
            "entry_time": self.entry_time,
            "unrealized_pnl": round(self.unrealized_pnl, 2),
            "trailing_active": self.trailing_active,
            "reason": self.reason,
            "source": self.source,
            "bars_held": self.bars_held,
        }


@dataclass
class PaperTrade:
    id: str
    symbol: str
    side: str
    entry_price: float
    exit_price: float
    qty: float
    gross_pnl: float
    fees: float
    net_pnl: float
    reason: str
    timestamp: str
    entry_time: str = ""
    entry_reason: str = ""
    source: str = "unknown"
    bars_held: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "side": self.side,
            "entry_price": round(self.entry_price, 6),
            "exit_price": round(self.exit_price, 6),
            "size": round(self.qty, 6),
            "gross_pnl": round(self.gross_pnl, 2),
            "fees": round(self.fees, 2),
            "pnl": round(self.net_pnl, 2),
            "reason": self.reason,
            "time": self.timestamp,
            "exit_time": self.timestamp,
            "entry_time": self.entry_time,
            "entry_reason": self.entry_reason,
            "source": self.source,
            "bars_held": self.bars_held,
        }


class PaperExecutionLedger:
    """
    Single unified institutional paper execution engine shared by Crypto and US Stocks.

    Replaces the 3 duplicated, spread-free paper loops in the legacy codebase with:
    - Proper cash & gross exposure accounting (no hidden 4x leverage)
    - Bid-ask half-spread + maker/taker fee deduction on every fill
    - Hard drawdown kill-switch, daily loss limit, consecutive-loss cooldown
    - Exact same StreamingFeatureEngine + AdaptiveRegimeStrategy signal rules
    """

    def __init__(
        self,
        asset_class: AssetClassType,
        initial_capital: float = 100_000.0,
        risk: Optional[RiskGuardrailConfig] = None,
        costs: Optional[ExecutionCostProfile] = None,
        allow_shorting: bool = True,
    ):
        self.asset_class = asset_class
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.peak_equity = initial_capital
        self.day_start_equity = initial_capital
        self.risk = risk or RiskGuardrailConfig()
        self.auto_risk_per_trade_pct = self.risk.risk_per_trade_pct
        self.costs = costs or (CRYPTO_FUTURES_COSTS if asset_class == AssetClassType.CRYPTO else US_EQUITIES_COSTS)
        self.allow_shorting = allow_shorting

        self.positions: Dict[str, PaperPosition] = {}   # 1 net position per symbol
        self.trades: List[PaperTrade] = []
        self.feature_engines: Dict[str, StreamingFeatureEngine] = {}
        self.last_snapshots: Dict[str, FeatureSnapshot] = {}
        self.last_prices: Dict[str, float] = {}
        self.equity_curve: List[Dict[str, Any]] = []

        self.total_fees: float = 0.0
        self.realized_pnl: float = 0.0
        self.consecutive_losses: int = 0
        self.cooldown_bars: Dict[str, int] = {}
        self.kill_switch_active: bool = False
        self.kill_switch_reason: str = ""
        self.auto_trade_enabled: bool = False
        self.last_quote_ns: Dict[str, int] = {}
        self.last_exit_ns: Dict[str, int] = {}
        self.last_block: Dict[str, str] = {}
        self._current_day: str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def get_engine(self, symbol: str) -> StreamingFeatureEngine:
        sym = symbol.upper()
        if sym not in self.feature_engines:
            self.feature_engines[sym] = StreamingFeatureEngine(warmup_bars=55)
        return self.feature_engines[sym]

    def total_unrealized_pnl(self) -> float:
        return sum(p.unrealized_pnl for p in self.positions.values())

    def total_equity(self) -> float:
        return self.cash + self.total_unrealized_pnl()

    def gross_exposure(self) -> float:
        return sum(p.qty * self.last_prices.get(p.symbol, p.entry_price) for p in self.positions.values())

    def drawdown_pct(self) -> float:
        eq = self.total_equity()
        if self.peak_equity <= 0:
            return 0.0
        return max(0.0, (self.peak_equity - eq) / self.peak_equity)

    def daily_pnl_pct(self) -> float:
        if self.day_start_equity <= 0:
            return 0.0
        return (self.total_equity() - self.day_start_equity) / self.day_start_equity

    def trigger_kill_switch(self, reason: str = "Manual Kill Switch") -> List[PaperTrade]:
        self.kill_switch_active = True
        self.kill_switch_reason = reason
        self.auto_trade_enabled = False
        closed: List[PaperTrade] = []
        for sym in list(self.positions.keys()):
            px = self.last_prices.get(sym, self.positions[sym].entry_price)
            tr = self.close_position(sym, px, reason=f"KILL_SWITCH: {reason}")
            if tr is not None:
                closed.append(tr)
        return closed

    def reset_kill_switch(self) -> None:
        self.kill_switch_active = False
        self.kill_switch_reason = ""
        self.auto_trade_enabled = False
        self.consecutive_losses = 0
        self.cooldown_bars.clear()

    def _fill_price(self, mid_price: float, side: str) -> float:
        """Apply realistic half-spread crossing (buy at ask, sell at bid)."""
        spread_mult = self.costs.half_spread_bps / 10_000.0
        return mid_price * (1.0 + spread_mult) if side == "BUY" else mid_price * (1.0 - spread_mult)

    def _check_risk_guardrails(self) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        eq = self.total_equity()
        if today != self._current_day:
            self._current_day = today
            self.day_start_equity = eq
        if eq > self.peak_equity:
            self.peak_equity = eq

        dd = self.drawdown_pct()
        if dd >= self.risk.max_drawdown_pct and not self.kill_switch_active:
            self.trigger_kill_switch(f"Max drawdown {dd:.2%} >= {self.risk.max_drawdown_pct:.2%}")
        elif -self.daily_pnl_pct() >= self.risk.max_daily_loss_pct and not self.kill_switch_active:
            self.trigger_kill_switch(f"Daily loss {-self.daily_pnl_pct():.2%} >= {self.risk.max_daily_loss_pct:.2%}")

    def on_quote(self, symbol: str, price: float, ts_ns: int) -> bool:
        """Mark positions and protect them intrabar without committing a candle.

        An exchange's cumulative high/low can predate a manual entry or a
        trailing stop. Use the current price here and the range on bar close.
        """
        sym = symbol.upper()
        last = self.last_snapshots.get(sym)
        if (last and ts_ns <= last.ts_ns) or ts_ns < self.last_quote_ns.get(sym, 0):
            return False
        self.last_quote_ns[sym] = ts_ns
        self.last_prices[sym] = price
        if sym in self.positions:
            atr = last.atr_14 if last else price * 0.001
            self._manage_open_position(sym, price, price, price, atr, completed=False)
            self._check_risk_guardrails()
        return True

    def on_bar(
        self,
        symbol: str,
        open_: float,
        high: float,
        low: float,
        close: float,
        volume: float,
        ts_ns: int,
        evaluate_fn=None,
        *,
        history_only: bool = False,
        signal_snapshot: Optional[FeatureSnapshot] = None,
    ) -> Dict[str, Any]:
        """Commit a completed candle exactly once. History only seeds indicators."""
        sym = symbol.upper()
        last = self.last_snapshots.get(sym)
        decision = SignalDecision(direction=0, confidence=0.0, stop_atr_mult=2.0, tp_atr_mult=3.0)
        if (last and ts_ns <= last.ts_ns) or ts_ns < self.last_quote_ns.get(sym, 0):
            return {"symbol": sym, "snapshot": last, "decision": decision, "ignored": True}

        snap = self.get_engine(sym).update_ohlcv(open_, high, low, close, volume, ts_ns)
        self.last_snapshots[sym] = snap
        self.last_prices[sym] = close
        self.last_quote_ns[sym] = ts_ns
        if history_only:
            return {"symbol": sym, "snapshot": snap, "decision": decision,
                    "equity": self.total_equity(), "status": "history"}

        pos = self.positions.get(sym)
        if pos:
            # The first partial candle of a manual entry can include prices
            # from before the fill. Do not apply those extremes retroactively.
            partial = ts_ns <= pos.entry_bar_ns
            self._manage_open_position(
                sym, close, close if partial else high, close if partial else low,
                snap.atr_14, completed=not partial,
            )
        self._check_risk_guardrails()

        # A loss starts a full cooldown *after* the exit candle. Keep ticking
        # on distinct native closes even when entries are paused.
        exited = self.last_exit_ns.get(sym) == ts_ns
        cd = self.cooldown_bars.get(sym, 0)
        if cd and not exited:
            self.cooldown_bars[sym] = cd - 1
        candidate = signal_snapshot or snap
        if self.kill_switch_active:
            status, reason = "halted", self.kill_switch_reason
        elif exited:
            status, reason = "closed", "Position closed on this candle"
        elif sym in self.positions:
            status, reason = "holding", "Managing open position"
        elif not self.auto_trade_enabled:
            status, reason = "paused", "Automatic entries paused"
        elif cd:
            status, reason = "cooldown", f"Post-loss cooldown · {cd - 1} bars left"
        elif evaluate_fn is None:
            status, reason = "waiting", "Waiting for a completed signal candle"
        elif not candidate.initialized:
            status, reason = "warming", "Warming up indicators"
        else:
            decision = evaluate_fn(candidate)
            if not decision.direction:
                status, reason = "waiting", decision.reason or "No setup"
            elif self.open_position(sym, decision, candidate, source="auto") is None:
                status, reason = "blocked", self.last_block[sym]
            else:
                status, reason = "entered", decision.reason

        eq = round(self.total_equity(), 2)
        ts_sec = int(ts_ns // 1_000_000_000) if ts_ns > 0 else int(datetime.now(timezone.utc).timestamp())
        self.equity_curve.append({"time": ts_sec, "equity": eq, "drawdown_pct": round(self.drawdown_pct() * 100.0, 3)})
        if len(self.equity_curve) > 500:
            self.equity_curve = self.equity_curve[-500:]

        return {
            "symbol": sym, "snapshot": snap, "decision": decision, "equity": eq,
            "status": status, "reason": reason,
        }

    def open_position(
        self,
        symbol: str,
        decision: SignalDecision,
        snap: FeatureSnapshot,
        *,
        source: str = "manual",
    ) -> Optional[PaperPosition]:
        sym = symbol.upper()
        self.last_block.pop(sym, None)
        if sym in self.positions or self.kill_switch_active:
            self.last_block[sym] = "Kill switch active" if self.kill_switch_active else "Position already open"
            return None
        if decision.direction == -1 and not self.allow_shorting:
            self.last_block[sym] = "Short entries disabled"
            return None

        eq = self.total_equity()
        if eq <= 0:
            self.last_block[sym] = "No available equity"
            return None

        # Gross exposure cap
        if self.gross_exposure() >= eq * self.risk.max_total_exposure_pct:
            self.last_block[sym] = "Gross exposure limit reached"
            return None

        atr = max(snap.atr_14, snap.close * 0.001)
        stop_dist = atr * decision.stop_atr_mult
        tp_dist = atr * decision.tp_atr_mult

        # Institutional Fee-Edge Gate
        rt_cost_bps = (self.costs.taker_fee * 2.0) * 10_000.0 + (self.costs.half_spread_bps * 2.0)
        expected_tp_bps = (tp_dist / max(snap.close, 1e-9)) * 10_000.0
        if expected_tp_bps < rt_cost_bps * self.risk.min_reward_to_cost_ratio:
            self.last_block[sym] = (
                f"Target {expected_tp_bps:.1f} bps below cost threshold "
                f"{rt_cost_bps * self.risk.min_reward_to_cost_ratio:.1f} bps"
            )
            return None

        risk_pct = self.auto_risk_per_trade_pct if source == "auto" else self.risk.risk_per_trade_pct
        risk_dollars = eq * risk_pct * max(0.1, min(1.0, decision.size_scale))
        qty_risk = risk_dollars / max(stop_dist, 1e-9)
        avail_notional = max(0.0, eq * self.risk.max_total_exposure_pct - self.gross_exposure())
        max_notional = min(eq * self.risk.max_position_notional_pct, avail_notional)
        qty_notional = max_notional / max(snap.close, 1e-9)
        qty = min(qty_risk, qty_notional)
        if self.asset_class == AssetClassType.EQUITIES:
            qty = float(int(qty))
        if qty <= 0:
            self.last_block[sym] = "Size below one tradable unit"
            return None

        side = "LONG" if decision.direction == 1 else "SHORT"
        fill_px = self._fill_price(snap.close, "BUY" if side == "LONG" else "SELL")
        entry_fee = fill_px * qty * self.costs.taker_fee
        self.cash -= entry_fee
        self.total_fees += entry_fee

        pos = PaperPosition(
            id=f"{sym}-{uuid4().hex}",
            symbol=sym,
            side=side,
            entry_price=fill_px,
            qty=qty,
            stop_loss=fill_px - stop_dist if side == "LONG" else fill_px + stop_dist,
            take_profit=fill_px + tp_dist if side == "LONG" else fill_px - tp_dist,
            initial_risk=stop_dist,
            entry_time=datetime.now(timezone.utc).isoformat(),
            entry_fee=entry_fee,
            peak_price=fill_px,
            trough_price=fill_px,
            reason=decision.reason,
            source=source,
            entry_bar_ns=self.last_quote_ns.get(sym, snap.ts_ns),
        )
        self.positions[sym] = pos
        return pos

    def _manage_open_position(
        self, sym: str, close: float, high: float, low: float, atr: float, *, completed: bool,
    ) -> None:
        pos = self.positions.get(sym)
        if pos is None:
            return

        if completed:
            pos.bars_held += 1
        atr = max(atr, close * 0.001)
        rt_mult = (self.costs.taker_fee * 2.0) + (self.costs.half_spread_bps * 2.0 / 10_000.0)

        if pos.side == "LONG":
            pos.unrealized_pnl = (close - pos.entry_price) * pos.qty
            pos.peak_price = max(pos.peak_price, high)

            if low <= pos.stop_loss:
                self.close_position(sym, min(close, pos.stop_loss), reason="STOP_LOSS")
                return
            if high >= pos.take_profit:
                self.close_position(sym, max(close, pos.take_profit), reason="TAKE_PROFIT")
                return
            if completed and pos.initial_risk > 0 and (pos.peak_price - pos.entry_price) >= pos.initial_risk:
                pos.trailing_active = True
                be = pos.entry_price * (1.0 + rt_mult)
                trail = pos.peak_price - atr * 1.8
                pos.stop_loss = max(pos.stop_loss, be, trail)
        else:
            pos.unrealized_pnl = (pos.entry_price - close) * pos.qty
            pos.trough_price = min(pos.trough_price, low)

            if high >= pos.stop_loss:
                self.close_position(sym, max(close, pos.stop_loss), reason="STOP_LOSS")
                return
            if low <= pos.take_profit:
                self.close_position(sym, min(close, pos.take_profit), reason="TAKE_PROFIT")
                return
            if completed and pos.initial_risk > 0 and (pos.entry_price - pos.trough_price) >= pos.initial_risk:
                pos.trailing_active = True
                be = pos.entry_price * (1.0 - rt_mult)
                trail = pos.trough_price + atr * 1.8
                pos.stop_loss = min(pos.stop_loss, be, trail)

        if completed and pos.bars_held >= 96:
            self.close_position(sym, close, reason="TIME_STOP")

    def close_position(self, symbol: str, market_price: float, reason: str = "MANUAL") -> Optional[PaperTrade]:
        sym = symbol.upper()
        pos = self.positions.pop(sym, None)
        if pos is None:
            return None

        exit_px = self._fill_price(market_price, "SELL" if pos.side == "LONG" else "BUY")
        gross = (exit_px - pos.entry_price) * pos.qty if pos.side == "LONG" else (pos.entry_price - exit_px) * pos.qty
        exit_fee = exit_px * pos.qty * self.costs.taker_fee
        self.cash += gross - exit_fee
        self.total_fees += exit_fee

        total_trade_fees = pos.entry_fee + exit_fee
        net = gross - total_trade_fees
        self.realized_pnl += net
        self.last_exit_ns[sym] = self.last_quote_ns.get(sym, 0)

        if net < 0:
            self.consecutive_losses += 1
            self.cooldown_bars[sym] = self.risk.cooldown_bars_after_loss
        else:
            self.consecutive_losses = 0

        tr = PaperTrade(
            id=pos.id,
            symbol=sym,
            side=pos.side,
            entry_price=pos.entry_price,
            exit_price=exit_px,
            qty=pos.qty,
            gross_pnl=gross,
            fees=total_trade_fees,
            net_pnl=net,
            reason=reason,
            timestamp=datetime.now(timezone.utc).isoformat(),
            entry_time=pos.entry_time,
            source=pos.source,
            entry_reason=pos.reason,
            bars_held=pos.bars_held,
        )
        self.trades.append(tr)
        return tr

    def stats_dict(self) -> Dict[str, Any]:
        eq = self.total_equity()
        wins = [t for t in self.trades if t.net_pnl > 0]
        losses = [t for t in self.trades if t.net_pnl < 0]
        n = len(self.trades)
        win_rate = (len(wins) / n * 100.0) if n > 0 else 0.0
        gp = sum(t.net_pnl for t in wins)
        gl = abs(sum(t.net_pnl for t in losses))
        pf = (gp / gl) if gl > 1e-9 else (gp if gp > 0 else 0.0)

        return {
            "capital": round(eq, 2),
            "cash": round(self.cash, 2),
            "initial_capital": round(self.initial_capital, 2),
            "total_pnl": round(eq - self.initial_capital, 2),
            "realized_pnl": round(self.realized_pnl, 2),
            "unrealized_pnl": round(self.total_unrealized_pnl(), 2),
            "total_fees": round(self.total_fees, 2),
            "gross_exposure": round(self.gross_exposure(), 2),
            "drawdown_pct": round(self.drawdown_pct() * 100.0, 2),
            "daily_pnl_pct": round(self.daily_pnl_pct() * 100.0, 2),
            "total_trades": n,
            "win_rate": round(win_rate, 1),
            "profit_factor": round(pf, 2),
            "open_positions": len(self.positions),
            "auto_trade_enabled": self.auto_trade_enabled,
            "kill_switch_active": self.kill_switch_active,
            "kill_switch_reason": self.kill_switch_reason,
            "max_drawdown_limit_pct": round(self.risk.max_drawdown_pct * 100.0, 1),
            "max_daily_loss_limit_pct": round(self.risk.max_daily_loss_pct * 100.0, 1),
        }
