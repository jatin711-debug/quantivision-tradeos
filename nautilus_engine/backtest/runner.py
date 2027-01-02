"""
Deterministic NautilusTrader backtests and purged walk-forward ML validation.

- Runs the same strategy classes as the live TradingNode
- Charges maker/taker fees and the bid-ask spread, with slippage and latency
- Accounts for long and short positions on a margin account
- Pays and collects funding on perpetual futures
- Walk-forward folds are measured only on bars the model never saw
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional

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
from nautilus_engine.config import AssetClassType, BacktestSettings
from nautilus_engine.data.crypto_derivatives import align_derivatives_to_ohlcv, funding_coverage
from nautilus_engine.ml.alpha_model import AlphaModelConfig, PurgedAlphaEnsemble
from nautilus_engine.strategies.adaptive_regime_strategy import (
    AdaptiveRegimeConfig,
    AdaptiveRegimeStrategy,
)
from nautilus_engine.strategies.base import InstitutionalStrategyBase, TelemetryEvent, risk_settings
from nautilus_engine.strategies.crypto_alpha_strategy import (
    CryptoCarryTrendConfig,
    CryptoCarryTrendStrategy,
)
from nautilus_engine.strategies.ml_alpha_strategy import (
    MLAlphaStrategy,
    MLAlphaStrategyConfig,
)
from nautilus_engine.timeframes import NANOS_PER_SECOND, bars_per_year

# History fed to indicators before a walk-forward fold starts trading. Long
# enough for EMA-200 to forget its seed value.
WALK_FORWARD_WARMUP_BARS = 200
MAX_TELEMETRY_BARS = 500


@dataclass
class BacktestReport:
    """Institutional tear-sheet produced by NautilusBacktestRunner."""

    symbol: str
    asset_class: str
    strategy_name: str
    timeframe: str
    bars_processed: int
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
    winning_trades: int
    losing_trades: int
    win_rate_pct: float
    profit_factor: float
    avg_win: float
    avg_loss: float
    expectancy: float
    total_commissions: float
    blocked_signals: int
    kill_switch_triggered: bool
    kill_switch_reason: str
    maker_fills: int = 0
    taker_fills: int = 0
    net_funding: float = 0.0            # Negative when more was paid than received
    funding_coverage_pct: Optional[float] = None    # None: no funding in this market
    trades: List[Dict[str, Any]] = field(default_factory=list)
    equity_curve: List[Dict[str, Any]] = field(default_factory=list)
    telemetry: List[Dict[str, Any]] = field(default_factory=list)
    ml_metrics: Optional[Dict[str, Any]] = None

    def summary_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("telemetry", None)
        d["equity_curve"] = thin_curve(self.equity_curve)
        return d

    def format_summary(self) -> str:
        lines = [
            "=" * 68,
            f"NAUTILUS BACKTEST REPORT | {self.symbol} ({self.asset_class.upper()}) | {self.strategy_name} [{self.timeframe}]",
            "=" * 68,
            f"Initial Capital:      ${self.initial_capital:,.2f}",
            f"Final Equity:         ${self.final_equity:,.2f}",
            f"Total Return:         {self.total_return_pct:+.2f}%",
            f"Annualized Return:    {self.annualized_return_pct:+.2f}%",
            f"Sharpe / Sortino:     {self.sharpe_ratio:.2f} / {self.sortino_ratio:.2f}",
            f"Sharpe above zero?    {self.sharpe_confidence_pct:.1f}% likely (95% is the usual pass mark)",
            f"Calmar / Max DD:      {self.calmar_ratio:.2f} / {self.max_drawdown_pct:.2f}%",
            f"Annual Volatility:    {self.volatility_annual_pct:.2f}%",
            "-" * 68,
            f"Total Trades:         {self.total_trades} (W: {self.winning_trades}, L: {self.losing_trades})",
            f"Win Rate:             {self.win_rate_pct:.2f}%",
            f"Profit Factor:        {self.profit_factor:.2f}",
            f"Avg Win / Avg Loss:   ${self.avg_win:,.2f} / ${self.avg_loss:,.2f}",
            f"Expectancy / Trade:   ${self.expectancy:,.2f}",
            f"Total Commissions:    ${self.total_commissions:,.2f}",
            f"Net Funding:          {describe_funding(self.net_funding, self.funding_coverage_pct)}",
            f"Maker / Taker Fills:  {self.maker_fills} / {self.taker_fills}",
            f"Blocked by Gate:      {self.blocked_signals}",
            f"Kill Switch Trigger:  {self.kill_switch_triggered} ({self.kill_switch_reason or 'OK'})",
            "=" * 68,
        ]
        return "\n".join(lines)


@dataclass
class WalkForwardReport:
    """Strictly Out-Of-Sample Purged Walk-Forward Validation Report."""

    symbol: str
    asset_class: str
    timeframe: str
    n_folds: int
    oos_total_return_pct: float
    oos_avg_sharpe: float
    oos_avg_auc: float                  # Measured on each fold's unseen test bars
    oos_total_trades: int
    oos_win_rate_pct: float
    oos_max_drawdown_pct: float
    oos_sharpe_confidence_pct: float    # Chance that the true Sharpe ratio is above zero
    folds: List[Dict[str, Any]] = field(default_factory=list)


class NautilusBacktestRunner:
    """
    Deterministic event-driven backtester wrapping NautilusTrader's Rust engine.
    """

    def __init__(self, settings: Optional[BacktestSettings] = None):
        self.settings = settings or BacktestSettings()

    def run_adaptive_regime(
        self,
        symbol: str,
        df: pd.DataFrame,
        asset_class: Optional[AssetClassType] = None,
        timeframe: Optional[str] = None,
        strategy_overrides: Optional[Dict[str, Any]] = None,
        include_telemetry: bool = True,
        funding: Optional[pd.DataFrame] = None,
    ) -> BacktestReport:
        """Run deterministic backtest with AdaptiveRegimeStrategy."""
        return self._run(
            symbol, df, asset_class, timeframe,
            make_strategy=lambda kw: AdaptiveRegimeStrategy(config=AdaptiveRegimeConfig(**kw)),
            strategy_name="AdaptiveRegimeStrategy",
            maker_entries=self.settings.use_maker_entries,
            strategy_overrides=strategy_overrides,
            include_telemetry=include_telemetry,
            funding=funding,
        )

    def run_crypto_carry_trend(
        self,
        symbol: str,
        df: pd.DataFrame,
        timeframe: Optional[str] = None,
        funding: Optional[pd.DataFrame] = None,
        use_maker_entries: bool = True,
        strategy_overrides: Optional[Dict[str, Any]] = None,
        include_telemetry: bool = True,
    ) -> BacktestReport:
        """Run CryptoCarryTrendStrategy. `funding` drives its filter and is settled on its positions."""
        lookup = align_derivatives_to_ohlcv(df, funding)
        return self._run(
            symbol, df, AssetClassType.CRYPTO, timeframe,
            make_strategy=lambda kw: CryptoCarryTrendStrategy(
                config=CryptoCarryTrendConfig(**kw), derivatives_lookup=lookup,
            ),
            strategy_name=f"CryptoCarryTrendStrategy ({'Maker-First' if use_maker_entries else 'Taker'})",
            maker_entries=use_maker_entries,
            strategy_overrides=strategy_overrides,
            include_telemetry=include_telemetry,
            funding=funding,
        )

    def run_ml_strategy(
        self,
        symbol: str,
        df: pd.DataFrame,
        model: PurgedAlphaEnsemble,
        asset_class: Optional[AssetClassType] = None,
        timeframe: Optional[str] = None,
        strategy_overrides: Optional[Dict[str, Any]] = None,
        include_telemetry: bool = True,
        evaluation_start: Optional[pd.Timestamp] = None,
        funding: Optional[pd.DataFrame] = None,
    ) -> BacktestReport:
        """Run deterministic Nautilus backtest using a pre-trained PurgedAlphaEnsemble."""
        return self._run(
            symbol, df, asset_class, timeframe,
            make_strategy=lambda kw: MLAlphaStrategy(config=MLAlphaStrategyConfig(**kw), model=model),
            strategy_name="MLAlphaStrategy",
            maker_entries=self.settings.use_maker_entries,
            strategy_overrides=strategy_overrides,
            include_telemetry=include_telemetry,
            evaluation_start=evaluation_start,
            ml_metrics=model.metrics.to_dict(),
            funding=funding,
        )

    def run_walk_forward_ml(
        self,
        symbol: str,
        df: pd.DataFrame,
        asset_class: Optional[AssetClassType] = None,
        timeframe: Optional[str] = None,
        n_folds: int = 3,
        train_ratio: float = 0.60,
        embargo_bars: int = 16,
        warmup_bars: int = WALK_FORWARD_WARMUP_BARS,
        model_config: Optional[AlphaModelConfig] = None,
        funding: Optional[pd.DataFrame] = None,
    ) -> WalkForwardReport:
        """
        Strictly Out-Of-Sample Purged Walk-Forward ML Backtest.

        For each fold:
        1. Train PurgedAlphaEnsemble ONLY on historical bars [:train_end]
        2. Skip `embargo_bars` to eliminate label overlap leakage
        3. Evaluate on strictly unseen future bars [test_start : test_end]
           inside a full NautilusTrader BacktestEngine. Warm-up bars initialize
           indicators only: they are neither traded nor measured.
        """
        ac = asset_class or self.settings.asset_class
        tf = timeframe or self.settings.bar_timeframe
        n = len(df)
        initial_train_end = int(n * train_ratio)
        oos_span = n - initial_train_end - embargo_bars
        if oos_span < 120:
            raise ValueError(f"Not enough bars ({n}) for {n_folds}-fold walk-forward validation.")

        fold_size = oos_span // n_folds
        folds: List[Dict[str, Any]] = []
        curve = CompoundedCurve(self.settings.initial_capital)
        total_trades = total_wins = 0

        for fold_idx in range(n_folds):
            train_end = initial_train_end + fold_idx * fold_size
            test_start = train_end + embargo_bars
            test_end = min(n, test_start + fold_size)
            if test_end - test_start < 40:
                break

            model = PurgedAlphaEnsemble(config=model_config or AlphaModelConfig(embargo_bars=embargo_bars))
            ml_metrics = model.fit(df.iloc[:train_end])

            warmup_start = max(0, test_start - warmup_bars)
            eval_df = df.iloc[warmup_start:test_end]
            report = self.run_ml_strategy(
                symbol=symbol,
                df=eval_df,
                model=model,
                asset_class=ac,
                timeframe=tf,
                strategy_overrides={"warmup_bars": test_start - warmup_start},
                include_telemetry=False,
                evaluation_start=df.index[test_start],
                funding=funding,
            )
            curve.append(report.equity_curve)
            total_trades += report.total_trades
            total_wins += report.winning_trades
            folds.append(
                {
                    "fold": fold_idx + 1,
                    "train_bars": train_end,
                    "oos_test_bars": test_end - test_start,
                    "test_start": str(df.index[test_start]),
                    "test_end": str(df.index[test_end - 1]),
                    "val_auc": ml_metrics.val_auc,
                    "oos_auc": model.score(eval_df, start=df.index[test_start]),
                    "oos_return_pct": report.total_return_pct,
                    "oos_sharpe": report.sharpe_ratio,
                    "oos_max_dd_pct": report.max_drawdown_pct,
                    "oos_trades": report.total_trades,
                    "oos_win_rate_pct": report.win_rate_pct,
                    "oos_profit_factor": report.profit_factor,
                }
            )

        return WalkForwardReport(
            symbol=symbol,
            asset_class=ac.value,
            timeframe=tf,
            n_folds=len(folds),
            oos_total_return_pct=curve.total_return_pct,
            oos_avg_sharpe=round(float(np.mean([f["oos_sharpe"] for f in folds])), 3) if folds else 0.0,
            oos_avg_auc=round(float(np.mean([f["oos_auc"] for f in folds])), 4) if folds else 0.5,
            oos_total_trades=total_trades,
            oos_win_rate_pct=round(total_wins / total_trades * 100.0, 2) if total_trades else 0.0,
            oos_max_drawdown_pct=curve.max_drawdown_pct,
            oos_sharpe_confidence_pct=curve.sharpe_confidence_pct(self.settings.trials),
            folds=folds,
        )

    def _run(
        self,
        symbol: str,
        df: pd.DataFrame,
        asset_class: Optional[AssetClassType],
        timeframe: Optional[str],
        *,
        make_strategy: Callable[[Dict[str, Any]], InstitutionalStrategyBase],
        strategy_name: str,
        maker_entries: bool,
        strategy_overrides: Optional[Dict[str, Any]],
        include_telemetry: bool,
        evaluation_start: Optional[pd.Timestamp] = None,
        ml_metrics: Optional[Dict[str, Any]] = None,
        funding: Optional[pd.DataFrame] = None,
    ) -> BacktestReport:
        """Build the engine, run one strategy over it and report."""
        ac = asset_class or self.settings.asset_class
        tf = timeframe or self.settings.bar_timeframe
        setup = build_backtest(
            self.settings, {symbol: df}, ac, tf, funding={symbol: funding} if funding is not None else None,
        )
        try:
            strategy = make_strategy({
                "instrument_id": str(setup.instruments[symbol].id),
                "bar_type": str(setup.bar_types[symbol]),
                "allow_shorting": self.settings.allow_shorting,
                "use_quote_ticks": True,
                "record_telemetry": include_telemetry,
                **risk_settings(self.settings.risk, setup.costs, maker_entry=maker_entries),
                **(strategy_overrides or {}),
            })
            setup.engine.add_strategy(strategy)
            setup.engine.run()
            report = self._report(
                setup, strategy, symbol, ac, tf, strategy_name, len(df), evaluation_start, ml_metrics,
            )
            if self.settings.trades_perpetuals(ac):
                covered = funding_coverage(funding, df.index[0], df.index[-1])
                report.funding_coverage_pct = round(covered * 100.0, 1)
            return report
        finally:
            setup.engine.dispose()

    def _report(
        self,
        setup: BacktestSetup,
        strategy: InstitutionalStrategyBase,
        symbol: str,
        asset_class: AssetClassType,
        timeframe: str,
        strategy_name: str,
        bars_processed: int,
        evaluation_start: Optional[pd.Timestamp],
        ml_metrics: Optional[Dict[str, Any]],
    ) -> BacktestReport:
        start_ns = pd.Timestamp(evaluation_start).value if evaluation_start is not None else 0
        history = [point for point in strategy.equity_history if point[0] >= start_ns]
        stats = performance_stats(
            [equity for _, equity, _ in history],
            self.settings.initial_capital,
            bars_per_year(asset_class, timeframe),
            self.settings.trials,
        )
        trades = trade_stats([t["realized_pnl"] for t in strategy.completed_trades])
        return BacktestReport(
            symbol=symbol.upper(),
            asset_class=asset_class.value,
            strategy_name=strategy_name,
            timeframe=timeframe,
            bars_processed=bars_processed,
            initial_capital=round(self.settings.initial_capital, 2),
            **asdict(stats),
            total_trades=trades.total,
            winning_trades=trades.winners,
            losing_trades=trades.losers,
            win_rate_pct=trades.win_rate_pct,
            profit_factor=trades.profit_factor,
            avg_win=trades.avg_win,
            avg_loss=trades.avg_loss,
            expectancy=trades.expectancy,
            total_commissions=total_commissions(setup.engine),
            blocked_signals=strategy.blocked_signals_count,
            kill_switch_triggered=strategy.kill_switch_active,
            kill_switch_reason=strategy.kill_switch_reason,
            maker_fills=strategy.maker_fills,
            taker_fills=strategy.taker_fills,
            net_funding=round(setup.funding_received(), 2),
            trades=strategy.completed_trades,
            equity_curve=curve_points(history),
            telemetry=[_telemetry_row(e) for e in strategy.telemetry_history[-MAX_TELEMETRY_BARS:]],
            ml_metrics=ml_metrics,
        )


def describe_funding(net_funding: float, coverage_pct: Optional[float]) -> str:
    if coverage_pct is None:
        return "none in this market"
    gap = "" if coverage_pct >= 99.0 else f" (rates for only {coverage_pct:.0f}% of the period)"
    return f"${net_funding:+,.2f}{gap}"


def _telemetry_row(event: TelemetryEvent) -> Dict[str, Any]:
    return {
        "time": event.ts_ns // NANOS_PER_SECOND,
        "open": event.open,
        "high": event.high,
        "low": event.low,
        "close": event.close,
        "volume": event.volume,
        "equity": event.equity,
        "drawdown_pct": round(event.drawdown_pct * 100.0, 3),
        "position_side": event.position_side,
        "signal_direction": event.signal_direction,
        "signal_confidence": event.signal_confidence,
        "signal_reason": event.signal_reason,
        "indicators": event.indicators,
    }
