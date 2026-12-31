"""
Multi-Asset Portfolio Backtest Runner on NautilusTrader.

Simulates an entire basket of Crypto or US Equities simultaneously in ONE
NautilusTrader BacktestEngine with shared margin, realistic fees/spreads/latency,
and per-symbol P&L attribution.
"""

from __future__ import annotations

import logging
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from nautilus_trader.backtest.config import BacktestEngineConfig
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.models import FillModel, LatencyModel, MakerTakerFeeModel
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD, USDT
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money

from nautilus_engine.backtest.runner import BARS_PER_YEAR_CRYPTO, BARS_PER_YEAR_EQUITIES
from nautilus_engine.config import AssetClassType, BacktestSettings
from nautilus_engine.data.catalog import ohlcv_to_nautilus_bars, ohlcv_to_quote_ticks
from nautilus_engine.instruments import make_instrument
from nautilus_engine.strategies.cross_sectional_portfolio import (
    CrossSectionalAlphaStrategy,
    CrossSectionalPortfolioConfig,
)

logger = logging.getLogger(__name__)


@dataclass
class PortfolioBacktestReport:
    """Institutional multi-asset portfolio tear-sheet."""

    asset_class: str
    symbols: List[str]
    timeframe: str
    initial_capital: float
    final_equity: float
    total_return_pct: float
    annualized_return_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown_pct: float
    volatility_annual_pct: float
    total_trades: int
    win_rate_pct: float
    profit_factor: float
    total_commissions: float
    maker_fills: int
    taker_fills: int
    rebalance_count: int
    kill_switch_triggered: bool
    kill_switch_reason: str
    pnl_by_symbol: Dict[str, float] = field(default_factory=dict)
    equity_curve: List[Dict[str, Any]] = field(default_factory=list)
    trades: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def format_summary(self) -> str:
        lines = [
            "=" * 72,
            f"NAUTILUS MULTI-ASSET PORTFOLIO REPORT | {self.asset_class.upper()} ({len(self.symbols)} symbols) [{self.timeframe}]",
            f"Universe: {', '.join(self.symbols)}",
            "=" * 72,
            f"Initial Capital:      ${self.initial_capital:,.2f}",
            f"Final Equity:         ${self.final_equity:,.2f}",
            f"Total Return:         {self.total_return_pct:+.2f}%",
            f"Annualized Return:    {self.annualized_return_pct:+.2f}%",
            f"Sharpe / Sortino:     {self.sharpe_ratio:.2f} / {self.sortino_ratio:.2f}",
            f"Calmar / Max DD:      {self.calmar_ratio:.2f} / {self.max_drawdown_pct:.2f}%",
            f"Annual Volatility:    {self.volatility_annual_pct:.2f}%",
            "-" * 72,
            f"Closed Positions:     {self.total_trades} (Win Rate: {self.win_rate_pct:.1f}%, PF: {self.profit_factor:.2f})",
            f"Rebalances:           {self.rebalance_count} | Maker / Taker Fills: {self.maker_fills} / {self.taker_fills}",
            f"Total Commissions:    ${self.total_commissions:,.2f}",
            f"Kill Switch:          {self.kill_switch_triggered} ({self.kill_switch_reason or 'OK'})",
            "-" * 72,
            "P&L Attribution by Symbol:",
        ]
        for sym, pnl in sorted(self.pnl_by_symbol.items(), key=lambda kv: kv[1], reverse=True):
            lines.append(f"  {sym:<10} ${pnl:>+10,.2f}")
        lines.append("=" * 72)
        return "\n".join(lines)


class NautilusPortfolioRunner:
    """Runs CrossSectionalAlphaStrategy across a multi-symbol basket in ONE Nautilus BacktestEngine."""

    def __init__(self, settings: Optional[BacktestSettings] = None):
        self.settings = settings or BacktestSettings()

    def run_cross_sectional(
        self,
        data_by_symbol: Dict[str, pd.DataFrame],
        asset_class: AssetClassType,
        timeframe: str = "1d",
        derivatives_by_symbol: Optional[Dict[str, Dict[int, Tuple[float, float, float]]]] = None,
        top_k_long: int = 3,
        bottom_k_short: int = 2,
        rebalance_every_bars: int = 5,
        use_maker_rebalance: bool = False,
        allow_shorting: bool = True,
        ml_ranker: Optional[Any] = None,
        ml_blend_weight: float = 0.45,
        warmup_bars: int = 65,
    ) -> PortfolioBacktestReport:
        if len(data_by_symbol) < 2:
            raise ValueError("Cross-sectional portfolio requires at least 2 symbols.")

        venue_name = "BINANCE" if asset_class == AssetClassType.CRYPTO else "XNAS"
        quote_ccy = USDT if asset_class == AssetClassType.CRYPTO else USD
        costs = self.settings.resolved_cost_profile()

        engine = BacktestEngine(
            config=BacktestEngineConfig(
                logging=LoggingConfig(log_level="ERROR"),
            )
        )
        engine.add_venue(
            venue=Venue(venue_name),
            oms_type=OmsType.NETTING,
            account_type=AccountType.MARGIN,
            starting_balances=[Money(self.settings.initial_capital, quote_ccy)],
            fill_model=FillModel(
                prob_fill_on_limit=costs.fill_limit_prob,
                prob_slippage=costs.slippage_prob,
                random_seed=42,
            ),
            fee_model=MakerTakerFeeModel(),
            latency_model=LatencyModel(
                base_latency_nanos=costs.base_latency_nanos,
                insert_latency_nanos=costs.insert_latency_nanos,
                cancel_latency_nanos=costs.cancel_latency_nanos,
            ),
            bar_execution=True,
            bar_adaptive_high_low_ordering=True,
            trade_execution=True,
        )

        # Align all symbols to their common overlapping date range so ranking is synchronous
        common_start = max(df.index.min() for df in data_by_symbol.values())
        common_end = min(df.index.max() for df in data_by_symbol.values())

        inst_ids: List[str] = []
        bar_types: List[str] = []
        symbols_used: List[str] = []

        for sym, raw_df in data_by_symbol.items():
            sliced = raw_df.loc[(raw_df.index >= common_start) & (raw_df.index <= common_end)]
            if len(sliced) < max(75, warmup_bars + 10):
                continue
            inst = make_instrument(
                symbol=sym,
                asset_class=asset_class,
                venue_name=venue_name,
                cost_profile=costs,
                use_futures_fees=self.settings.use_futures_fees,
            )
            engine.add_instrument(inst)
            bt, bars = ohlcv_to_nautilus_bars(sliced, inst, timeframe=timeframe)
            quotes = ohlcv_to_quote_ticks(sliced, inst, half_spread_bps=costs.half_spread_bps)
            engine.add_data(bars)
            engine.add_data(quotes)

            inst_ids.append(str(inst.id))
            bar_types.append(str(bt))
            symbols_used.append(sym.upper())

        if len(symbols_used) < 2:
            engine.dispose()
            raise ValueError("Fewer than 2 symbols had sufficient overlapping bars.")

        cfg = CrossSectionalPortfolioConfig(
            instrument_ids=tuple(inst_ids),
            bar_types=tuple(bar_types),
            venue_name=venue_name,
            is_crypto=(asset_class == AssetClassType.CRYPTO),
            warmup_bars=warmup_bars,
            top_k_long=min(top_k_long, max(1, len(symbols_used) // 2)),
            bottom_k_short=min(bottom_k_short, max(1, len(symbols_used) // 3)),
            allow_shorting=allow_shorting,
            rebalance_every_bars=rebalance_every_bars,
            use_maker_rebalance=use_maker_rebalance,
            ml_blend_weight=ml_blend_weight,
            max_drawdown_pct=max(0.20, self.settings.risk.max_drawdown_pct),
        )
        strategy = CrossSectionalAlphaStrategy(
            config=cfg,
            derivatives_by_symbol=derivatives_by_symbol,
            ml_ranker=ml_ranker,
        )
        engine.add_strategy(strategy)
        engine.run()

        # Extract portfolio tear sheet
        init_cap = self.settings.initial_capital
        account = engine.portfolio.account(Venue(venue_name))
        if account is not None and account.balance_total(quote_ccy) is not None:
            final_equity = float(account.balance_total(quote_ccy).as_double())
        elif strategy.equity_history:
            final_equity = strategy.equity_history[-1][1]
        else:
            final_equity = init_cap

        total_commissions = 0.0
        try:
            fills_df = engine.trader.generate_order_fills_report()
            if fills_df is not None and not fills_df.empty and "commissions" in fills_df.columns:
                for val in fills_df["commissions"]:
                    if isinstance(val, list):
                        for item in val:
                            total_commissions += float(str(item).split()[0])
                    elif isinstance(val, str) and val.strip():
                        total_commissions += float(val.split()[0])
        except Exception:
            pass

        eq_points = [
            {"time": int(ts // 1_000_000_000), "equity": eq, "drawdown_pct": round(dd * 100.0, 3)}
            for ts, eq, dd in strategy.equity_history
        ]
        eq_arr = np.asarray([eq for _, eq, _ in strategy.equity_history] or [init_cap, final_equity], dtype=float)
        rets = np.diff(eq_arr) / np.maximum(eq_arr[:-1], 1e-9)

        bars_yr = float(
            (BARS_PER_YEAR_CRYPTO if asset_class == AssetClassType.CRYPTO else BARS_PER_YEAR_EQUITIES).get(
                timeframe.lower(), 252
            )
        )
        total_ret = (final_equity - init_cap) / max(init_cap, 1e-9)
        years = max(len(eq_arr) / bars_yr, 1e-4)
        ann_ret = ((1.0 + total_ret) ** (1.0 / years) - 1.0) if (1.0 + total_ret) > 0 else -1.0
        ret_std = float(np.std(rets)) if len(rets) > 1 else 0.0
        vol_ann = ret_std * math.sqrt(bars_yr)
        sharpe = (float(np.mean(rets)) / ret_std * math.sqrt(bars_yr)) if ret_std > 1e-12 else 0.0
        downside = rets[rets < 0]
        down_std = float(np.std(downside)) if len(downside) > 1 else 0.0
        sortino = (float(np.mean(rets)) / down_std * math.sqrt(bars_yr)) if down_std > 1e-12 else 0.0

        running_peak = np.maximum.accumulate(eq_arr)
        max_dd = float(np.max((running_peak - eq_arr) / np.maximum(running_peak, 1e-9))) if len(eq_arr) > 0 else 0.0
        calmar = (ann_ret / max_dd) if max_dd > 1e-6 else 0.0

        pnls = [t["realized_pnl"] for t in strategy.completed_trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]
        n_tr = len(pnls)
        win_rate = (len(wins) / n_tr * 100.0) if n_tr > 0 else 0.0
        gp = sum(wins)
        gl = abs(sum(losses))
        pf = (gp / gl) if gl > 1e-9 else (gp if gp > 0 else 0.0)

        engine.dispose()
        return PortfolioBacktestReport(
            asset_class=asset_class.value,
            symbols=symbols_used,
            timeframe=timeframe,
            initial_capital=round(init_cap, 2),
            final_equity=round(final_equity, 2),
            total_return_pct=round(total_ret * 100.0, 2),
            annualized_return_pct=round(ann_ret * 100.0, 2),
            sharpe_ratio=round(sharpe, 3),
            sortino_ratio=round(sortino, 3),
            calmar_ratio=round(calmar, 3),
            max_drawdown_pct=round(max_dd * 100.0, 2),
            volatility_annual_pct=round(vol_ann * 100.0, 2),
            total_trades=n_tr,
            win_rate_pct=round(win_rate, 2),
            profit_factor=round(pf, 3),
            total_commissions=round(total_commissions, 2),
            maker_fills=strategy.maker_fills,
            taker_fills=strategy.taker_fills,
            rebalance_count=strategy._rebalance_count,
            kill_switch_triggered=strategy._kill_switch_active,
            kill_switch_reason=strategy._kill_switch_reason,
            pnl_by_symbol={k: round(v, 2) for k, v in strategy.pnl_by_symbol.items()},
            equity_curve=eq_points[-500:],
            trades=strategy.completed_trades[-100:],
        )

    def run_walk_forward_portfolio(
        self,
        data_by_symbol: Dict[str, pd.DataFrame],
        asset_class: AssetClassType,
        timeframe: str = "1d",
        derivatives_by_symbol: Optional[Dict[str, Dict[int, Tuple[float, float, float]]]] = None,
        n_folds: int = 3,
        train_ratio: float = 0.55,
        embargo_bars: int = 12,
        warmup_bars: int = 70,
        top_k_long: int = 3,
        bottom_k_short: int = 2,
        rebalance_every_bars: int = 21,
        use_maker_rebalance: bool = False,
        allow_shorting: bool = False,
        ml_blend_weight: float = 0.45,
    ) -> Dict[str, Any]:
        """
        Strictly Out-Of-Sample Purged Walk-Forward ML Cross-Sectional Portfolio Backtest.
        Trains PurgedCrossSectionalRanker ONLY on past timestamps, purges embargo gap,
        then simulates unseen future bars in a real NautilusTrader multi-asset BacktestEngine.
        """
        from nautilus_engine.ml.cross_sectional_ranker import (
            CrossSectionalMLConfig,
            PurgedCrossSectionalRanker,
        )

        common_start = max(df.index.min() for df in data_by_symbol.values())
        common_end = min(df.index.max() for df in data_by_symbol.values())
        aligned = {
            sym.upper(): df.loc[(df.index >= common_start) & (df.index <= common_end)]
            for sym, df in data_by_symbol.items()
        }
        common_index = sorted(set.intersection(*(set(df.index) for df in aligned.values())))
        n_ts = len(common_index)
        init_train_end = int(n_ts * train_ratio)
        oos_span = n_ts - init_train_end - embargo_bars
        if oos_span < 45:
            raise ValueError(f"Insufficient common timestamps ({n_ts}) for walk-forward ML portfolio.")

        fold_size = oos_span // n_folds
        folds: List[Dict[str, Any]] = []
        compounded = 1.0
        peak_comp = 1.0
        max_dd = 0.0
        total_trades = 0
        total_wins = 0
        total_comm = 0.0
        combined_equity_curve: List[Dict[str, Any]] = []
        running_cap = self.settings.initial_capital

        for fold_idx in range(n_folds):
            train_end_i = init_train_end + fold_idx * fold_size
            test_start_i = train_end_i + embargo_bars
            test_end_i = min(n_ts, test_start_i + fold_size)
            if test_end_i - test_start_i < 20:
                break

            train_cutoff = common_index[train_end_i - 1]
            eval_slice_start_i = max(0, test_start_i - warmup_bars)
            eval_start_ts = common_index[eval_slice_start_i]
            eval_end_ts = common_index[test_end_i - 1]
            effective_warmup = test_start_i - eval_slice_start_i

            train_dict = {sym: df.loc[df.index <= train_cutoff] for sym, df in aligned.items()}
            eval_dict = {
                sym: df.loc[(df.index >= eval_start_ts) & (df.index <= eval_end_ts)]
                for sym, df in aligned.items()
            }

            ranker = PurgedCrossSectionalRanker(
                config=CrossSectionalMLConfig(
                    forward_horizon_bars=min(10, max(5, rebalance_every_bars // 2)),
                    embargo_bars=embargo_bars,
                    min_train_timestamps=60,
                )
            )
            ml_metrics = ranker.fit(train_dict, warmup_bars=65)

            fold_rep = self.run_cross_sectional(
                data_by_symbol=eval_dict,
                asset_class=asset_class,
                timeframe=timeframe,
                derivatives_by_symbol=derivatives_by_symbol,
                top_k_long=top_k_long,
                bottom_k_short=bottom_k_short,
                rebalance_every_bars=rebalance_every_bars,
                use_maker_rebalance=use_maker_rebalance,
                allow_shorting=allow_shorting,
                ml_ranker=ranker,
                ml_blend_weight=ml_blend_weight,
                warmup_bars=max(65, effective_warmup),
            )

            fold_ret = fold_rep.total_return_pct / 100.0
            # Stitch OOS portion of fold equity curve onto continuous compounded capital
            scale = running_cap / max(self.settings.initial_capital, 1e-9)
            oos_points = fold_rep.equity_curve[effective_warmup:] or fold_rep.equity_curve
            for pt in oos_points:
                combined_equity_curve.append(
                    {
                        "time": pt["time"],
                        "equity": round(pt["equity"] * scale, 2),
                        "drawdown_pct": pt["drawdown_pct"],
                    }
                )

            compounded *= (1.0 + fold_ret)
            running_cap = self.settings.initial_capital * compounded
            peak_comp = max(peak_comp, compounded)
            max_dd = max(max_dd, (peak_comp - compounded) / peak_comp, fold_rep.max_drawdown_pct / 100.0)
            total_trades += fold_rep.total_trades
            total_wins += int(round(fold_rep.total_trades * fold_rep.win_rate_pct / 100.0))
            total_comm += fold_rep.total_commissions

            folds.append(
                {
                    "fold": fold_idx + 1,
                    "test_start": str(common_index[test_start_i]),
                    "test_end": str(eval_end_ts),
                    "val_rank_ic": ml_metrics.val_mean_rank_ic,
                    "val_icir": ml_metrics.val_icir,
                    "val_top_bot_bps": ml_metrics.val_top_minus_bottom_bps,
                    "oos_return_pct": fold_rep.total_return_pct,
                    "oos_sharpe": fold_rep.sharpe_ratio,
                    "oos_max_dd_pct": fold_rep.max_drawdown_pct,
                    "oos_profit_factor": fold_rep.profit_factor,
                    "oos_trades": fold_rep.total_trades,
                }
            )

        avg_sharpe = float(np.mean([f["oos_sharpe"] for f in folds])) if folds else 0.0
        avg_ic = float(np.mean([f["val_rank_ic"] for f in folds])) if folds else 0.0
        win_rate = (total_wins / total_trades * 100.0) if total_trades > 0 else 0.0

        return {
            "asset_class": asset_class.value,
            "symbols": sorted(aligned.keys()),
            "timeframe": timeframe,
            "n_folds": len(folds),
            "initial_capital": round(self.settings.initial_capital, 2),
            "final_equity": round(running_cap, 2),
            "oos_total_return_pct": round((compounded - 1.0) * 100.0, 2),
            "oos_avg_sharpe": round(avg_sharpe, 3),
            "oos_avg_rank_ic": round(avg_ic, 4),
            "oos_max_drawdown_pct": round(max_dd * 100.0, 2),
            "oos_total_trades": total_trades,
            "oos_win_rate_pct": round(win_rate, 2),
            "total_commissions": round(total_comm, 2),
            "folds": folds,
            "equity_curve": combined_equity_curve[-500:],
        }
