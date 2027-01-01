"""
Read-only research jobs: chart history, forecasts and backtests.

Plain blocking functions. The API runs them in worker threads, so they must not
touch the hub's ledgers. Every result says where its candles came from.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List

import pandas as pd

from dashboard.candles import build_candle_payload
from dashboard.schemas import BacktestRequest, ForecastRequest, PortfolioBacktestRequest
from nautilus_engine.backtest.portfolio_runner import NautilusPortfolioRunner
from nautilus_engine.backtest.runner import NautilusBacktestRunner
from nautilus_engine.config import AssetClassType, BacktestSettings
from nautilus_engine.data.catalog import MarketDataCatalog, data_source, is_synthetic
from nautilus_engine.data.crypto_derivatives import align_derivatives_to_ohlcv, fetch_funding_history
from nautilus_engine.data.universe import MIN_FUNDING_DAYS, load_universe
from nautilus_engine.features.streaming import StreamingFeatureEngine
from nautilus_engine.timeframes import timeframe_seconds

INDICATOR_WARMUP_BARS = 65
MIN_CHART_BARS = 20
TELEMETRY_TAIL = 200

ASSET_CLASS_BY_MARKET = {"crypto": AssetClassType.CRYPTO, "stocks": AssetClassType.EQUITIES}


def provenance(df: pd.DataFrame) -> Dict[str, Any]:
    return {"data_source": data_source(df), "synthetic": is_synthetic(df)}


def normalize_symbol(market: str, symbol: str) -> str:
    """Accept `btc` for `BTCUSDT`. Equity tickers only change case."""
    sym = symbol.strip().upper()
    if market == "crypto" and not sym.endswith("USDT") and "/" not in sym:
        return f"{sym}USDT"
    return sym


def candle_history(
    catalog: MarketDataCatalog,
    market: str,
    symbol: str,
    timeframe: str,
    *,
    days: int,
    max_bars: int,
    refresh: bool = False,
    allow_synthetic: bool = False,
) -> Dict[str, Any]:
    """The last `days` of candles with every indicator, including the forming candle."""
    asset_class = ASSET_CLASS_BY_MARKET[market]
    bars_per_day = 86_400 // timeframe_seconds(timeframe)
    if asset_class == AssetClassType.CRYPTO:
        limit = min(max_bars + INDICATOR_WARMUP_BARS, max(160, days * bars_per_day + INDICATOR_WARMUP_BARS))
        fetch_days = days
    else:
        limit = max_bars + INDICATOR_WARMUP_BARS
        fetch_days = max(days + 90, 120) if timeframe == "1d" else max(days + 12, 15)

    df = catalog.load_ohlcv(
        asset_class=asset_class,
        symbol=symbol,
        timeframe=timeframe,
        limit=limit,
        days=fetch_days,
        refresh=refresh,
        allow_synthetic_fallback=allow_synthetic,
    )
    if df is None or df.empty:
        raise ValueError(f"No historical OHLCV bars available for {symbol} ({timeframe}, {days}d)")

    engine = StreamingFeatureEngine(warmup_bars=55)
    candles: List[Dict[str, Any]] = []
    indicators: Dict[str, Any] = {}
    for ts, *ohlcv in df[["open", "high", "low", "close", "volume"]].astype(float).itertuples():
        indicators = engine.update_ohlcv(*ohlcv, ts_ns=int(ts.value)).to_dashboard_dict()
        candles.append(build_candle_payload(*ohlcv, int(ts.value), indicators))

    cutoff = candles[-1]["timestamp"] - days * 86_400
    visible = [c for c in candles if c["timestamp"] >= cutoff]
    if len(visible) < MIN_CHART_BARS:
        visible = candles
    visible = visible[-max_bars:]
    return {
        "ok": True,
        "market": market,
        "symbol": symbol,
        "timeframe": timeframe,
        "days": days,
        "bar_count": len(visible),
        "candles": visible,
        "latest_indicators": indicators,
        **provenance(df),
    }


def forecast(catalog: MarketDataCatalog, req: ForecastRequest) -> Dict[str, Any]:
    from nautilus_engine.ml.foundation_models import get_foundation_manager

    symbol = normalize_symbol(req.market, req.symbol)
    asset_class = ASSET_CLASS_BY_MARKET[req.market]
    df = catalog.load_ohlcv(
        asset_class=asset_class,
        symbol=symbol,
        timeframe=req.timeframe,
        limit=min(1500, max(200, req.days * 86_400 // timeframe_seconds(req.timeframe))),
        days=max(req.days + 10, 15) if asset_class == AssetClassType.EQUITIES else req.days,
        allow_synthetic_fallback=req.allow_synthetic,
    )
    if df is None or len(df) < 20:
        raise ValueError(f"Insufficient historical bars for {symbol} ({req.timeframe}) forecast")

    manager = get_foundation_manager()
    result = manager.forecast(
        symbol=symbol,
        df=df,
        timeframe=req.timeframe,
        horizon=req.horizon,
        model=req.model,
        chronos_size=req.chronos_size,
        timesfm_version=req.timesfm_version,
        context_note=req.context_note,
    )
    return {
        "ok": True,
        "forecast": result.to_dict(),
        "hardware": manager.hw.to_dict(),
        **provenance(df),
    }


def backtest(catalog: MarketDataCatalog, req: BacktestRequest) -> Dict[str, Any]:
    asset_class = AssetClassType(req.asset_class)
    df = catalog.load_ohlcv(
        asset_class=asset_class,
        symbol=req.symbol,
        timeframe=req.timeframe,
        limit=req.bars,
        days=req.days,
        allow_synthetic_fallback=req.allow_synthetic,
        closed_only=True,
    )
    runner = NautilusBacktestRunner(
        BacktestSettings(
            initial_capital=req.capital,
            asset_class=asset_class,
            bar_timeframe=req.timeframe,
            allow_shorting=req.allow_shorting,
            use_maker_entries=req.use_maker_entries,
        )
    )
    if req.strategy == "ml_walkforward":
        folds = runner.run_walk_forward_ml(
            symbol=req.symbol, df=df, asset_class=asset_class, timeframe=req.timeframe, n_folds=req.folds,
        )
        return {"mode": req.strategy, "report": asdict(folds), **provenance(df)}

    if req.strategy == "carry_trend":
        funding = {}
        if asset_class == AssetClassType.CRYPTO:
            history = fetch_funding_history(req.symbol, days=max(MIN_FUNDING_DAYS, req.days))
            funding = align_derivatives_to_ohlcv(df, history)
        report = runner.run_crypto_carry_trend(
            symbol=req.symbol,
            df=df,
            timeframe=req.timeframe,
            derivatives_lookup=funding,
            use_maker_entries=req.use_maker_entries,
        )
    else:
        report = runner.run_adaptive_regime(
            symbol=req.symbol, df=df, asset_class=asset_class, timeframe=req.timeframe,
        )
    return {
        "mode": req.strategy,
        "report": report.summary_dict(),
        "telemetry_tail": report.telemetry[-TELEMETRY_TAIL:],
        **provenance(df),
    }


def portfolio_backtest(catalog: MarketDataCatalog, req: PortfolioBacktestRequest) -> Dict[str, Any]:
    asset_class = AssetClassType(req.asset_class)
    universe = load_universe(
        catalog,
        req.symbols,
        asset_class,
        req.timeframe,
        bars=req.bars,
        days=req.days,
        allow_synthetic=req.allow_synthetic,
    )
    runner = NautilusPortfolioRunner(
        BacktestSettings(
            initial_capital=req.capital,
            asset_class=asset_class,
            bar_timeframe=req.timeframe,
            allow_shorting=req.allow_shorting,
            use_maker_entries=req.use_maker_rebalance,
        )
    )
    options: Dict[str, Any] = {
        "data_by_symbol": universe.frames,
        "asset_class": asset_class,
        "timeframe": req.timeframe,
        "derivatives_by_symbol": universe.funding,
        "top_k_long": req.top_k_long,
        "bottom_k_short": req.bottom_k_short,
        "rebalance_every_bars": req.rebalance_every_bars,
        "use_maker_rebalance": req.use_maker_rebalance,
        "allow_shorting": req.allow_shorting,
    }
    if req.use_ml or req.walk_forward:
        mode = "portfolio_ml_wf"
        report = runner.run_walk_forward_portfolio(
            **options, n_folds=req.folds, ml_blend_weight=req.ml_blend_weight,
        )
    else:
        mode = "portfolio"
        report = runner.run_cross_sectional(**options).to_dict()
    return {
        "mode": mode,
        "report": report,
        "skipped_symbols": universe.skipped,
        "data_source": ", ".join(sorted({data_source(df) for df in universe.frames.values()})),
        "synthetic": bool(universe.synthetic_symbols),
    }
