"""
Deterministic NautilusTrader Backtesting & Purged Walk-Forward Validation Engine.

Guarantees:
- Identical strategy execution code between BacktestEngine and Live TradingNode
- Realistic maker/taker fees, bid-ask spread crossing via QuoteTicks, slippage,
  and network/exchange latency modeling
- Full Long & Short margin accounting (never drops short positions!)
- Strictly out-of-sample Purged Walk-Forward validation for ML strategies
"""

from __future__ import annotations

import logging
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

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

from nautilus_engine.config import AssetClassType, BacktestSettings
from nautilus_engine.data.catalog import ohlcv_to_nautilus_bars, ohlcv_to_quote_ticks
from nautilus_engine.instruments import make_instrument
from nautilus_engine.ml.alpha_model import AlphaModelConfig, PurgedAlphaEnsemble
from nautilus_engine.strategies.adaptive_regime_strategy import (
    AdaptiveRegimeConfig,
    AdaptiveRegimeStrategy,
)
from nautilus_engine.strategies.base import InstitutionalStrategyBase, TelemetryEvent
from nautilus_engine.strategies.crypto_alpha_strategy import (
    CryptoCarryTrendConfig,
    CryptoCarryTrendStrategy,
)
from nautilus_engine.strategies.ml_alpha_strategy import (
    MLAlphaStrategy,
    MLAlphaStrategyConfig,
)

logger = logging.getLogger(__name__)

# Annualization factor per bar timeframe (crypto trades 365d/24h, equities ~252d/6.5h)
BARS_PER_YEAR_CRYPTO = {
    "1m": 525_600,
    "5m": 105_120,
    "15m": 35_040,
    "30m": 17_520,
    "1h": 8_760,
    "4h": 2_190,
    "1d": 365,
}

BARS_PER_YEAR_EQUITIES = {
    "1m": 98_280,
    "5m": 19_656,
    "15m": 6_552,
    "30m": 3_276,
    "1h": 1_638,
    "1d": 252,
}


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
    trades: List[Dict[str, Any]] = field(default_factory=list)
    equity_curve: List[Dict[str, Any]] = field(default_factory=list)
    telemetry: List[Dict[str, Any]] = field(default_factory=list)
    ml_metrics: Optional[Dict[str, Any]] = None

    def summary_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.pop("telemetry", None)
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
            f"Calmar / Max DD:      {self.calmar_ratio:.2f} / {self.max_drawdown_pct:.2f}%",
            f"Annual Volatility:    {self.volatility_annual_pct:.2f}%",
            "-" * 68,
            f"Total Trades:         {self.total_trades} (W: {self.winning_trades}, L: {self.losing_trades})",
            f"Win Rate:             {self.win_rate_pct:.2f}%",
            f"Profit Factor:        {self.profit_factor:.2f}",
            f"Avg Win / Avg Loss:   ${self.avg_win:,.2f} / ${self.avg_loss:,.2f}",
            f"Expectancy / Trade:   ${self.expectancy:,.2f}",
            f"Total Commissions:    ${self.total_commissions:,.2f}",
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
    oos_avg_auc: float
    oos_total_trades: int
    oos_win_rate_pct: float
    oos_max_drawdown_pct: float
    folds: List[Dict[str, Any]] = field(default_factory=list)


class NautilusBacktestRunner:
    """
    Deterministic event-driven backtester wrapping NautilusTrader's Rust engine.
    """

    def __init__(self, settings: Optional[BacktestSettings] = None):
        self.settings = settings or BacktestSettings()

    def _bars_per_year(self, asset_class: AssetClassType, timeframe: str) -> float:
        table = BARS_PER_YEAR_CRYPTO if asset_class == AssetClassType.CRYPTO else BARS_PER_YEAR_EQUITIES
        return float(table.get(timeframe.lower(), 252))

    def _build_engine(
        self,
        symbol: str,
        df: pd.DataFrame,
        asset_class: AssetClassType,
        venue_name: Optional[str] = None,
        timeframe: Optional[str] = None,
        include_quote_ticks: bool = True,
    ):
        tf = timeframe or self.settings.bar_timeframe
        resolved_venue = venue_name or ("BINANCE" if asset_class == AssetClassType.CRYPTO else "XNAS")
        costs = self.settings.resolved_cost_profile()
        quote_ccy = USDT if asset_class == AssetClassType.CRYPTO else USD

        engine = BacktestEngine(
            config=BacktestEngineConfig(
                logging=LoggingConfig(log_level="ERROR"),
            )
        )

        fill_model = FillModel(
            prob_fill_on_limit=costs.fill_limit_prob,
            prob_slippage=costs.slippage_prob,
            random_seed=42,
        )
        latency_model = LatencyModel(
            base_latency_nanos=costs.base_latency_nanos,
            insert_latency_nanos=costs.insert_latency_nanos,
            cancel_latency_nanos=costs.cancel_latency_nanos,
        )

        engine.add_venue(
            venue=Venue(resolved_venue),
            oms_type=OmsType.NETTING,
            account_type=AccountType.MARGIN,
            starting_balances=[Money(self.settings.initial_capital, quote_ccy)],
            fill_model=fill_model,
            fee_model=MakerTakerFeeModel(),
            latency_model=latency_model,
            bar_execution=True,
            bar_adaptive_high_low_ordering=True,
            trade_execution=True,
        )

        instrument = make_instrument(
            symbol=symbol,
            asset_class=asset_class,
            venue_name=resolved_venue,
            cost_profile=costs,
            use_futures_fees=self.settings.use_futures_fees,
        )
        engine.add_instrument(instrument)

        bar_type, bars = ohlcv_to_nautilus_bars(df, instrument, timeframe=tf)
        engine.add_data(bars)

        if include_quote_ticks:
            quotes = ohlcv_to_quote_ticks(df, instrument, half_spread_bps=costs.half_spread_bps)
            engine.add_data(quotes)

        return engine, instrument, bar_type, costs

    def run_adaptive_regime(
        self,
        symbol: str,
        df: pd.DataFrame,
        asset_class: Optional[AssetClassType] = None,
        timeframe: Optional[str] = None,
        strategy_overrides: Optional[Dict[str, Any]] = None,
        include_telemetry: bool = True,
    ) -> BacktestReport:
        """Run deterministic backtest with AdaptiveRegimeStrategy."""
        ac = asset_class or self.settings.asset_class
        tf = timeframe or self.settings.bar_timeframe

        engine, instrument, bar_type, costs = self._build_engine(
            symbol=symbol,
            df=df,
            asset_class=ac,
            timeframe=tf,
        )

        round_trip_bps = (costs.taker_fee * 2.0) * 10_000.0 + (costs.half_spread_bps * 2.0)
        cfg_kwargs: Dict[str, Any] = {
            "instrument_id": str(instrument.id),
            "bar_type": str(bar_type),
            "allow_shorting": self.settings.allow_shorting,
            "use_quote_ticks": True,
            "use_maker_entries": self.settings.use_maker_entries,
            "risk_per_trade_pct": self.settings.risk.risk_per_trade_pct,
            "max_position_notional_pct": self.settings.risk.max_position_notional_pct,
            "max_daily_loss_pct": self.settings.risk.max_daily_loss_pct,
            "max_drawdown_pct": self.settings.risk.max_drawdown_pct,
            "cooldown_bars_after_loss": self.settings.risk.cooldown_bars_after_loss,
            "max_consecutive_losses": self.settings.risk.max_consecutive_losses,
            "min_reward_to_cost_ratio": self.settings.risk.min_reward_to_cost_ratio,
            "estimated_round_trip_cost_bps": round_trip_bps,
            "record_telemetry": include_telemetry,
        }
        if strategy_overrides:
            cfg_kwargs.update(strategy_overrides)

        strategy = AdaptiveRegimeStrategy(config=AdaptiveRegimeConfig(**cfg_kwargs))
        engine.add_strategy(strategy)
        engine.run()

        report = self._extract_report(
            engine=engine,
            strategy=strategy,
            symbol=symbol,
            asset_class=ac,
            strategy_name="AdaptiveRegimeStrategy",
            timeframe=tf,
            bars_processed=len(df),
            include_telemetry=include_telemetry,
        )
        engine.dispose()
        return report

    def run_crypto_carry_trend(
        self,
        symbol: str,
        df: pd.DataFrame,
        timeframe: Optional[str] = None,
        derivatives_lookup: Optional[Dict[int, tuple]] = None,
        use_maker_entries: bool = True,
        strategy_overrides: Optional[Dict[str, Any]] = None,
        include_telemetry: bool = True,
    ) -> BacktestReport:
        """Run deterministic CryptoCarryTrendStrategy with Maker-First execution & funding/basis filter."""
        tf = timeframe or self.settings.bar_timeframe
        ac = AssetClassType.CRYPTO

        engine, instrument, bar_type, costs = self._build_engine(
            symbol=symbol,
            df=df,
            asset_class=ac,
            timeframe=tf,
        )

        # Effective round-trip cost is significantly lower with maker entries (maker entry + taker exit)
        entry_fee = costs.maker_fee if use_maker_entries else costs.taker_fee
        spread_cost = costs.half_spread_bps if use_maker_entries else (costs.half_spread_bps * 2.0)
        round_trip_bps = (entry_fee + costs.taker_fee) * 10_000.0 + spread_cost

        cfg_kwargs: Dict[str, Any] = {
            "instrument_id": str(instrument.id),
            "bar_type": str(bar_type),
            "allow_shorting": self.settings.allow_shorting,
            "use_quote_ticks": True,
            "use_maker_entries": use_maker_entries,
            "risk_per_trade_pct": self.settings.risk.risk_per_trade_pct,
            "max_position_notional_pct": self.settings.risk.max_position_notional_pct,
            "max_daily_loss_pct": self.settings.risk.max_daily_loss_pct,
            "max_drawdown_pct": self.settings.risk.max_drawdown_pct,
            "cooldown_bars_after_loss": self.settings.risk.cooldown_bars_after_loss,
            "max_consecutive_losses": self.settings.risk.max_consecutive_losses,
            "min_reward_to_cost_ratio": self.settings.risk.min_reward_to_cost_ratio,
            "estimated_round_trip_cost_bps": round_trip_bps,
            "record_telemetry": include_telemetry,
        }
        if strategy_overrides:
            cfg_kwargs.update(strategy_overrides)

        strategy = CryptoCarryTrendStrategy(
            config=CryptoCarryTrendConfig(**cfg_kwargs),
            derivatives_lookup=derivatives_lookup,
        )
        engine.add_strategy(strategy)
        engine.run()

        report = self._extract_report(
            engine=engine,
            strategy=strategy,
            symbol=symbol,
            asset_class=ac,
            strategy_name="CryptoCarryTrendStrategy (Maker-First)",
            timeframe=tf,
            bars_processed=len(df),
            include_telemetry=include_telemetry,
        )
        engine.dispose()
        return report

    def run_ml_strategy(
        self,
        symbol: str,
        df: pd.DataFrame,
        model: PurgedAlphaEnsemble,
        asset_class: Optional[AssetClassType] = None,
        timeframe: Optional[str] = None,
        strategy_overrides: Optional[Dict[str, Any]] = None,
        include_telemetry: bool = True,
    ) -> BacktestReport:
        """Run deterministic Nautilus backtest using a pre-trained PurgedAlphaEnsemble."""
        ac = asset_class or self.settings.asset_class
        tf = timeframe or self.settings.bar_timeframe

        engine, instrument, bar_type, costs = self._build_engine(
            symbol=symbol,
            df=df,
            asset_class=ac,
            timeframe=tf,
        )

        round_trip_bps = (costs.taker_fee * 2.0) * 10_000.0 + (costs.half_spread_bps * 2.0)
        cfg_kwargs: Dict[str, Any] = {
            "instrument_id": str(instrument.id),
            "bar_type": str(bar_type),
            "allow_shorting": self.settings.allow_shorting,
            "use_quote_ticks": True,
            "risk_per_trade_pct": self.settings.risk.risk_per_trade_pct,
            "max_position_notional_pct": self.settings.risk.max_position_notional_pct,
            "max_daily_loss_pct": self.settings.risk.max_daily_loss_pct,
            "max_drawdown_pct": self.settings.risk.max_drawdown_pct,
            "cooldown_bars_after_loss": self.settings.risk.cooldown_bars_after_loss,
            "max_consecutive_losses": self.settings.risk.max_consecutive_losses,
            "min_reward_to_cost_ratio": self.settings.risk.min_reward_to_cost_ratio,
            "estimated_round_trip_cost_bps": round_trip_bps,
            "record_telemetry": include_telemetry,
        }
        if strategy_overrides:
            cfg_kwargs.update(strategy_overrides)

        strategy = MLAlphaStrategy(config=MLAlphaStrategyConfig(**cfg_kwargs), model=model)
        engine.add_strategy(strategy)
        engine.run()

        report = self._extract_report(
            engine=engine,
            strategy=strategy,
            symbol=symbol,
            asset_class=ac,
            strategy_name="MLAlphaStrategy",
            timeframe=tf,
            bars_processed=len(df),
            include_telemetry=include_telemetry,
            ml_metrics=model.metrics.to_dict() if model.is_fitted else None,
        )
        engine.dispose()
        return report

    def run_walk_forward_ml(
        self,
        symbol: str,
        df: pd.DataFrame,
        asset_class: Optional[AssetClassType] = None,
        timeframe: Optional[str] = None,
        n_folds: int = 3,
        train_ratio: float = 0.60,
        embargo_bars: int = 16,
        warmup_bars: int = 60,
        model_config: Optional[AlphaModelConfig] = None,
    ) -> WalkForwardReport:
        """
        Strictly Out-Of-Sample Purged Walk-Forward ML Backtest.

        For each fold:
        1. Train PurgedAlphaEnsemble ONLY on historical bars [:train_end]
        2. Skip `embargo_bars` to eliminate label overlap leakage
        3. Evaluate on strictly unseen future bars [test_start : test_end]
           inside a full NautilusTrader BacktestEngine (warmup bars are used
           only for indicator initialization, NOT traded).
        """
        ac = asset_class or self.settings.asset_class
        tf = timeframe or self.settings.bar_timeframe
        n = len(df)
        initial_train_end = int(n * train_ratio)
        oos_span = n - initial_train_end - embargo_bars
        if oos_span < 120:
            raise ValueError(f"Not enough bars ({n}) for {n_folds}-fold walk-forward validation.")

        fold_size = oos_span // n_folds
        folds_summary: List[Dict[str, Any]] = []
        compounded_equity = 1.0
        peak_compound = 1.0
        max_compound_dd = 0.0
        total_trades = 0
        total_wins = 0

        for fold_idx in range(n_folds):
            train_end = initial_train_end + fold_idx * fold_size
            test_start = train_end + embargo_bars
            test_end = min(n, test_start + fold_size)
            if test_end - test_start < 40:
                break

            train_df = df.iloc[:train_end]
            # Prepend warmup bars strictly before test_start so indicators initialize
            # without allowing trades during warmup (`warmup_bars` blocks signals until initialized)
            eval_slice_start = max(0, test_start - warmup_bars)
            eval_df = df.iloc[eval_slice_start:test_end]
            effective_warmup = test_start - eval_slice_start

            cfg = model_config or AlphaModelConfig(embargo_bars=embargo_bars)
            model = PurgedAlphaEnsemble(config=cfg)
            ml_metrics = model.fit(train_df)

            fold_report = self.run_ml_strategy(
                symbol=symbol,
                df=eval_df,
                model=model,
                asset_class=ac,
                timeframe=tf,
                strategy_overrides={"warmup_bars": max(55, effective_warmup)},
                include_telemetry=False,
            )

            fold_ret = fold_report.total_return_pct / 100.0
            compounded_equity *= (1.0 + fold_ret)
            peak_compound = max(peak_compound, compounded_equity)
            max_compound_dd = max(max_compound_dd, (peak_compound - compounded_equity) / peak_compound)
            max_compound_dd = max(max_compound_dd, fold_report.max_drawdown_pct / 100.0)

            total_trades += fold_report.total_trades
            total_wins += fold_report.winning_trades

            folds_summary.append(
                {
                    "fold": fold_idx + 1,
                    "train_bars": len(train_df),
                    "oos_test_bars": test_end - test_start,
                    "test_start": str(df.index[test_start]),
                    "test_end": str(df.index[test_end - 1]),
                    "val_auc": ml_metrics.val_auc,
                    "oos_return_pct": fold_report.total_return_pct,
                    "oos_sharpe": fold_report.sharpe_ratio,
                    "oos_max_dd_pct": fold_report.max_drawdown_pct,
                    "oos_trades": fold_report.total_trades,
                    "oos_win_rate_pct": fold_report.win_rate_pct,
                    "oos_profit_factor": fold_report.profit_factor,
                }
            )

        avg_sharpe = float(np.mean([f["oos_sharpe"] for f in folds_summary])) if folds_summary else 0.0
        avg_auc = float(np.mean([f["val_auc"] for f in folds_summary])) if folds_summary else 0.5
        win_rate = (total_wins / total_trades * 100.0) if total_trades > 0 else 0.0

        return WalkForwardReport(
            symbol=symbol,
            asset_class=ac.value,
            timeframe=tf,
            n_folds=len(folds_summary),
            oos_total_return_pct=round((compounded_equity - 1.0) * 100.0, 2),
            oos_avg_sharpe=round(avg_sharpe, 3),
            oos_avg_auc=round(avg_auc, 4),
            oos_total_trades=total_trades,
            oos_win_rate_pct=round(win_rate, 2),
            oos_max_drawdown_pct=round(max_compound_dd * 100.0, 2),
            folds=folds_summary,
        )

    def _extract_report(
        self,
        engine: BacktestEngine,
        strategy: InstitutionalStrategyBase,
        symbol: str,
        asset_class: AssetClassType,
        strategy_name: str,
        timeframe: str,
        bars_processed: int,
        include_telemetry: bool,
        ml_metrics: Optional[Dict[str, Any]] = None,
    ) -> BacktestReport:
        init_cap = self.settings.initial_capital

        # Extract final equity from Nautilus portfolio / telemetry
        venue_name = "BINANCE" if asset_class == AssetClassType.CRYPTO else "XNAS"
        quote_ccy = USDT if asset_class == AssetClassType.CRYPTO else USD
        account = engine.portfolio.account(Venue(venue_name))
        if account is not None and account.balance_total(quote_ccy) is not None:
            final_equity = float(account.balance_total(quote_ccy).as_double())
        elif strategy.telemetry_history:
            final_equity = strategy.telemetry_history[-1].equity
        else:
            final_equity = init_cap

        # Compute commissions from fills report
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

        # Equity curve & risk-adjusted ratios (always computed from lightweight equity_history)
        eq_points: List[Dict[str, Any]] = []
        eq_series: List[float] = []
        for ts_ns, eq_val, dd_val in strategy.equity_history:
            eq_series.append(eq_val)
            eq_points.append(
                {
                    "time": int(ts_ns // 1_000_000_000),
                    "equity": eq_val,
                    "drawdown_pct": round(dd_val * 100.0, 3),
                }
            )

        if not eq_series:
            eq_series = [init_cap, final_equity]

        eq_arr = np.asarray(eq_series, dtype=float)
        rets = np.diff(eq_arr) / np.maximum(eq_arr[:-1], 1e-9)
        bars_per_year = self._bars_per_year(asset_class, timeframe)

        total_ret = (final_equity - init_cap) / max(init_cap, 1e-9)
        years = max(len(eq_arr) / bars_per_year, 1e-4)
        if 1.0 + total_ret > 0:
            ann_ret = (1.0 + total_ret) ** (1.0 / years) - 1.0
        else:
            ann_ret = -1.0

        ret_std = float(np.std(rets)) if len(rets) > 1 else 0.0
        vol_ann = ret_std * math.sqrt(bars_per_year)
        sharpe = (float(np.mean(rets)) / ret_std * math.sqrt(bars_per_year)) if ret_std > 1e-12 else 0.0

        downside = rets[rets < 0]
        down_std = float(np.std(downside)) if len(downside) > 1 else 0.0
        sortino = (float(np.mean(rets)) / down_std * math.sqrt(bars_per_year)) if down_std > 1e-12 else 0.0

        running_peak = np.maximum.accumulate(eq_arr)
        dd_arr = (running_peak - eq_arr) / np.maximum(running_peak, 1e-9)
        max_dd = float(np.max(dd_arr)) if len(dd_arr) > 0 else 0.0
        calmar = (ann_ret / max_dd) if max_dd > 1e-6 else 0.0

        # Trade stats from completed positions
        trades = strategy.completed_trades
        pnls = [t["realized_pnl"] for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p < 0]

        n_trades = len(trades)
        win_rate = (len(wins) / n_trades * 100.0) if n_trades > 0 else 0.0
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        profit_factor = (gross_profit / gross_loss) if gross_loss > 1e-9 else (gross_profit if gross_profit > 0 else 0.0)
        avg_win = (gross_profit / len(wins)) if wins else 0.0
        avg_loss = (sum(losses) / len(losses)) if losses else 0.0
        expectancy = (sum(pnls) / n_trades) if n_trades > 0 else 0.0

        # Cap telemetry payload to last 500 bars for snappy dashboard serialization
        telemetry_dicts: List[Dict[str, Any]] = []
        if include_telemetry:
            for evt in strategy.telemetry_history[-500:]:
                telemetry_dicts.append(
                    {
                        "time": int(evt.ts_ns // 1_000_000_000),
                        "open": evt.open,
                        "high": evt.high,
                        "low": evt.low,
                        "close": evt.close,
                        "volume": evt.volume,
                        "equity": evt.equity,
                        "drawdown_pct": round(evt.drawdown_pct * 100.0, 3),
                        "position_side": evt.position_side,
                        "signal_direction": evt.signal_direction,
                        "signal_confidence": evt.signal_confidence,
                        "signal_reason": evt.signal_reason,
                        "indicators": evt.indicators,
                    }
                )

        return BacktestReport(
            symbol=symbol.upper(),
            asset_class=asset_class.value,
            strategy_name=strategy_name,
            timeframe=timeframe,
            bars_processed=bars_processed,
            initial_capital=round(init_cap, 2),
            final_equity=round(final_equity, 2),
            total_return_pct=round(total_ret * 100.0, 2),
            annualized_return_pct=round(ann_ret * 100.0, 2),
            sharpe_ratio=round(sharpe, 3),
            sortino_ratio=round(sortino, 3),
            calmar_ratio=round(calmar, 3),
            max_drawdown_pct=round(max_dd * 100.0, 2),
            volatility_annual_pct=round(vol_ann * 100.0, 2),
            total_trades=n_trades,
            winning_trades=len(wins),
            losing_trades=len(losses),
            win_rate_pct=round(win_rate, 2),
            profit_factor=round(profit_factor, 3),
            avg_win=round(avg_win, 2),
            avg_loss=round(avg_loss, 2),
            expectancy=round(expectancy, 2),
            total_commissions=round(total_commissions, 2),
            blocked_signals=strategy.blocked_signals_count,
            kill_switch_triggered=strategy._kill_switch_active,
            kill_switch_reason=strategy._kill_switch_reason,
            maker_fills=strategy.maker_fills,
            taker_fills=strategy.taker_fills,
            trades=trades,
            equity_curve=eq_points[-500:],
            telemetry=telemetry_dicts,
            ml_metrics=ml_metrics,
        )
