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
    python nautilus_cli.py live-binance --symbols BTCUSDT ETHUSDT --timeframe 15m --testnet
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Dict

from nautilus_engine.backtest.portfolio_runner import NautilusPortfolioRunner
from nautilus_engine.backtest.runner import NautilusBacktestRunner
from nautilus_engine.config import AssetClassType, BacktestSettings
from nautilus_engine.data.catalog import MarketDataCatalog
from nautilus_engine.data.crypto_derivatives import (
    align_derivatives_to_ohlcv,
    fetch_funding_history,
)
from nautilus_engine.live.alpaca_executor import AlpacaLiveExecutor
from nautilus_engine.live.binance_executor import BinanceLiveExecutor, BinanceTestnetClient
from nautilus_engine.live.node import build_binance_trading_node

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("nautilus_cli")


def cmd_backtest(args: argparse.Namespace) -> None:
    asset = AssetClassType(args.asset)
    catalog = MarketDataCatalog()
    df = catalog.load_ohlcv(
        asset_class=asset,
        symbol=args.symbol,
        timeframe=args.timeframe,
        limit=args.bars,
        days=args.days,
        refresh=args.refresh,
        allow_synthetic_fallback=args.allow_synthetic,
    )
    logger.info("Loaded %d bars for %s (%s, %s)", len(df), args.symbol, asset.value, args.timeframe)

    settings = BacktestSettings(
        initial_capital=args.capital,
        asset_class=asset,
        bar_timeframe=args.timeframe,
        use_futures_fees=not args.spot_fees,
        allow_shorting=not args.long_only,
        use_maker_entries=args.maker,
    )
    runner = NautilusBacktestRunner(settings=settings)

    if args.strategy == "adaptive":
        report = runner.run_adaptive_regime(symbol=args.symbol, df=df, asset_class=asset, timeframe=args.timeframe)
        print(report.format_summary())
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(report.summary_dict(), indent=2))
    elif args.strategy == "carry_trend":
        deriv_lookup = {}
        if asset == AssetClassType.CRYPTO:
            fdf = fetch_funding_history(args.symbol, days=max(90, args.days))
            deriv_lookup = align_derivatives_to_ohlcv(df, fdf)
            logger.info("Aligned %d funding/basis points for %s", len(deriv_lookup), args.symbol)
        report = runner.run_crypto_carry_trend(
            symbol=args.symbol,
            df=df,
            timeframe=args.timeframe,
            derivatives_lookup=deriv_lookup,
            use_maker_entries=args.maker or True,
        )
        print(report.format_summary())
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(report.summary_dict(), indent=2))
    elif args.strategy == "ml_walkforward":
        wf = runner.run_walk_forward_ml(
            symbol=args.symbol,
            df=df,
            asset_class=asset,
            timeframe=args.timeframe,
            n_folds=args.folds,
        )
        print("\n" + "=" * 68)
        print(f"PURGED WALK-FORWARD OOS REPORT | {wf.symbol} ({wf.asset_class.upper()}) [{wf.timeframe}]")
        print("=" * 68)
        print(f"Folds:               {wf.n_folds}")
        print(f"OOS Total Return:    {wf.oos_total_return_pct:+.2f}%")
        print(f"OOS Avg Sharpe:      {wf.oos_avg_sharpe:.3f}")
        print(f"OOS Avg ML AUC:      {wf.oos_avg_auc:.4f}")
        print(f"OOS Max Drawdown:    {wf.oos_max_drawdown_pct:.2f}%")
        print(f"OOS Total Trades:    {wf.oos_total_trades} (Win Rate: {wf.oos_win_rate_pct:.1f}%)")
        print("-" * 68)
        for f in wf.folds:
            print(
                f"  Fold {f['fold']}: Ret={f['oos_return_pct']:+.2f}% | "
                f"Sharpe={f['oos_sharpe']:.2f} | AUC={f['val_auc']:.3f} | "
                f"DD={f['oos_max_dd_pct']:.2f}% | Trades={f['oos_trades']}"
            )
        print("=" * 68)
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(wf.__dict__, indent=2))


def cmd_portfolio(args: argparse.Namespace) -> None:
    asset = AssetClassType(args.asset)
    catalog = MarketDataCatalog()
    data_by_symbol = {}
    deriv_by_symbol: Dict[str, Dict] = {}

    for sym in args.symbols:
        try:
            df = catalog.load_ohlcv(
                asset_class=asset,
                symbol=sym,
                timeframe=args.timeframe,
                limit=args.bars,
                days=args.days,
                refresh=args.refresh,
                allow_synthetic_fallback=args.allow_synthetic,
            )
            data_by_symbol[sym.upper()] = df
            if asset == AssetClassType.CRYPTO and not args.no_funding:
                fdf = fetch_funding_history(sym, days=max(90, args.days))
                if not fdf.empty:
                    deriv_by_symbol[sym.upper()] = align_derivatives_to_ohlcv(df, fdf)
        except Exception as exc:
            logger.warning("Skipping %s: %s", sym, exc)

    settings = BacktestSettings(
        initial_capital=args.capital,
        asset_class=asset,
        bar_timeframe=args.timeframe,
        use_futures_fees=not args.spot_fees,
        allow_shorting=not args.long_only,
        use_maker_entries=args.maker,
    )
    runner = NautilusPortfolioRunner(settings=settings)

    if args.use_ml or args.walk_forward:
        wf = runner.run_walk_forward_portfolio(
            data_by_symbol=data_by_symbol,
            asset_class=asset,
            timeframe=args.timeframe,
            derivatives_by_symbol=deriv_by_symbol,
            n_folds=args.folds,
            top_k_long=args.top_k,
            bottom_k_short=args.bottom_k,
            rebalance_every_bars=args.rebalance_bars,
            use_maker_rebalance=args.maker,
            allow_shorting=not args.long_only,
            ml_blend_weight=args.ml_weight,
        )
        print("\n" + "=" * 74)
        print(f"PURGED WALK-FORWARD ML PORTFOLIO | {asset.value.upper()} ({len(wf['symbols'])} symbols) [{wf['timeframe']}]")
        print("=" * 74)
        print(f"Initial -> Final:    ${wf['initial_capital']:,.2f} -> ${wf['final_equity']:,.2f}")
        print(f"OOS Total Return:    {wf['oos_total_return_pct']:+.2f}%")
        print(f"OOS Avg Sharpe:      {wf['oos_avg_sharpe']:.3f}")
        print(f"OOS Avg Rank IC:     {wf['oos_avg_rank_ic']:+.4f}")
        print(f"OOS Max Drawdown:    {wf['oos_max_drawdown_pct']:.2f}%")
        print(f"OOS Trades / Win%:   {wf['oos_total_trades']} / {wf['oos_win_rate_pct']:.1f}% | Fees: ${wf['total_commissions']:.2f}")
        print("-" * 74)
        for f in wf["folds"]:
            print(
                f"  Fold {f['fold']} ({f['test_start'][:10]}..{f['test_end'][:10]}): "
                f"Ret={f['oos_return_pct']:+.2f}% | Sharpe={f['oos_sharpe']:.2f} | "
                f"RankIC={f['val_rank_ic']:+.3f} (Top-Bot={f['val_top_bot_bps']:+.0f}bps) | "
                f"DD={f['oos_max_dd_pct']:.2f}% | PF={f['oos_profit_factor']:.2f}"
            )
        print("=" * 74)
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(wf, indent=2))
    else:
        report = runner.run_cross_sectional(
            data_by_symbol=data_by_symbol,
            asset_class=asset,
            timeframe=args.timeframe,
            derivatives_by_symbol=deriv_by_symbol,
            top_k_long=args.top_k,
            bottom_k_short=args.bottom_k,
            rebalance_every_bars=args.rebalance_bars,
            use_maker_rebalance=args.maker,
            allow_shorting=not args.long_only,
        )
        print(report.format_summary())
        if args.json_out:
            Path(args.json_out).write_text(json.dumps(report.to_dict(), indent=2))


def cmd_multi(args: argparse.Namespace) -> None:
    asset = AssetClassType(args.asset)
    catalog = MarketDataCatalog()
    settings = BacktestSettings(
        initial_capital=args.capital,
        asset_class=asset,
        bar_timeframe=args.timeframe,
        use_futures_fees=not args.spot_fees,
        use_maker_entries=args.maker,
    )
    runner = NautilusBacktestRunner(settings=settings)

    print(f"\n{'Symbol':<10} {'Return':>9} {'Sharpe':>8} {'MaxDD':>8} {'WinRate':>8} {'PF':>7} {'Trades':>7} {'Fees':>9} {'Mkr/Tkr':>9}")
    print("-" * 85)
    reports = []
    for sym in args.symbols:
        try:
            df = catalog.load_ohlcv(
                asset_class=asset,
                symbol=sym,
                timeframe=args.timeframe,
                limit=args.bars,
                days=args.days,
                refresh=args.refresh,
                allow_synthetic_fallback=args.allow_synthetic,
            )
            if args.strategy == "carry_trend" and asset == AssetClassType.CRYPTO:
                fdf = fetch_funding_history(sym, days=max(90, args.days))
                deriv = align_derivatives_to_ohlcv(df, fdf)
                rep = runner.run_crypto_carry_trend(
                    symbol=sym, df=df, timeframe=args.timeframe,
                    derivatives_lookup=deriv, use_maker_entries=args.maker or True, include_telemetry=False,
                )
            else:
                rep = runner.run_adaptive_regime(
                    symbol=sym, df=df, asset_class=asset, timeframe=args.timeframe, include_telemetry=False,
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
    executor = AlpacaLiveExecutor()
    res = executor.reconcile_portfolio(
        symbols=args.symbols,
        timeframe=args.timeframe,
        top_k_long=args.top_k,
        use_ml=not args.no_ml,
        use_limit_orders=not args.market_orders,
        dry_run=not args.execute,
        allow_synthetic_fallback=args.allow_synthetic,
    )
    print(json.dumps(res, indent=2))


def cmd_live_binance_portfolio(args: argparse.Namespace) -> None:
    client = BinanceTestnetClient(testnet=not args.mainnet, futures=not args.spot)
    executor = BinanceLiveExecutor(client=client)
    res = executor.reconcile_portfolio(
        symbols=args.symbols,
        timeframe=args.timeframe,
        top_k_long=args.top_k,
        bottom_k_short=args.bottom_k,
        allow_shorting=not args.long_only,
        use_ml=not args.no_ml,
        post_only_maker=not args.market_orders,
        dry_run=not args.execute,
        allow_synthetic_fallback=args.allow_synthetic,
    )
    print(json.dumps(res, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="NautilusTrader Institutional Hybrid Engine CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_bt = sub.add_parser("backtest", help="Run a deterministic NautilusTrader backtest")
    p_bt.add_argument("--asset", choices=["crypto", "equities"], default="crypto")
    p_bt.add_argument("--symbol", default="BTCUSDT")
    p_bt.add_argument("--timeframe", default="15m")
    p_bt.add_argument("--strategy", choices=["adaptive", "carry_trend", "ml_walkforward"], default="adaptive")
    p_bt.add_argument("--capital", type=float, default=100_000.0)
    p_bt.add_argument("--bars", type=int, default=2000)
    p_bt.add_argument("--days", type=int, default=730)
    p_bt.add_argument("--folds", type=int, default=3)
    p_bt.add_argument("--maker", action="store_true", help="Enable Maker-First Post-Only limit entries")
    p_bt.add_argument("--spot-fees", action="store_true")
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
    p_multi.add_argument("--timeframe", default="15m")
    p_multi.add_argument("--capital", type=float, default=100_000.0)
    p_multi.add_argument("--bars", type=int, default=2000)
    p_multi.add_argument("--days", type=int, default=730)
    p_multi.add_argument("--maker", action="store_true")
    p_multi.add_argument("--spot-fees", action="store_true")
    p_multi.add_argument("--refresh", action="store_true")
    p_multi.add_argument("--allow-synthetic", action="store_true")
    p_multi.set_defaults(func=cmd_multi)

    p_live = sub.add_parser("live-binance", help="Launch native NautilusTrader Binance TradingNode")
    p_live.add_argument("--symbols", nargs="+", default=["BTCUSDT"])
    p_live.add_argument("--timeframe", default="15m")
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
    p_alp.add_argument("--allow-synthetic", action="store_true")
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
    p_bport.add_argument("--allow-synthetic", action="store_true")
    p_bport.set_defaults(func=cmd_live_binance_portfolio)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
