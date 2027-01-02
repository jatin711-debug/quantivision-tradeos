"""
Multi-Asset Portfolio Backtest Runner on NautilusTrader.

Simulates an entire basket of Crypto or US Equities simultaneously in ONE
NautilusTrader BacktestEngine with shared margin, realistic fees/spreads/latency,
and per-symbol P&L attribution.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Mapping, Optional

import numpy as np
import pandas as pd

from nautilus_engine.backtest.engine import BacktestSetup, build_backtest
from nautilus_engine.backtest.metrics import (
    CompoundedCurve,
    curve_points,
    performance_stats,
    thin_curve,
    total_commissions,
    trade_stats,
)
from nautilus_engine.backtest.runner import WALK_FORWARD_WARMUP_BARS, describe_funding
from nautilus_engine.config import AssetClassType, BacktestSettings
from nautilus_engine.data.crypto_derivatives import align_derivatives_to_ohlcv, funding_coverage
from nautilus_engine.ml.cross_sectional_ranker import (
    CrossSectionalMLConfig,
    PurgedCrossSectionalRanker,
)
from nautilus_engine.strategies.cross_sectional_portfolio import (
    CrossSectionalAlphaStrategy,
    CrossSectionalPortfolioConfig,
)
from nautilus_engine.timeframes import bars_per_year
from nautilus_engine.trading.allocation import AllocationConfig

MIN_WARMUP_BARS = 65
MAX_SERIALIZED_TRADES = 100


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
    sharpe_confidence_pct: float        # Chance that the true Sharpe ratio is above zero
    total_trades: int
    win_rate_pct: float
    profit_factor: float
    total_commissions: float
    maker_fills: int
    taker_fills: int
    rebalance_count: int
    kill_switch_triggered: bool
    kill_switch_reason: str
    net_funding: float = 0.0            # Negative when more was paid than received
    funding_coverage_pct: Optional[float] = None    # None: no funding in this market
    pnl_by_symbol: Dict[str, float] = field(default_factory=dict)   # Funding included
    equity_curve: List[Dict[str, Any]] = field(default_factory=list)
    trades: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["equity_curve"] = thin_curve(self.equity_curve)
        d["trades"] = self.trades[-MAX_SERIALIZED_TRADES:]
        return d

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
            f"Sharpe above zero?    {self.sharpe_confidence_pct:.1f}% likely (95% is the usual pass mark)",
            f"Calmar / Max DD:      {self.calmar_ratio:.2f} / {self.max_drawdown_pct:.2f}%",
            f"Annual Volatility:    {self.volatility_annual_pct:.2f}%",
            "-" * 72,
            f"Closed Positions:     {self.total_trades} (Win Rate: {self.win_rate_pct:.1f}%, PF: {self.profit_factor:.2f})",
            f"Rebalances:           {self.rebalance_count} | Maker / Taker Fills: {self.maker_fills} / {self.taker_fills}",
            f"Total Commissions:    ${self.total_commissions:,.2f}",
            f"Net Funding:          {describe_funding(self.net_funding, self.funding_coverage_pct)}",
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
        funding: Optional[Mapping[str, pd.DataFrame]] = None,
        top_k_long: int = 3,
        bottom_k_short: int = 2,
        rebalance_every_bars: int = 5,
        use_maker_rebalance: bool = False,
        allow_shorting: bool = True,
        ml_ranker: Optional[PurgedCrossSectionalRanker] = None,
        ml_blend_weight: float = 0.45,
        warmup_bars: int = MIN_WARMUP_BARS,
        evaluation_start: Optional[pd.Timestamp] = None,
    ) -> PortfolioBacktestReport:
        """
        Backtest one basket. Bars before `evaluation_start` are left out of the statistics.

        `funding` holds the history from `fetch_funding_history` per symbol.
        """
        frames = _overlapping_frames(data_by_symbol, min_bars=warmup_bars + 10)
        funding = funding or {}
        setup = build_backtest(self.settings, frames, asset_class, timeframe, funding=funding)
        try:
            strategy = CrossSectionalAlphaStrategy(
                config=CrossSectionalPortfolioConfig(
                    instrument_ids=tuple(str(setup.instruments[s].id) for s in frames),
                    bar_types=tuple(str(setup.bar_types[s]) for s in frames),
                    is_crypto=asset_class == AssetClassType.CRYPTO,
                    warmup_bars=warmup_bars,
                    rebalance_every_bars=rebalance_every_bars,
                    use_maker_rebalance=use_maker_rebalance,
                    max_drawdown_pct=self.settings.risk.max_drawdown_pct,
                ),
                allocation=AllocationConfig.from_risk(
                    self.settings.risk,
                    asset_class,
                    timeframe,
                    top_k_long=min(top_k_long, max(1, len(frames) // 2)),
                    bottom_k_short=min(bottom_k_short, max(1, len(frames) // 3)),
                    allow_shorting=allow_shorting,
                    ml_blend_weight=ml_blend_weight,
                ),
                derivatives_by_symbol={
                    symbol: align_derivatives_to_ohlcv(frames[symbol], history)
                    for symbol, history in funding.items() if symbol in frames
                },
                ml_ranker=ml_ranker,
            )
            setup.engine.add_strategy(strategy)
            setup.engine.run()
            report = self._report(setup, strategy, list(frames), asset_class, timeframe, evaluation_start)
            if self.settings.trades_perpetuals(asset_class):
                covered = [
                    funding_coverage(funding.get(symbol), df.index[0], df.index[-1])
                    for symbol, df in frames.items()
                ]
                report.funding_coverage_pct = round(float(np.mean(covered)) * 100.0, 1)
            return report
        finally:
            setup.engine.dispose()

    def _report(
        self,
        setup: BacktestSetup,
        strategy: CrossSectionalAlphaStrategy,
        symbols: List[str],
        asset_class: AssetClassType,
        timeframe: str,
        evaluation_start: Optional[pd.Timestamp],
    ) -> PortfolioBacktestReport:
        start_ns = pd.Timestamp(evaluation_start).value if evaluation_start is not None else 0
        history = [point for point in strategy.equity_history if point[0] >= start_ns]
        stats = performance_stats(
            [equity for _, equity, _ in history],
            self.settings.initial_capital,
            bars_per_year(asset_class, timeframe),
            self.settings.trials,
        )
        trades = trade_stats([t["realized_pnl"] for t in strategy.completed_trades])
        return PortfolioBacktestReport(
            asset_class=asset_class.value,
            symbols=symbols,
            timeframe=timeframe,
            initial_capital=round(self.settings.initial_capital, 2),
            **asdict(stats),
            total_trades=trades.total,
            win_rate_pct=trades.win_rate_pct,
            profit_factor=trades.profit_factor,
            total_commissions=total_commissions(setup.engine),
            maker_fills=strategy.maker_fills,
            taker_fills=strategy.taker_fills,
            rebalance_count=strategy.rebalance_count,
            kill_switch_triggered=strategy.kill_switch_active,
            kill_switch_reason=strategy.kill_switch_reason,
            net_funding=round(setup.funding_received(), 2),
            pnl_by_symbol={
                symbol: round(pnl + setup.funding_received(symbol), 2)
                for symbol, pnl in strategy.pnl_by_symbol.items()
            },
            equity_curve=curve_points(history),
            trades=strategy.completed_trades,
        )

    def run_walk_forward_portfolio(
        self,
        data_by_symbol: Dict[str, pd.DataFrame],
        asset_class: AssetClassType,
        timeframe: str = "1d",
        funding: Optional[Mapping[str, pd.DataFrame]] = None,
        n_folds: int = 3,
        train_ratio: float = 0.55,
        embargo_bars: int = 12,
        warmup_bars: int = WALK_FORWARD_WARMUP_BARS,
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
        frames = _overlapping_frames(data_by_symbol, min_bars=MIN_WARMUP_BARS + 10)
        index = _common_index(frames)
        n_ts = len(index)
        init_train_end = int(n_ts * train_ratio)
        oos_span = n_ts - init_train_end - embargo_bars
        if oos_span < 45:
            raise ValueError(f"Insufficient common timestamps ({n_ts}) for walk-forward ML portfolio.")

        fold_size = oos_span // n_folds
        folds: List[Dict[str, Any]] = []
        curve = CompoundedCurve(self.settings.initial_capital)
        total_trades = total_wins = 0
        commissions = net_funding = 0.0

        for fold_idx in range(n_folds):
            train_end = init_train_end + fold_idx * fold_size
            test_start = train_end + embargo_bars
            test_end = min(n_ts, test_start + fold_size)
            if test_end - test_start < 20:
                break

            warmup_start = max(0, test_start - warmup_bars)
            start_ts, end_ts = index[test_start], index[test_end - 1]
            train = {sym: df.loc[: index[train_end - 1]] for sym, df in frames.items()}
            evaluation = {sym: df.loc[index[warmup_start]: end_ts] for sym, df in frames.items()}

            ranker = PurgedCrossSectionalRanker(
                config=CrossSectionalMLConfig(
                    forward_horizon_bars=min(10, max(5, rebalance_every_bars // 2)),
                    embargo_bars=embargo_bars,
                    min_train_timestamps=60,
                )
            )
            ml_metrics = ranker.fit(train, warmup_bars=MIN_WARMUP_BARS)
            report = self.run_cross_sectional(
                data_by_symbol=evaluation,
                asset_class=asset_class,
                timeframe=timeframe,
                funding=funding,
                top_k_long=top_k_long,
                bottom_k_short=bottom_k_short,
                rebalance_every_bars=rebalance_every_bars,
                use_maker_rebalance=use_maker_rebalance,
                allow_shorting=allow_shorting,
                ml_ranker=ranker,
                ml_blend_weight=ml_blend_weight,
                warmup_bars=max(MIN_WARMUP_BARS, test_start - warmup_start),
                evaluation_start=start_ts,
            )
            curve.append(report.equity_curve)
            total_trades += report.total_trades
            total_wins += sum(t["realized_pnl"] > 0 for t in report.trades)
            commissions += report.total_commissions
            net_funding += report.net_funding
            folds.append(
                {
                    "fold": fold_idx + 1,
                    "test_start": str(start_ts),
                    "test_end": str(end_ts),
                    "val_rank_ic": ml_metrics.val_mean_rank_ic,
                    "val_icir": ml_metrics.val_icir,
                    "val_top_bot_bps": ml_metrics.val_top_minus_bottom_bps,
                    "oos_rank_ic": ranker.rank_ic(evaluation, start=start_ts, warmup_bars=MIN_WARMUP_BARS),
                    "oos_return_pct": report.total_return_pct,
                    "oos_sharpe": report.sharpe_ratio,
                    "oos_max_dd_pct": report.max_drawdown_pct,
                    "oos_profit_factor": report.profit_factor,
                    "oos_trades": report.total_trades,
                }
            )

        return {
            "asset_class": asset_class.value,
            "symbols": sorted(frames),
            "timeframe": timeframe,
            "n_folds": len(folds),
            "initial_capital": round(self.settings.initial_capital, 2),
            "final_equity": round(curve.equity, 2),
            "oos_total_return_pct": curve.total_return_pct,
            "oos_avg_sharpe": round(float(np.mean([f["oos_sharpe"] for f in folds])), 3) if folds else 0.0,
            "oos_avg_rank_ic": round(float(np.mean([f["oos_rank_ic"] for f in folds])), 4) if folds else 0.0,
            "oos_max_drawdown_pct": curve.max_drawdown_pct,
            "oos_total_trades": total_trades,
            "oos_win_rate_pct": round(total_wins / total_trades * 100.0, 2) if total_trades else 0.0,
            "oos_sharpe_confidence_pct": curve.sharpe_confidence_pct(self.settings.trials),
            "total_commissions": round(commissions, 2),
            "net_funding": round(net_funding, 2),
            "folds": folds,
            "equity_curve": thin_curve(curve.points),
        }


def _common_index(frames: Mapping[str, pd.DataFrame]) -> List[pd.Timestamp]:
    return sorted(set.intersection(*(set(df.index) for df in frames.values())))


def _overlapping_frames(
    data_by_symbol: Mapping[str, pd.DataFrame], min_bars: int,
) -> Dict[str, pd.DataFrame]:
    """Trim every symbol to the shared date range and require enough shared timestamps."""
    if len(data_by_symbol) < 2:
        raise ValueError("Cross-sectional portfolio requires at least 2 symbols.")
    start = max(df.index.min() for df in data_by_symbol.values())
    end = min(df.index.max() for df in data_by_symbol.values())
    frames = {sym.upper(): df.loc[start:end] for sym, df in data_by_symbol.items()}
    frames = {sym: df for sym, df in frames.items() if len(df) >= min_bars}
    shared = len(_common_index(frames)) if len(frames) >= 2 else 0
    if shared < min_bars:
        raise ValueError(
            f"Fewer than 2 symbols share enough bars: {shared} common timestamps, need {min_bars}."
        )
    return frames
