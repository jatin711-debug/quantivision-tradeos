"""
Institutional Multi-Asset Cross-Sectional Portfolio Strategy on NautilusTrader.

Runs across an entire basket of symbols simultaneously inside ONE NautilusTrader
Strategy & unified margin account:
- Per-symbol compiled O(1) StreamingFeatureEngine
- Multi-Factor Cross-Sectional Ranking:
    * Volatility-adjusted momentum & EMA50 trend strength
    * Linear-regression trend smoothness (slope * R^2 * efficiency ratio)
    * Optional crypto perpetual funding-rate carry tilt
- Breadth-Adaptive Net Exposure (bull tilt in broad uptrends, bear tilt in
  downtrends, market-neutral 50/50 in choppy/mixed regimes)
- Inverse-Volatility Risk Parity Weighting + Turnover Deadband (prevents fee churn)
- Portfolio-level Max Drawdown Kill Switch + Maker/Limit or Market execution
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Tuple

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar, BarType, QuoteTick
from nautilus_trader.model.enums import LiquiditySide, OrderSide, PositionSide, TimeInForce
from nautilus_trader.model.events import OrderFilled, PositionClosed
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.trading.strategy import Strategy

from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine


class CrossSectionalPortfolioConfig(StrategyConfig, frozen=True):
    """Configuration for multi-asset CrossSectionalAlphaStrategy."""

    instrument_ids: Tuple[str, ...]
    bar_types: Tuple[str, ...]
    venue_name: str = "XNAS"
    is_crypto: bool = False
    warmup_bars: int = 65

    # Cross-Sectional Selection & Rebalancing
    top_k_long: int = 3
    bottom_k_short: int = 2
    allow_shorting: bool = True
    rebalance_every_bars: int = 5           # e.g., 5 daily bars (weekly) or 12 4h bars (48h)
    target_gross_exposure: float = 0.95     # Max gross notional / equity
    target_annual_vol: float = 0.14         # Institutional volatility targeting (14% ann vol)
    max_single_weight: float = 0.30         # Max 30% in any one asset
    min_rebalance_delta_pct: float = 0.05   # Turnover deadband: ignore tiny <5% weight tweaks

    # Execution & Graduated Risk Controls
    use_maker_rebalance: bool = False
    maker_offset_bps: float = 0.5
    ml_blend_weight: float = 0.45           # Blend weight for PurgedCrossSectionalRanker when provided
    derisk_dd_level_1: float = 0.06         # Cut exposure to 60% at 6% DD
    derisk_dd_level_2: float = 0.10         # Cut exposure to 30% at 10% DD
    max_drawdown_pct: float = 0.20          # Hard portfolio kill switch at 20% DD


class CrossSectionalAlphaStrategy(Strategy):
    """
    Multi-asset cross-sectional long/short inverse-volatility NautilusTrader Strategy.
    Uses Jegadeesh-Titman medium-term skip-window momentum + optional Purged ML
    Cross-Sectional Ranker + volatility targeting + graduated drawdown de-risking.
    """

    def __init__(
        self,
        config: CrossSectionalPortfolioConfig,
        derivatives_by_symbol: Optional[Dict[str, Dict[int, Tuple[float, float, float]]]] = None,
        ml_ranker: Optional[Any] = None,
    ):
        super().__init__(config)
        self.cfg = config
        self.instrument_ids: List[InstrumentId] = [InstrumentId.from_str(x) for x in config.instrument_ids]
        self.bar_types: List[BarType] = [BarType.from_str(x) for x in config.bar_types]
        self.derivatives_by_symbol = derivatives_by_symbol or {}
        self.ml_ranker = ml_ranker

        self.instruments: Dict[InstrumentId, Instrument] = {}
        self.feature_engines: Dict[InstrumentId, StreamingFeatureEngine] = {
            iid: StreamingFeatureEngine(warmup_bars=min(55, config.warmup_bars)) for iid in self.instrument_ids
        }
        self.close_history: Dict[InstrumentId, Deque[float]] = {
            iid: deque(maxlen=130) for iid in self.instrument_ids
        }
        self.latest_snapshots: Dict[InstrumentId, FeatureSnapshot] = {}
        self.last_quotes: Dict[InstrumentId, Tuple[float, float]] = {}

        # Synchronous bar-clock tracking across symbols
        self._last_ts_ns: int = 0
        self._bar_steps: int = 0
        self._rebalance_count: int = 0
        self._initial_equity: float = 0.0
        self._peak_equity: float = 0.0
        self._current_dd_pct: float = 0.0
        self._kill_switch_active: bool = False
        self._kill_switch_reason: str = ""

        # Analytics & Attribution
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
        self._peak_equity = self._initial_equity

    def on_stop(self) -> None:
        for iid in self.instruments:
            self.cancel_all_orders(iid)
            self.close_all_positions(iid)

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
                "side": str(event.entry),
                "entry_price": float(event.avg_px_open),
                "exit_price": float(event.avg_px_close),
                "realized_pnl": round(realized, 2),
                "ts_opened": int(event.ts_opened),
                "ts_closed": int(event.ts_closed),
            }
        )

    def on_bar(self, bar: Bar) -> None:
        iid = bar.bar_type.instrument_id
        if iid not in self.feature_engines:
            return

        snap = self.feature_engines[iid].update_bar(bar)
        self.latest_snapshots[iid] = snap
        self.close_history[iid].append(snap.close)

        # Advance portfolio clock once per unique timestamp across the universe
        ts = int(bar.ts_event)
        if ts > self._last_ts_ns:
            self._last_ts_ns = ts
            self._bar_steps += 1

            equity = self._get_portfolio_equity()
            if self._initial_equity <= 0 and equity > 0:
                self._initial_equity = equity
                self._peak_equity = equity
            if equity > self._peak_equity:
                self._peak_equity = equity

            dd_pct = (
                max(0.0, (self._peak_equity - equity) / self._peak_equity)
                if self._peak_equity > 0
                else 0.0
            )
            self._current_dd_pct = dd_pct
            self.equity_history.append((ts, round(equity, 2), round(dd_pct, 5)))

            if dd_pct >= self.cfg.max_drawdown_pct and not self._kill_switch_active:
                self._kill_switch_active = True
                self._kill_switch_reason = (
                    f"Portfolio max drawdown breached ({dd_pct:.2%} >= {self.cfg.max_drawdown_pct:.2%})"
                )
                for inst_id in self.instruments:
                    self.cancel_all_orders(inst_id)
                    self.close_all_positions(inst_id)
                return

            if (
                not self._kill_switch_active
                and self._bar_steps >= self.cfg.warmup_bars
                and (self._bar_steps - self.cfg.warmup_bars) % self.cfg.rebalance_every_bars == 0
            ):
                self._rebalance_portfolio(equity)

    def _compute_alpha_score(self, iid: InstrumentId, snap: FeatureSnapshot) -> float:
        """
        Institutional Cross-Sectional Factor Score:
          1. Jegadeesh-Titman medium-term skip-window momentum (avoids 1-week reversal!)
          2. Structural macro trend (price vs EMA50/EMA200)
          3. Trend smoothness (R^2 * slope / vol)
          4. Perpetual funding carry tilt (crypto)
        """
        closes = self.close_history[iid]
        vol = max(snap.realized_vol_20, 0.004)
        atr_pct = max(snap.atr_pct, 0.004)

        # Medium-term skip-5-bar momentum (60-bar & 120-bar) -> immune to short-term reversal
        if len(closes) >= 65:
            r_60_skip5 = (closes[-6] / max(closes[-65], 1e-9)) - 1.0
        elif len(closes) >= 25:
            r_60_skip5 = (closes[-4] / max(closes[0], 1e-9)) - 1.0
        else:
            r_60_skip5 = 0.0

        r_120_skip5 = (
            ((closes[-6] / max(closes[0], 1e-9)) - 1.0)
            if len(closes) >= 120
            else r_60_skip5
        )

        # Risk-adjusted medium-term Sharpe momentum
        jt_mom = (0.60 * r_60_skip5 + 0.40 * r_120_skip5) / (vol * math.sqrt(60.0))

        # Structural trend confirmation
        ema200_dist = (snap.close - snap.ema_200) / max(snap.ema_200, 1e-9)
        macro_trend = (snap.price_vs_ema50 / atr_pct) * 0.25 + (ema200_dist / atr_pct) * 0.20
        smooth_trend = (snap.linreg_slope_pct / atr_pct) * max(0.05, snap.linreg_r2) * 1.5

        # Penalize extreme short-term overextension (wait for pullback instead of buying spike)
        short_rev_guard = -0.35 * max(-2.5, min(2.5, snap.return_zscore_20))

        # Optional crypto funding carry tilt
        carry_score = 0.0
        sym = str(iid.symbol)
        deriv_map = self.derivatives_by_symbol.get(sym)
        if deriv_map:
            f_ann, f_z, _ = deriv_map.get(snap.ts_ns, (0.0, 0.0, 0.0))
            carry_score = -0.18 * max(-2.5, min(2.5, f_z)) - 0.006 * max(-60.0, min(60.0, f_ann))

        return float(jt_mom + macro_trend + smooth_trend + short_rev_guard + carry_score)

    def _rebalance_portfolio(self, equity: float) -> None:
        if equity <= 0:
            return

        raw_ready: List[Tuple[InstrumentId, FeatureSnapshot, float, float]] = []
        for iid, snap in self.latest_snapshots.items():
            if not snap.initialized or iid not in self.instruments:
                continue
            score = self._compute_alpha_score(iid, snap)
            vol = max(snap.realized_vol_20, snap.atr_pct * 0.5, 0.004)
            if math.isfinite(score) and math.isfinite(vol):
                raw_ready.append((iid, snap, score, vol))

        if len(raw_ready) < 2:
            return

        # Optional Purged ML Cross-Sectional Ranker Blend
        if self.ml_ranker is not None and getattr(self.ml_ranker, "is_fitted", False):
            snaps_by_sym = {str(iid.symbol): snap for iid, snap, _, _ in raw_ready}
            closes_by_sym = {str(iid.symbol): list(self.close_history[iid]) for iid, _, _, _ in raw_ready}
            ml_scores = self.ml_ranker.predict_universe(snaps_by_sym, closes_by_sym)

            # Z-score institutional factor scores across universe before blending
            f_vals = [x[2] for x in raw_ready]
            f_mean = sum(f_vals) / len(f_vals)
            f_std = math.sqrt(sum((v - f_mean) ** 2 for v in f_vals) / len(f_vals))
            w_ml = max(0.0, min(1.0, self.cfg.ml_blend_weight))

            ready: List[Tuple[InstrumentId, FeatureSnapshot, float, float]] = []
            for iid, snap, f_score, vol in raw_ready:
                f_z = (f_score - f_mean) / f_std if f_std > 1e-9 else 0.0
                ml_z = ml_scores.get(str(iid.symbol), 0.0)
                blended = (1.0 - w_ml) * f_z + w_ml * ml_z
                # Keep sign scale consistent with institutional selection thresholds
                ready.append((iid, snap, blended, vol))
        else:
            ready = raw_ready

        # Cancel any stale unfilled rebalance limit orders before placing fresh targets
        for iid in self.instruments:
            self.cancel_all_orders(iid)

        # 1. Volatility Targeting: automatically scale down into cash during volatility spikes!
        avg_bar_vol = sum(x[3] for x in ready) / len(ready)
        bars_yr = 2190.0 if self.cfg.is_crypto else 252.0
        est_ann_vol = avg_bar_vol * math.sqrt(bars_yr) * 0.72  # diversification factor across basket
        vol_scale = min(1.0, self.cfg.target_annual_vol / max(est_ann_vol, 0.05))

        # 2. Graduated Drawdown De-Risking (preserves capital without permanent lock-out!)
        dd_scale = 1.0
        if self._current_dd_pct >= self.cfg.derisk_dd_level_2:
            dd_scale = 0.30
        elif self._current_dd_pct >= self.cfg.derisk_dd_level_1:
            dd_scale = 0.60

        effective_gross = self.cfg.target_gross_exposure * vol_scale * dd_scale

        # 3. Cross-sectional market breadth determines Long/Short net tilt
        bull_count = sum(1 for _, s, _, _ in ready if s.close > s.ema_50)
        breadth = bull_count / len(ready)

        if not self.cfg.allow_shorting:
            long_budget = effective_gross
            short_budget = 0.0
        elif breadth >= 0.55:
            # Broad bull regime: ride leaders long, keep light defensive hedge on broken laggards
            long_budget = effective_gross * 0.85
            short_budget = effective_gross * 0.15
        elif breadth <= 0.35:
            # Broad bear regime: tilt short on broken laggards, stay mostly cash/defensive on longs
            long_budget = effective_gross * 0.20
            short_budget = effective_gross * 0.80
        else:
            # Mixed regime: balanced market-neutral 55/45
            long_budget = effective_gross * 0.55
            short_budget = effective_gross * 0.45

        # Sort descending by composite institutional factor score
        ready.sort(key=lambda x: x[2], reverse=True)

        # Select Top-K longs strictly above EMA50 (never catch falling knives in a bear market)
        long_candidates = [x for x in ready[: self.cfg.top_k_long] if x[2] > 0.25 and x[1].close > x[1].ema_50]
        selected_long_ids = {x[0] for x in long_candidates}

        # Select Bottom-K shorts strictly below BOTH EMA50 and EMA200 (only short true downtrends)
        short_candidates = []
        if short_budget > 0 and self.cfg.bottom_k_short > 0:
            tail = [x for x in reversed(ready) if x[0] not in selected_long_ids]
            short_candidates = [
                x for x in tail[: self.cfg.bottom_k_short]
                if x[2] < -0.35 and x[1].close < x[1].ema_50 and x[1].close < x[1].ema_200
            ]

        # Inverse-Volatility Risk Parity weights
        target_weights: Dict[InstrumentId, float] = {iid: 0.0 for iid in self.instruments}

        if long_candidates:
            inv_vols = [1.0 / x[3] for x in long_candidates]
            iv_sum = sum(inv_vols)
            for (iid, _, _, _), iv in zip(long_candidates, inv_vols):
                w = min(self.cfg.max_single_weight, long_budget * (iv / iv_sum))
                target_weights[iid] = w

        if short_candidates:
            inv_vols = [1.0 / x[3] for x in short_candidates]
            iv_sum = sum(inv_vols)
            for (iid, _, _, _), iv in zip(short_candidates, inv_vols):
                w = min(self.cfg.max_single_weight, short_budget * (iv / iv_sum))
                target_weights[iid] = -w

        # Execute delta orders respecting turnover deadband
        self._rebalance_count += 1
        for iid, target_w in target_weights.items():
            snap = self.latest_snapshots.get(iid)
            inst = self.instruments.get(iid)
            if snap is None or inst is None or snap.close <= 0:
                continue

            cur_signed_qty = self._get_signed_position_qty(iid)
            cur_w = (cur_signed_qty * snap.close) / max(equity, 1e-9)

            # Turnover deadband (always allow flattening to 0 when dropped from top/bottom K)
            if target_w != 0.0 and abs(target_w - cur_w) < self.cfg.min_rebalance_delta_pct:
                continue

            if target_w == 0.0:
                if abs(cur_signed_qty) > 0:
                    self.close_all_positions(iid)
                continue

            target_signed_qty = (target_w * equity) / snap.close
            delta_qty = target_signed_qty - cur_signed_qty
            abs_delta = abs(delta_qty)

            min_qty = float(inst.min_quantity) if inst.min_quantity is not None else 1.0
            if not self.cfg.is_crypto:
                abs_delta = float(int(abs_delta))
            if abs_delta < min_qty:
                continue

            qty_obj = inst.make_qty(abs_delta)
            if float(qty_obj) <= 0:
                continue

            side = OrderSide.BUY if delta_qty > 0 else OrderSide.SELL

            if self.cfg.use_maker_rebalance:
                bid, ask = self.last_quotes.get(iid, (snap.close, snap.close))
                offset = self.cfg.maker_offset_bps / 10_000.0
                limit_px = bid * (1.0 - offset) if side == OrderSide.BUY else ask * (1.0 + offset)
                order = self.order_factory.limit(
                    instrument_id=iid,
                    order_side=side,
                    quantity=qty_obj,
                    price=inst.make_price(limit_px),
                    time_in_force=TimeInForce.GTC,
                    post_only=True,
                )
            else:
                order = self.order_factory.market(
                    instrument_id=iid,
                    order_side=side,
                    quantity=qty_obj,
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
