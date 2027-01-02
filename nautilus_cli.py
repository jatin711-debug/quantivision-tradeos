#!/usr/bin/env python3
"""
Institutional NautilusTrader Hybrid Engine CLI.

Run deterministic single-asset backtests, Maker-First Crypto Carry+Trend,
strictly out-of-sample Purged Walk-Forward ML, Multi-Asset Cross-Sectional
Portfolio backtests, or native Binance Testnet/Live TradingNodes.

Examples:
    python nautilus_cli.py backtest --asset crypto --symbol BTCUSDT --timeframe 4h --strategy carry_trend --maker
    python nautilus_cli.py backtest --asset equities --symbol NVDA --timeframe 1d --strategy ml_walkforward
    python nautilus_cli.py portfolio --asset equities --symbols AAPL MSFT NVDA AMZN GOOGL META AMD JPM V SPY QQQ --timeframe 1d
    python nautilus_cli.py portfolio --asset crypto --symbols BTCUSDT ETHUSDT SOLUSDT BNBUSDT XRPUSDT AVAXUSDT LINKUSDT ADAUSDT --timeframe 4h --maker
    python nautilus_cli.py live-binance --symbols BTCUSDT ETHUSDT --timeframe 1d
    python nautilus_cli.py live-alpaca --execute
    python nautilus_cli.py live-risk
    python nautilus_cli.py book
    python nautilus_cli.py live-book --mode timed
    python nautilus_cli.py paper-pair

Live commands use testnet or paper accounts unless told otherwise. Real-money
accounts also need TRADING_MODE=live in the environment.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict

import pandas as pd

from nautilus_engine.backtest.portfolio_runner import NautilusPortfolioRunner
from nautilus_engine.backtest.runner import NautilusBacktestRunner, WalkForwardReport
from nautilus_engine.book import BookDataError, BookMode, backtest_book, load_book_prices
from nautilus_engine.book.simulator import FIRST_TEST_DAY, UNSEEN_FROM
from nautilus_engine.config import AssetClassType, BacktestSettings, get_settings
from nautilus_engine.data.binance_futures import BinanceDataError
from nautilus_engine.data.catalog import MarketDataCatalog, data_source, is_synthetic
from nautilus_engine.data.universe import funding_for_bars, load_universe
from nautilus_engine.live.alpaca_executor import AlpacaLiveExecutor
from nautilus_engine.live.binance_executor import BinanceLiveExecutor, BinanceTestnetClient
from nautilus_engine.live.book_executor import BookExecutor, book_request
from nautilus_engine.live.broker import BrokerError
from nautilus_engine.live.node import build_binance_trading_node
from nautilus_engine.live.pair_executor import PairExecutor
from nautilus_engine.live.paper_perps import MIN_DAYS_FOR_SHARPE, PaperPerpsAccount
from nautilus_engine.live.planning import RebalanceAborted
from nautilus_engine.live.reconcile import PortfolioReconciler, RebalanceRequest
from nautilus_engine.live.risk_state import LiveRiskState

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("nautilus_cli")

MAKER_HELP = "Enter with post-only limit orders (default: only carry_trend does)"
TRIALS_HELP = "Variants you have tried, this one included. Raises the bar for calling the Sharpe ratio real"
LIQUIDATE_HELP = "Also close holdings outside --symbols (default: leave them alone)"


def load_closed_bars(args: argparse.Namespace, symbol: str) -> pd.DataFrame:
    """Completed candles for one symbol, with a warning when they are simulated."""
    df = MarketDataCatalog().load_ohlcv(
        asset_class=AssetClassType(args.asset),
        symbol=symbol,
        timeframe=args.timeframe,
        limit=args.bars,
        days=args.days,
        refresh=args.refresh,
        allow_synthetic_fallback=args.allow_synthetic,
        closed_only=True,
    )
    logger.info("Loaded %d bars for %s (%s, %s)", len(df), symbol, args.timeframe, data_source(df))
    if is_synthetic(df):
        logger.warning("%s uses SIMULATED data. The result says nothing about the real market", symbol)
    return df


def backtest_settings(args: argparse.Namespace, **overrides: Any) -> BacktestSettings:
    return BacktestSettings(
        initial_capital=args.capital,
        asset_class=AssetClassType(args.asset),
        bar_timeframe=args.timeframe,
        use_futures_fees=not args.spot_fees,
        trials=args.trials,
        **overrides,
    )


def wants_maker(args: argparse.Namespace) -> bool:
    """Carry trend is designed for passive entries, the other strategies for market entries."""
    return args.strategy == "carry_trend" if args.maker is None else args.maker


def write_json(path: str, payload: Dict[str, Any]) -> None:
    if path:
        Path(path).write_text(json.dumps(payload, indent=2))


def cmd_backtest(args: argparse.Namespace) -> None:
    asset = AssetClassType(args.asset)
    df = load_closed_bars(args, args.symbol)
    maker = wants_maker(args)
    funding = funding_for_bars(args.symbol, df) if asset == AssetClassType.CRYPTO else None
    runner = NautilusBacktestRunner(
        backtest_settings(args, allow_shorting=not args.long_only, use_maker_entries=maker)
    )

    if args.strategy == "ml_walkforward":
        folds = runner.run_walk_forward_ml(
            symbol=args.symbol, df=df, asset_class=asset, timeframe=args.timeframe, n_folds=args.folds,
            funding=funding,
        )
        print_walk_forward(folds)
        write_json(args.json_out, asdict(folds))
        return

    if args.strategy == "carry_trend":
        report = runner.run_crypto_carry_trend(
            symbol=args.symbol,
            df=df,
            timeframe=args.timeframe,
            funding=funding,
            use_maker_entries=maker,
        )
    else:
        report = runner.run_adaptive_regime(
            symbol=args.symbol, df=df, asset_class=asset, timeframe=args.timeframe, funding=funding,
        )
    print(report.format_summary())
    write_json(args.json_out, report.summary_dict())


def print_walk_forward(wf: WalkForwardReport) -> None:
    print("\n" + "=" * 68)
    print(f"PURGED WALK-FORWARD OOS REPORT | {wf.symbol} ({wf.asset_class.upper()}) [{wf.timeframe}]")
    print("=" * 68)
    print(f"Folds:               {wf.n_folds}")
    print(f"OOS Total Return:    {wf.oos_total_return_pct:+.2f}%")
    print(f"OOS Avg Sharpe:      {wf.oos_avg_sharpe:.3f}")
    print(f"Sharpe above zero?   {wf.oos_sharpe_confidence_pct:.1f}% likely (95% is the usual pass mark)")
    print(f"OOS Avg ML AUC:      {wf.oos_avg_auc:.4f}")
    print(f"OOS Max Drawdown:    {wf.oos_max_drawdown_pct:.2f}%")
    print(f"OOS Total Trades:    {wf.oos_total_trades} (Win Rate: {wf.oos_win_rate_pct:.1f}%)")
    print("-" * 68)
    for f in wf.folds:
        print(
            f"  Fold {f['fold']}: Ret={f['oos_return_pct']:+.2f}% | "
            f"Sharpe={f['oos_sharpe']:.2f} | AUC={f['oos_auc']:.3f} | "
            f"DD={f['oos_max_dd_pct']:.2f}% | Trades={f['oos_trades']}"
        )
    print("=" * 68)


def cmd_portfolio(args: argparse.Namespace) -> None:
    asset = AssetClassType(args.asset)
    universe = load_universe(
        MarketDataCatalog(),
        args.symbols,
        asset,
        args.timeframe,
        bars=args.bars,
        days=args.days,
        refresh=args.refresh,
        allow_synthetic=args.allow_synthetic,
        with_funding=not args.no_funding,
    )
    for symbol, reason in universe.skipped.items():
        logger.warning("Skipping %s: %s", symbol, reason)
    if universe.synthetic_symbols:
        logger.warning("SIMULATED data for: %s", ", ".join(universe.synthetic_symbols))

    runner = NautilusPortfolioRunner(
        backtest_settings(args, allow_shorting=not args.long_only, use_maker_entries=args.maker)
    )
    options: Dict[str, Any] = {
        "data_by_symbol": universe.frames,
        "asset_class": asset,
        "timeframe": args.timeframe,
        "funding": universe.funding,
        "top_k_long": args.top_k,
        "bottom_k_short": args.bottom_k,
        "rebalance_every_bars": args.rebalance_bars,
        "use_maker_rebalance": args.maker,
        "allow_shorting": not args.long_only,
    }
    if args.use_ml or args.walk_forward:
        folds = runner.run_walk_forward_portfolio(**options, n_folds=args.folds, ml_blend_weight=args.ml_weight)
        print_walk_forward_portfolio(folds)
        write_json(args.json_out, folds)
    else:
        report = runner.run_cross_sectional(**options)
        print(report.format_summary())
        write_json(args.json_out, report.to_dict())


def print_walk_forward_portfolio(wf: Dict[str, Any]) -> None:
    print("\n" + "=" * 74)
    print(
        f"PURGED WALK-FORWARD ML PORTFOLIO | {wf['asset_class'].upper()} "
        f"({len(wf['symbols'])} symbols) [{wf['timeframe']}]"
    )
    print("=" * 74)
    print(f"Initial -> Final:    ${wf['initial_capital']:,.2f} -> ${wf['final_equity']:,.2f}")
    print(f"OOS Total Return:    {wf['oos_total_return_pct']:+.2f}%")
    print(f"OOS Avg Sharpe:      {wf['oos_avg_sharpe']:.3f}")
    print(f"Sharpe above zero?   {wf['oos_sharpe_confidence_pct']:.1f}% likely (95% is the usual pass mark)")
    print(f"OOS Avg Rank IC:     {wf['oos_avg_rank_ic']:+.4f}")
    print(f"OOS Max Drawdown:    {wf['oos_max_drawdown_pct']:.2f}%")
    print(
        f"OOS Trades / Win%:   {wf['oos_total_trades']} / {wf['oos_win_rate_pct']:.1f}% "
        f"| Fees: ${wf['total_commissions']:.2f} | Funding: ${wf['net_funding']:+.2f}"
    )
    print("-" * 74)
    for f in wf["folds"]:
        print(
            f"  Fold {f['fold']} ({f['test_start'][:10]}..{f['test_end'][:10]}): "
            f"Ret={f['oos_return_pct']:+.2f}% | Sharpe={f['oos_sharpe']:.2f} | "
            f"RankIC={f['oos_rank_ic']:+.3f} (validation {f['val_rank_ic']:+.3f}) | "
            f"DD={f['oos_max_dd_pct']:.2f}% | PF={f['oos_profit_factor']:.2f}"
        )
    print("=" * 74)


def cmd_multi(args: argparse.Namespace) -> None:
    asset = AssetClassType(args.asset)
    maker = wants_maker(args)
    runner = NautilusBacktestRunner(backtest_settings(args, use_maker_entries=maker))

    print(
        f"\n{'Symbol':<10} {'Return':>9} {'Sharpe':>8} {'MaxDD':>8} {'WinRate':>8} "
        f"{'PF':>7} {'Trades':>7} {'Fees':>9} {'Mkr/Tkr':>9}"
    )
    print("-" * 85)
    reports = []
    for sym in args.symbols:
        try:
            df = load_closed_bars(args, sym)
            funding = funding_for_bars(sym, df) if asset == AssetClassType.CRYPTO else None
            if args.strategy == "carry_trend" and asset == AssetClassType.CRYPTO:
                rep = runner.run_crypto_carry_trend(
                    symbol=sym, df=df, timeframe=args.timeframe,
                    funding=funding, use_maker_entries=maker, include_telemetry=False,
                )
            else:
                rep = runner.run_adaptive_regime(
                    symbol=sym, df=df, asset_class=asset, timeframe=args.timeframe,
                    include_telemetry=False, funding=funding,
                )
            reports.append(rep)
            print(
                f"{rep.symbol:<10} {rep.total_return_pct:>+8.2f}% {rep.sharpe_ratio:>8.2f} "
                f"{rep.max_drawdown_pct:>7.2f}% {rep.win_rate_pct:>7.1f}% {rep.profit_factor:>7.2f} "
                f"{rep.total_trades:>7d} ${rep.total_commissions:>8.2f} {rep.maker_fills:>4d}/{rep.taker_fills:<4d}"
            )
        except Exception as exc:
            print(f"{sym:<10} FAILED: {exc}")

    if reports:
        n = len(reports)
        print("-" * 85)
        print(
            f"{'AVERAGE':<10} {sum(r.total_return_pct for r in reports)/n:>+8.2f}% "
            f"{sum(r.sharpe_ratio for r in reports)/n:>8.2f} "
            f"{sum(r.max_drawdown_pct for r in reports)/n:>7.2f}% "
            f"{sum(r.win_rate_pct for r in reports)/n:>7.1f}% "
            f"{sum(r.profit_factor for r in reports)/n:>7.2f} "
            f"{sum(r.total_trades for r in reports)/n:>7.1f}"
        )


def cmd_book(args: argparse.Namespace) -> None:
    prices = load_book_prices(refresh=args.refresh)
    start = pd.Timestamp(args.start, tz="UTC") if args.start else FIRST_TEST_DAY
    periods = {"Whole period": (start, None)}
    if start < UNSEEN_FROM:
        periods["Before 2024, used to size the sleeves"] = (start, UNSEEN_FROM - pd.Timedelta(days=1))
        periods["From 2024, unseen when the rules were fixed"] = (UNSEEN_FROM, None)

    results = {}
    print("Diversified daily book, net of costs. Sharpe ratios are measured above Treasury bills.")
    for label, (first, last) in periods.items():
        runs = backtest_book(prices, first, last, cost_multiplier=args.cost_multiplier, trials=args.trials)
        results[label] = [run.to_dict() for run in runs]
        print(f"\n{label}")
        print(f"{'':<22}{'Return/yr':>10}{'Volatility':>12}{'Max loss':>10}{'Sharpe':>8}{'Beats cash?':>13}{'Costs/yr':>10}")
        for run in runs:
            s = run.stats
            print(
                f"{run.name:<22}{s.annualized_return_pct:>+9.1f}%{s.volatility_annual_pct:>11.1f}%"
                f"{s.max_drawdown_pct:>9.1f}%{s.sharpe_ratio:>8.2f}{s.sharpe_confidence_pct:>12.0f}%"
                f"{run.yearly_cost_pct:>9.2f}%"
            )
    print("\nBeats cash? is the chance that the true Sharpe ratio is above zero. 95% is the usual pass mark.")
    print("The timing earns its keep only where the timed book beats the same assets untimed.")
    write_json(args.json_out, results)


def cmd_live_book(args: argparse.Namespace) -> None:
    run_rebalance(
        BookExecutor(BookMode(args.mode)),
        book_request(dry_run=not args.execute, simulated_equity=args.equity),
    )


def cmd_paper_pair(args: argparse.Namespace) -> None:
    path = get_settings().paper_pair_path
    if path.exists() and args.capital is not None:
        sys.exit(f"error: {path} is already open. Run without --capital, or move the file away to start over")
    if args.status and not path.exists():
        sys.exit("error: No paper account yet. Run paper-pair without --status to open one")

    account = PaperPerpsAccount(path, 100_000.0 if args.capital is None else args.capital)
    results: Dict[str, Any] = {}
    if args.status:
        account.get_account()
    else:
        results["rebalance"] = PairExecutor(account).rebalance()
        print_paper_orders(results["rebalance"])
    results["account"] = account.report()
    print_paper_account(results["account"])
    write_json(args.json_out, results)
    if not args.status and not results["rebalance"]["ok"]:
        sys.exit(1)


def print_paper_orders(result: Dict[str, Any]) -> None:
    filled = [order for order in result["orders"] if order["status"] == "SUBMITTED"]
    traded = sum(order["est_notional"] for order in filled)
    print(f"Signals of {result['diagnostics']['decided_on']}: {len(filled)} paper trades worth ${traded:,.0f}")
    for order in result["orders"]:
        if order["status"] != "SUBMITTED":
            print(f"  {order['status']} {order['side']} {order['symbol']}: {order['reason']}")


def print_paper_account(report: Dict[str, Any]) -> None:
    sharpe, days = report["sharpe_ratio"], report["days_recorded"]
    sides = {
        "Long": {s: w for s, w in report["positions"].items() if w > 0},
        "Short": {s: w for s, w in report["positions"].items() if w < 0},
    }
    print(f"\nCrypto pair, paper account opened on {report['opened'][:10]}")
    print(f"  Equity        ${report['equity']:,.2f} ({report['return_pct']:+.2f}% on ${report['starting_capital']:,.0f})")
    print(f"  Worst loss    {report['worst_loss_pct']:.2f}% ({days} day{'' if days == 1 else 's'} recorded)")
    print(f"  Sharpe ratio  {f'{sharpe:.2f}' if sharpe is not None else f'after {MIN_DAYS_FOR_SHARPE} days'}")
    print(f"  Funding       ${report['funding']:+,.2f}, fees ${report['fees']:,.2f} on ${report['traded']:,.0f} traded")
    for side, weights in sides.items():
        largest = sorted(weights.items(), key=lambda item: -abs(item[1]))[:5]
        names = ", ".join(f"{symbol.removesuffix('USDT')} {abs(weight):.1%}" for symbol, weight in largest)
        print(f"  {side:<13} {sum(abs(w) for w in weights.values()):.1%} in {len(weights)} markets. Largest: {names or 'none'}")


def cmd_live_binance(args: argparse.Namespace) -> None:
    node = build_binance_trading_node(
        symbols=args.symbols,
        timeframe=args.timeframe,
        testnet=not args.mainnet,
        futures=not args.spot,
    )
    try:
        node.run()
    finally:
        node.dispose()


def cmd_live_alpaca(args: argparse.Namespace) -> None:
    run_rebalance(
        AlpacaLiveExecutor(),
        RebalanceRequest(
            symbols=tuple(args.symbols),
            timeframe=args.timeframe,
            top_k_long=args.top_k,
            use_ml=not args.no_ml,
            passive_orders=not args.market_orders,
            dry_run=not args.execute,
            allow_synthetic=args.allow_synthetic,
            liquidate_unlisted=args.liquidate_unlisted,
        ),
    )


def cmd_live_binance_portfolio(args: argparse.Namespace) -> None:
    run_rebalance(
        BinanceLiveExecutor(BinanceTestnetClient(testnet=not args.mainnet, futures=not args.spot)),
        RebalanceRequest(
            symbols=tuple(args.symbols),
            timeframe=args.timeframe,
            top_k_long=args.top_k,
            bottom_k_short=args.bottom_k,
            allow_shorting=not args.long_only,
            use_ml=not args.no_ml,
            passive_orders=not args.market_orders,
            dry_run=not args.execute,
            allow_synthetic=args.allow_synthetic,
            liquidate_unlisted=args.liquidate_unlisted,
        ),
    )


def run_rebalance(executor: PortfolioReconciler, request: RebalanceRequest) -> None:
    """Print the outcome. Any order that did not go through makes the exit code 1."""
    result = executor.reconcile_portfolio(request)
    print(json.dumps(result, indent=2))
    if not result["ok"]:
        sys.exit(1)


def cmd_live_risk(args: argparse.Namespace) -> None:
    settings = get_settings()
    state = LiveRiskState(settings.live_state_path, settings.risk)
    if args.reset:
        if not state.reset(args.reset):
            sys.exit(f"No record for '{args.reset}'. Known accounts: {', '.join(state.load()) or 'none'}")
        print(f"Reset {args.reset}. The next rebalance measures drawdown from its current equity.")
        return
    print(json.dumps(state.load(), indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="NautilusTrader Institutional Hybrid Engine CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_bt = sub.add_parser("backtest", help="Run a deterministic NautilusTrader backtest")
    p_bt.add_argument("--asset", choices=["crypto", "equities"], default="crypto")
    p_bt.add_argument("--symbol", default="BTCUSDT")
    p_bt.add_argument("--timeframe", default="1d")
    p_bt.add_argument("--strategy", choices=["adaptive", "carry_trend", "ml_walkforward"], default="adaptive")
    p_bt.add_argument("--capital", type=float, default=100_000.0)
    p_bt.add_argument("--bars", type=int, default=2000)
    p_bt.add_argument("--days", type=int, default=730)
    p_bt.add_argument("--folds", type=int, default=3)
    p_bt.add_argument("--maker", action=argparse.BooleanOptionalAction, default=None, help=MAKER_HELP)
    p_bt.add_argument("--spot-fees", action="store_true")
    p_bt.add_argument("--trials", type=int, default=1, help=TRIALS_HELP)
    p_bt.add_argument("--long-only", action="store_true")
    p_bt.add_argument("--refresh", action="store_true")
    p_bt.add_argument("--allow-synthetic", action="store_true")
    p_bt.add_argument("--json-out", default="")
    p_bt.set_defaults(func=cmd_backtest)

    p_port = sub.add_parser("portfolio", help="Run multi-asset Cross-Sectional Portfolio backtest in one Nautilus engine")
    p_port.add_argument("--asset", choices=["crypto", "equities"], default="equities")
    p_port.add_argument("--symbols", nargs="+", default=["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AMD", "JPM", "V", "SPY", "QQQ"])
    p_port.add_argument("--timeframe", default="1d")
    p_port.add_argument("--capital", type=float, default=100_000.0)
    p_port.add_argument("--bars", type=int, default=1500)
    p_port.add_argument("--days", type=int, default=730)
    p_port.add_argument("--top-k", type=int, default=3)
    p_port.add_argument("--bottom-k", type=int, default=2)
    p_port.add_argument("--rebalance-bars", type=int, default=21)
    p_port.add_argument("--use-ml", action="store_true", help="Enable Purged Cross-Sectional ML Ranker (runs strict OOS walk-forward)")
    p_port.add_argument("--walk-forward", action="store_true", help="Run strictly out-of-sample walk-forward ML portfolio")
    p_port.add_argument("--ml-weight", type=float, default=0.45, help="Blend weight for ML ranker [0..1]")
    p_port.add_argument("--folds", type=int, default=3)
    p_port.add_argument("--maker", action="store_true")
    p_port.add_argument("--spot-fees", action="store_true")
    p_port.add_argument("--trials", type=int, default=1, help=TRIALS_HELP)
    p_port.add_argument("--long-only", action="store_true")
    p_port.add_argument("--no-funding", action="store_true")
    p_port.add_argument("--refresh", action="store_true")
    p_port.add_argument("--allow-synthetic", action="store_true")
    p_port.add_argument("--json-out", default="")
    p_port.set_defaults(func=cmd_portfolio)

    p_multi = sub.add_parser("multi", help="Benchmark multiple symbols independently with NautilusTrader")
    p_multi.add_argument("--asset", choices=["crypto", "equities"], default="crypto")
    p_multi.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT", "SOLUSDT"])
    p_multi.add_argument("--strategy", choices=["adaptive", "carry_trend"], default="adaptive")
    p_multi.add_argument("--timeframe", default="1d")
    p_multi.add_argument("--capital", type=float, default=100_000.0)
    p_multi.add_argument("--bars", type=int, default=2000)
    p_multi.add_argument("--days", type=int, default=730)
    p_multi.add_argument("--maker", action=argparse.BooleanOptionalAction, default=None, help=MAKER_HELP)
    p_multi.add_argument("--spot-fees", action="store_true")
    p_multi.add_argument("--trials", type=int, default=1, help=TRIALS_HELP)
    p_multi.add_argument("--refresh", action="store_true")
    p_multi.add_argument("--allow-synthetic", action="store_true")
    p_multi.set_defaults(func=cmd_multi)

    p_live = sub.add_parser("live-binance", help="Launch native NautilusTrader Binance TradingNode")
    p_live.add_argument("--symbols", nargs="+", default=["BTCUSDT"])
    p_live.add_argument("--timeframe", default="1d")
    p_live.add_argument("--mainnet", action="store_true", help="Connect to Binance mainnet (default: testnet)")
    p_live.add_argument("--spot", action="store_true", help="Use Binance Spot (default: USDT-M Futures)")
    p_live.set_defaults(func=cmd_live_binance)

    p_alp = sub.add_parser("live-alpaca", help="Reconcile US Equities portfolio on Alpaca Paper/Live (default: dry-run)")
    p_alp.add_argument("--symbols", nargs="+", default=["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AMD", "JPM", "V", "SPY", "QQQ"])
    p_alp.add_argument("--timeframe", default="1d")
    p_alp.add_argument("--top-k", type=int, default=3)
    p_alp.add_argument("--no-ml", action="store_true")
    p_alp.add_argument("--market-orders", action="store_true")
    p_alp.add_argument("--execute", action="store_true", help="Submit live paper/broker orders (default: dry-run preview)")
    p_alp.add_argument("--liquidate-unlisted", action="store_true", help=LIQUIDATE_HELP)
    p_alp.add_argument("--allow-synthetic", action="store_true", help="Dry runs only")
    p_alp.set_defaults(func=cmd_live_alpaca)

    p_bport = sub.add_parser("live-binance-portfolio", help="Reconcile Crypto portfolio on Binance Testnet/Live (Maker-First)")
    p_bport.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "AVAXUSDT", "LINKUSDT", "ADAUSDT"])
    p_bport.add_argument("--timeframe", default="1d")
    p_bport.add_argument("--top-k", type=int, default=3)
    p_bport.add_argument("--bottom-k", type=int, default=2)
    p_bport.add_argument("--long-only", action="store_true")
    p_bport.add_argument("--no-ml", action="store_true")
    p_bport.add_argument("--market-orders", action="store_true")
    p_bport.add_argument("--mainnet", action="store_true")
    p_bport.add_argument("--spot", action="store_true")
    p_bport.add_argument("--execute", action="store_true", help="Submit signed exchange orders (default: dry-run preview)")
    p_bport.add_argument("--liquidate-unlisted", action="store_true", help=LIQUIDATE_HELP)
    p_bport.add_argument("--allow-synthetic", action="store_true", help="Dry runs only")
    p_bport.set_defaults(func=cmd_live_binance_portfolio)

    p_book = sub.add_parser("book", help="Backtest the diversified daily book against the same assets untimed")
    p_book.add_argument("--start", default="", help="First day, YYYY-MM-DD (default: 2018-08-01)")
    p_book.add_argument("--cost-multiplier", type=float, default=1.0, help="2 doubles every trading cost")
    p_book.add_argument("--trials", type=int, default=1, help=TRIALS_HELP)
    p_book.add_argument("--refresh", action="store_true")
    p_book.add_argument("--json-out", default="")
    p_book.set_defaults(func=cmd_book)

    p_lbook = sub.add_parser("live-book", help="Reconcile the diversified book on Alpaca Paper/Live (default: dry-run)")
    p_lbook.add_argument("--mode", choices=[mode.value for mode in BookMode], required=True,
                         help="timed: trade the rules. passive: hold the same assets all the time")
    p_lbook.add_argument("--equity", type=float, default=100_000.0, help="Account size assumed by dry runs")
    p_lbook.add_argument("--execute", action="store_true", help="Submit paper/broker orders (default: dry-run preview)")
    p_lbook.set_defaults(func=cmd_live_book)

    p_pair = sub.add_parser("paper-pair", help="Trade the crypto pair in a local paper account. Run once a day after 00:00 UTC")
    p_pair.add_argument("--capital", type=float, help="Starting capital of a new account (default: 100000)")
    p_pair.add_argument("--status", action="store_true", help="Show the account without trading")
    p_pair.add_argument("--json-out", default="")
    p_pair.set_defaults(func=cmd_paper_pair)

    p_risk = sub.add_parser("live-risk", help="Show or reset the drawdown baselines of live accounts")
    p_risk.add_argument("--reset", metavar="ACCOUNT", help="Resume an account halted by drawdown, e.g. alpaca:paper")
    p_risk.set_defaults(func=cmd_live_risk)

    args = parser.parse_args()
    try:
        args.func(args)
    except (RebalanceAborted, BookDataError, BinanceDataError, BrokerError, PermissionError, ValueError) as exc:
        sys.exit(f"error: {exc}")


if __name__ == "__main__":
    main()
