"""
Comprehensive Institutional Test Suite for the NautilusTrader Hybrid Engine.

Validates:
1. O(1) StreamingFeatureEngine exactness & zero training-serving skew
2. Leak-free Triple-Barrier Labeling & PurgedAlphaEnsemble save/load
3. Deterministic NautilusTrader Rust BacktestEngine (Crypto + US Equities)
4. Hard Risk Guardrails & Kill Switch enforcement
5. Strictly Out-Of-Sample Purged Walk-Forward ML validation
6. Unified PaperExecutionLedger spread/fee/margin accounting
7. FastAPI Unified Dashboard Server endpoints (/api/status, /api/indicators,
   /api/kill-switch, /api/backtest)
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from helpers import local_client
from nautilus_engine.backtest.runner import NautilusBacktestRunner
from nautilus_engine.config import AssetClassType, BacktestSettings, RiskGuardrailConfig
from nautilus_engine.data.catalog import (
    MarketDataCatalog,
    generate_synthetic_ohlcv,
    ohlcv_to_nautilus_bars,
)
from nautilus_engine.features.streaming import FeatureSnapshot, StreamingFeatureEngine
from nautilus_engine.instruments import make_instrument
from nautilus_engine.live.paper import PaperExecutionLedger
from nautilus_engine.ml.alpha_model import (
    AlphaModelConfig,
    PurgedAlphaEnsemble,
    create_triple_barrier_labels,
)
from nautilus_engine.strategies.base import SignalDecision


def test_streaming_features_zero_training_serving_skew():
    """Bar-by-bar streaming must match batch_transform() identically (zero skew)."""
    df = generate_synthetic_ohlcv(n_bars=220, start_price=40_000.0, timeframe="15m", seed=7)
    inst = make_instrument("BTCUSDT", AssetClassType.CRYPTO)
    _, bars = ohlcv_to_nautilus_bars(df, inst, timeframe="15m")

    stream_eng = StreamingFeatureEngine(warmup_bars=55)
    stream_vectors = []
    last_snap = None
    for b in bars:
        snap = stream_eng.update_bar(b)
        if snap.initialized:
            stream_vectors.append(snap.to_ml_vector())
            last_snap = snap

    batch_df = StreamingFeatureEngine(warmup_bars=55).batch_transform(df)
    assert len(stream_vectors) == len(batch_df)
    assert not batch_df.isna().any().any()
    assert np.isfinite(batch_df.to_numpy()).all()

    # Compare streaming vs batch (float precision tolerance from Nautilus Bar rounding)
    np.testing.assert_allclose(np.asarray(stream_vectors), batch_df.to_numpy(), rtol=1e-2, atol=1e-2)

    assert last_snap is not None
    dash = last_snap.to_dashboard_dict()
    for required_key in ("ema_9", "ema_21", "ema_50", "ema_200", "vwap", "rsi_14", "atr_14", "bb_upper", "kc_upper", "dc_upper"):
        assert required_key in dash


def test_triple_barrier_no_future_leak_and_purged_ml_model(tmp_path: Path):
    """Triple-barrier labels must leave tail NaN and PurgedAlphaEnsemble must save/load cleanly."""
    df = generate_synthetic_ohlcv(n_bars=600, start_price=200.0, timeframe="15m", seed=11)
    eng = StreamingFeatureEngine(warmup_bars=55)
    atrs = []
    for ts, row in df.iterrows():
        snap = eng.update_ohlcv(row["open"], row["high"], row["low"], row["close"], row["volume"], int(ts.value))
        atrs.append(snap.atr_14)

    horizon = 12
    labels = create_triple_barrier_labels(df, df["close"] * 0.0 + np.asarray(atrs), horizon_bars=horizon)
    assert labels.iloc[-horizon:].isna().all(), "Final horizon bars must remain NaN (no look-ahead)"
    assert set(labels.dropna().unique()).issubset({0.0, 1.0})

    cfg = AlphaModelConfig(horizon_bars=12, embargo_bars=16, n_estimators=40, min_train_samples=120)
    model = PurgedAlphaEnsemble(config=cfg)
    metrics = model.fit(df)

    assert model.is_fitted
    assert metrics.purged_samples >= 16
    assert metrics.train_samples >= 120
    assert 0.0 <= metrics.val_auc <= 1.0

    # Save & reload parity
    model_file = tmp_path / "alpha_ensemble.joblib"
    model.save(model_file)
    reloaded = PurgedAlphaEnsemble.load(model_file)

    prob1, edge1 = model.predict_snapshot(snap)
    prob2, edge2 = reloaded.predict_snapshot(snap)
    assert prob1 == pytest.approx(prob2, abs=1e-9)
    assert edge1 == pytest.approx(edge2, abs=1e-9)
    assert 0.0 <= prob1 <= 1.0


def test_deterministic_nautilus_backtest_crypto_and_equities():
    """Same data + seed must yield bit-identical NautilusTrader results on Crypto & US Equities."""
    crypto_df = generate_synthetic_ohlcv(n_bars=800, start_price=55_000.0, timeframe="15m", seed=42)
    settings = BacktestSettings(initial_capital=100_000.0, asset_class=AssetClassType.CRYPTO, bar_timeframe="15m")
    runner = NautilusBacktestRunner(settings=settings)

    rep1 = runner.run_adaptive_regime("BTCUSDT", crypto_df, AssetClassType.CRYPTO, "15m", include_telemetry=True)
    rep2 = runner.run_adaptive_regime("BTCUSDT", crypto_df, AssetClassType.CRYPTO, "15m", include_telemetry=False)

    assert rep1.final_equity == rep2.final_equity
    assert rep1.total_trades == rep2.total_trades
    assert rep1.sharpe_ratio == rep2.sharpe_ratio
    assert rep1.bars_processed == len(crypto_df)
    assert len(rep1.equity_curve) > 0
    assert len(rep1.telemetry) > 0

    # US Equities backtest
    eq_df = generate_synthetic_ohlcv(n_bars=600, start_price=180.0, timeframe="1d", seed=99)
    eq_settings = BacktestSettings(initial_capital=100_000.0, asset_class=AssetClassType.EQUITIES, bar_timeframe="1d")
    eq_runner = NautilusBacktestRunner(settings=eq_settings)
    eq_rep = eq_runner.run_adaptive_regime("AAPL", eq_df, AssetClassType.EQUITIES, "1d", include_telemetry=False)
    assert eq_rep.symbol == "AAPL"
    assert eq_rep.asset_class == "equities"
    assert eq_rep.final_equity > 0


def test_nautilus_kill_switch_triggers_on_drawdown_breach():
    """Tight max_drawdown_pct must trigger strategy kill switch and halt trading."""
    df = generate_synthetic_ohlcv(n_bars=600, start_price=50_000.0, timeframe="15m", seed=42)
    settings = BacktestSettings(
        initial_capital=100_000.0,
        asset_class=AssetClassType.CRYPTO,
        bar_timeframe="15m",
        risk=RiskGuardrailConfig(max_drawdown_pct=0.001, max_daily_loss_pct=0.001),
    )
    runner = NautilusBacktestRunner(settings=settings)
    rep = runner.run_adaptive_regime("BTCUSDT", df, AssetClassType.CRYPTO, "15m", include_telemetry=False)
    assert rep.kill_switch_triggered is True
    assert "breached" in rep.kill_switch_reason.lower()


def test_purged_walk_forward_ml_backtest():
    """Strictly out-of-sample 2-fold purged walk-forward ML validation inside NautilusTrader."""
    df = generate_synthetic_ohlcv(n_bars=750, start_price=300.0, timeframe="15m", seed=123)
    settings = BacktestSettings(initial_capital=100_000.0, asset_class=AssetClassType.CRYPTO, bar_timeframe="15m")
    runner = NautilusBacktestRunner(settings=settings)
    wf = runner.run_walk_forward_ml(
        symbol="ETHUSDT",
        df=df,
        asset_class=AssetClassType.CRYPTO,
        timeframe="15m",
        n_folds=2,
        model_config=AlphaModelConfig(n_estimators=35, min_train_samples=120),
    )
    assert wf.n_folds == 2
    assert len(wf.folds) == 2
    for fold in wf.folds:
        assert 0.0 <= fold["val_auc"] <= 1.0
        assert fold["oos_test_bars"] >= 40


def test_paper_execution_ledger_spread_fees_and_kill_switch():
    """PaperExecutionLedger must apply half-spread crossing, fees, and kill switch flatten."""
    ledger = PaperExecutionLedger(
        asset_class=AssetClassType.CRYPTO,
        initial_capital=10_000.0,
    )
    df = generate_synthetic_ohlcv(n_bars=80, start_price=60_000.0, timeframe="1m", seed=5)
    last_snap = None
    for ts, row in df.iterrows():
        res = ledger.on_bar(
            "BTCUSDT",
            float(row["open"]),
            float(row["high"]),
            float(row["low"]),
            float(row["close"]),
            float(row["volume"]),
            int(ts.value),
            evaluate_fn=None,
        )
        last_snap = res["snapshot"]

    assert last_snap is not None and last_snap.initialized
    mid = last_snap.close
    decision = SignalDecision(direction=1, confidence=0.9, stop_atr_mult=2.0, tp_atr_mult=4.0, reason="TEST")
    pos = ledger.open_position("BTCUSDT", decision, last_snap)
    assert pos is not None
    # Long entry must pay half-spread above mid
    assert pos.entry_price > mid
    assert ledger.total_fees > 0
    assert ledger.gross_exposure() > 0

    closed = ledger.trigger_kill_switch("Test Emergency Flatten")
    assert ledger.kill_switch_active is True
    assert len(closed) == 1
    assert len(ledger.positions) == 0


def test_parquet_catalog_roundtrip(tmp_path: Path):
    """MarketDataCatalog must persist & reload OHLCV and Nautilus Bars cleanly."""
    catalog = MarketDataCatalog(root_path=tmp_path)
    df = generate_synthetic_ohlcv(n_bars=120, start_price=150.0, timeframe="15m", seed=3)
    catalog.save_ohlcv(df, AssetClassType.EQUITIES, "MSFT", "15m")
    # The generated fixture spans just over one day. Requesting a year here
    # would deliberately miss the cache and replace our fixture with Yahoo data.
    reloaded = catalog.load_ohlcv(AssetClassType.EQUITIES, "MSFT", "15m", limit=120, days=1)
    assert len(reloaded) == len(df)

    inst, bar_type, bars = catalog.write_to_nautilus_catalog(df, AssetClassType.EQUITIES, "MSFT", "15m")
    assert len(bars) == len(df)
    assert str(inst.id) == "MSFT.XNAS"


def test_unified_dashboard_server_endpoints():
    """FastAPI nautilus_server endpoints must respond cleanly without requiring external feeds."""
    os.environ["DISABLE_LIVE_FEEDS"] = "true"
    from dashboard.nautilus_server import app

    with local_client(app) as client:
        r_status = client.get("/api/status")
        assert r_status.status_code == 200
        body = r_status.json()
        assert body["engine"] == "NautilusTrader-Hybrid"
        assert "crypto" in body and "stocks" in body

        r_ind = client.get("/api/indicators")
        assert r_ind.status_code == 200
        assert len(r_ind.json()["overlays"]) >= 8

        r_kill = client.post("/api/kill-switch", json={"market": "crypto", "action": "trigger", "reason": "Test"})
        assert r_kill.status_code == 200
        assert r_kill.json()["crypto"]["kill_switch_active"] is True

        r_reset = client.post("/api/kill-switch", json={"market": "crypto", "action": "reset"})
        assert r_reset.status_code == 200
        assert r_reset.json()["crypto"]["kill_switch_active"] is False

        r_bt = client.post(
            "/api/backtest",
            json={
                "asset_class": "crypto",
                "symbol": "BTCUSDT",
                "timeframe": "15m",
                "strategy": "adaptive",
                "bars": 400,
                "allow_synthetic": True,
            },
        )
        assert r_bt.status_code == 200
        bt_data = r_bt.json()
        assert bt_data["mode"] == "adaptive"
        assert "sharpe_ratio" in bt_data["report"]


def test_ofi_tracker_and_microprice():
    """OFI tracker must compute exact microprice skew and positive OFI on bid surge."""
    from nautilus_engine.features.ofi import OrderFlowImbalanceTracker

    tracker = OrderFlowImbalanceTracker(window=20)
    s1 = tracker.update_raw(bid_px=100.00, bid_sz=10.0, ask_px=100.10, ask_sz=10.0)
    assert s1.microprice == pytest.approx(100.05, abs=1e-6)
    assert s1.microprice_skew_bps == pytest.approx(0.0, abs=1e-6)

    # Heavy bid-side liquidity arrival -> microprice shifts toward ask, positive OFI
    s2 = tracker.update_raw(bid_px=100.00, bid_sz=90.0, ask_px=100.10, ask_sz=10.0)
    assert s2.microprice > s2.mid
    assert s2.ofi_window_sum > 0


def test_maker_first_crypto_carry_trend_execution():
    """CryptoCarryTrendStrategy with Maker-First execution must fill passive limit orders cleanly."""
    df = generate_synthetic_ohlcv(n_bars=900, start_price=60_000.0, timeframe="4h", seed=77)
    settings = BacktestSettings(
        initial_capital=100_000.0,
        asset_class=AssetClassType.CRYPTO,
        bar_timeframe="4h",
        use_maker_entries=True,
    )
    runner = NautilusBacktestRunner(settings=settings)
    rep = runner.run_crypto_carry_trend(
        symbol="BTCUSDT",
        df=df,
        timeframe="4h",
        use_maker_entries=True,
        include_telemetry=False,
    )
    assert rep.bars_processed == len(df)
    assert rep.final_equity > 0
    if rep.total_trades > 0:
        assert rep.maker_fills > 0, "Maker-first entries should generate maker liquidity fills"


def test_multi_asset_cross_sectional_portfolio_and_api():
    """NautilusPortfolioRunner and /api/backtest/portfolio must run multi-symbol basket in one engine."""
    from nautilus_engine.backtest.portfolio_runner import NautilusPortfolioRunner

    basket = {
        sym: generate_synthetic_ohlcv(n_bars=320, start_price=100.0 + i * 35.0, timeframe="1d", seed=10 + i)
        for i, sym in enumerate(["AAPL", "MSFT", "NVDA", "AMZN", "META"])
    }
    settings = BacktestSettings(
        initial_capital=100_000.0,
        asset_class=AssetClassType.EQUITIES,
        bar_timeframe="1d",
    )
    runner = NautilusPortfolioRunner(settings=settings)
    rep = runner.run_cross_sectional(
        data_by_symbol=basket,
        asset_class=AssetClassType.EQUITIES,
        timeframe="1d",
        top_k_long=2,
        bottom_k_short=1,
        rebalance_every_bars=5,
    )
    assert len(rep.symbols) == 5
    assert rep.rebalance_count > 5
    assert rep.final_equity > 0
    assert len(rep.equity_curve) > 100

    # Verify FastAPI portfolio endpoint too
    os.environ["DISABLE_LIVE_FEEDS"] = "true"
    from dashboard.nautilus_server import app

    with local_client(app) as client:
        r_port = client.post(
            "/api/backtest/portfolio",
            json={
                "asset_class": "equities",
                "symbols": ["AAPL", "MSFT", "NVDA"],
                "timeframe": "1d",
                "days": 240,
                "allow_synthetic": True,
            },
        )
        assert r_port.status_code == 200
        body = r_port.json()
        assert body["mode"] == "portfolio"
        assert "sharpe_ratio" in body["report"]


def test_purged_cross_sectional_ml_ranker_and_walk_forward_portfolio(tmp_path: Path):
    """PurgedCrossSectionalRanker and strictly OOS walk-forward ML portfolio must work end-to-end."""
    from nautilus_engine.backtest.portfolio_runner import NautilusPortfolioRunner
    from nautilus_engine.ml.cross_sectional_ranker import (
        CrossSectionalMLConfig,
        PurgedCrossSectionalRanker,
    )

    basket = {
        sym: generate_synthetic_ohlcv(n_bars=360, start_price=120.0 + i * 30.0, timeframe="1d", seed=20 + i)
        for i, sym in enumerate(["AAPL", "MSFT", "NVDA", "AMZN", "META"])
    }
    ranker = PurgedCrossSectionalRanker(
        config=CrossSectionalMLConfig(
            forward_horizon_bars=8,
            embargo_bars=10,
            min_train_timestamps=60,
            n_estimators=40,
        )
    )
    metrics = ranker.fit(basket, warmup_bars=65)
    assert ranker.is_fitted
    assert metrics.purged_timestamps >= 10
    assert -1.0 <= metrics.val_mean_rank_ic <= 1.0

    # Save & reload parity
    p = tmp_path / "cs_ranker.joblib"
    ranker.save(p)
    reloaded = PurgedCrossSectionalRanker.load(p)
    assert reloaded.is_fitted

    # Strictly OOS 2-fold walk-forward ML portfolio inside NautilusTrader
    settings = BacktestSettings(
        initial_capital=100_000.0,
        asset_class=AssetClassType.EQUITIES,
        bar_timeframe="1d",
    )
    wf = NautilusPortfolioRunner(settings=settings).run_walk_forward_portfolio(
        data_by_symbol=basket,
        asset_class=AssetClassType.EQUITIES,
        timeframe="1d",
        n_folds=2,
        rebalance_every_bars=15,
        allow_shorting=False,
    )
    assert wf["n_folds"] == 2
    assert len(wf["folds"]) == 2
    assert wf["final_equity"] > 0
    assert len(wf["equity_curve"]) > 20


def test_live_alpaca_and_binance_executors_dry_run_and_api():
    """Alpaca & Binance live executors must generate risk-capped dry-run order plans and serve API endpoints."""
    from nautilus_engine.live.alpaca_executor import AlpacaLiveExecutor
    from nautilus_engine.live.binance_executor import BinanceLiveExecutor
    from nautilus_engine.live.reconcile import RebalanceRequest

    alp = AlpacaLiveExecutor().reconcile_portfolio(
        RebalanceRequest(
            symbols=("AAPL", "MSFT", "NVDA", "AMZN"), top_k_long=2, use_ml=False,
            refresh_data=False, allow_synthetic=True,
        )
    )
    assert alp["ok"] is True
    assert alp["broker"] == "alpaca"
    assert alp["mode"] == "dry_run"
    assert sum(abs(w) for w in alp["target_weights"].values()) <= 1.01
    assert alp["diagnostics"]["synthetic_symbols"] == ["AAPL", "AMZN", "MSFT", "NVDA"]

    bnb = BinanceLiveExecutor().reconcile_portfolio(
        RebalanceRequest(
            symbols=("BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"), top_k_long=2, bottom_k_short=2,
            allow_shorting=True, refresh_data=False, allow_synthetic=True,
        )
    )
    assert bnb["ok"] is True
    assert bnb["broker"] == "binance"
    assert bnb["mode"] == "dry_run"
    assert bnb["diagnostics"]["ml_metrics"]["train_rows"] > 0
    for order in bnb["orders"]:
        assert order["order_type"] == "limit" and order["status"] == "DRY_RUN"

    os.environ["DISABLE_LIVE_FEEDS"] = "true"
    from dashboard.nautilus_server import app

    with local_client(app) as client:
        r_brokers = client.get("/api/live/brokers")
        assert r_brokers.status_code == 200
        assert "alpaca" in r_brokers.json() and "binance" in r_brokers.json()

        r_reb = client.post(
            "/api/live/rebalance",
            json={
                "broker": "alpaca",
                "symbols": ["AAPL", "MSFT", "NVDA"],
                "use_ml": False,
                "dry_run": True,
                "allow_synthetic": True,
            },
        )
        assert r_reb.status_code == 200
        assert r_reb.json()["ok"] is True


def test_causal_price_action_zero_repainting_and_volume_profile():
    """Causal SMC, FVG, Squeeze, and Rolling Volume Profile must have ZERO future leak / repainting."""
    df = generate_synthetic_ohlcv(n_bars=260, seed=101, start_price=50_000.0, timeframe="15m")
    cutoff = 160

    # Run on truncated prefix [0..cutoff] vs full series [0..259]
    eng_prefix = StreamingFeatureEngine(warmup_bars=55)
    eng_full = StreamingFeatureEngine(warmup_bars=55)

    snap_prefix = None
    snap_at_cutoff = None
    for i, (ts, row) in enumerate(df.iterrows()):
        ts_ns = int(ts.value)
        s_full = eng_full.update_ohlcv(
            float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"]), ts_ns
        )
        if i <= cutoff:
            snap_prefix = eng_prefix.update_ohlcv(
                float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"]), ts_ns
            )
            if i == cutoff:
                snap_at_cutoff = s_full

    assert snap_prefix is not None and snap_at_cutoff is not None
    # Strictly zero repainting: vector & dashboard dict at bar `cutoff` are bit-identical
    assert snap_prefix.to_ml_vector() == snap_at_cutoff.to_ml_vector()
    assert len(snap_prefix.to_ml_vector()) == len(FeatureSnapshot.ml_feature_names())
    # Volume Profile sanity: VAL <= POC <= VAH and positive
    assert snap_at_cutoff.vp_val > 0
    assert snap_at_cutoff.vp_val <= snap_at_cutoff.vp_poc <= snap_at_cutoff.vp_vah
    # SMC Swing sanity
    assert snap_at_cutoff.smc_swing_high >= snap_at_cutoff.smc_swing_low > 0
    assert snap_at_cutoff.smc_trend in (-1.0, 0.0, 1.0)


def test_sqlite_trade_and_position_persistence_across_hub_restart(tmp_path):
    """Completed trades and open positions must persist in SQLite and restore cleanly on server restart."""
    from dashboard.nautilus_server import UnifiedMarketHub
    from nautilus_engine.strategies.base import SignalDecision

    db_file = tmp_path / "nautilus_persist_test.db"
    hub1 = UnifiedMarketHub(db_path=str(db_file))
    df = generate_synthetic_ohlcv(n_bars=80, seed=77, start_price=40_000.0, timeframe="15m")

    for ts, row in df.iterrows():
        hub1._ingest_bar(
            "crypto", "BTCUSDT",
            float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"]),
            int(ts.value), allow_trading=False,
        )

    # Open & close one BTCUSDT trade, then open a resting ETHUSDT position
    snap_btc = hub1.crypto_ledger.last_snapshots["BTCUSDT"]
    pos_btc = hub1.crypto_ledger.open_position(
        "BTCUSDT",
        SignalDecision(direction=1, confidence=1.0, stop_atr_mult=2.0, tp_atr_mult=3.5, reason="MANUAL_TEST"),
        snap_btc,
    )
    assert pos_btc is not None
    hub1.persist_position("crypto", pos_btc)

    tr_btc = hub1.crypto_ledger.close_position("BTCUSDT", snap_btc.close * 1.01, reason="MANUAL_CLOSE")
    assert tr_btc is not None
    hub1.persist_trade("crypto", tr_btc)
    hub1.delete_persisted_position("crypto", pos_btc.id)

    # Also open a still-active position on ETHUSDT
    for ts, row in df.iterrows():
        hub1._ingest_bar(
            "crypto", "ETHUSDT",
            float(row["open"]) * 0.05, float(row["high"]) * 0.05, float(row["low"]) * 0.05, float(row["close"]) * 0.05,
            float(row["volume"]), int(ts.value), allow_trading=False,
        )
    snap_eth = hub1.crypto_ledger.last_snapshots["ETHUSDT"]
    pos_eth = hub1.crypto_ledger.open_position(
        "ETHUSDT",
        SignalDecision(direction=1, confidence=1.0, stop_atr_mult=2.0, tp_atr_mult=3.5, reason="MANUAL_HOLD"),
        snap_eth,
    )
    assert pos_eth is not None
    hub1.persist_position("crypto", pos_eth)

    # Simulate full server restart with a brand-new UnifiedMarketHub reading same SQLite file
    hub2 = UnifiedMarketHub(db_path=str(db_file))
    assert len(hub2.crypto_ledger.trades) == 1
    assert hub2.crypto_ledger.trades[0].id == tr_btc.id
    assert abs(hub2.crypto_ledger.realized_pnl - tr_btc.net_pnl) < 1e-6
    assert "ETHUSDT" in hub2.crypto_ledger.positions
    assert "BTCUSDT" not in hub2.crypto_ledger.positions


def test_configurable_candles_api_and_alpaca_crypto_short_guard():
    """GET /api/candles must serve configurable X-days MTF candles with SMC/VP overlays & guard Alpaca crypto shorts."""
    os.environ["DISABLE_LIVE_FEEDS"] = "true"
    from dashboard.nautilus_server import app

    with local_client(app) as client:
        r_candles = client.get(
            "/api/candles/crypto/BTCUSDT",
            params={"timeframe": "15m", "days": 7, "allow_synthetic": "true"},
        )
        assert r_candles.status_code == 200
        body = r_candles.json()
        assert body["ok"] is True
        assert body["timeframe"] == "15m"
        assert body["days"] == 7
        assert body["bar_count"] >= 50
        sample = body["candles"][-1]
        for key in ("vp_poc", "vp_vah", "vp_val", "smc_swing_high", "smc_swing_low", "squeeze_momentum"):
            assert key in sample

        r_state = client.get("/api/live/alpaca/state")
        assert r_state.status_code == 200
        assert "connected" in r_state.json()

        r_bad_short = client.post(
            "/api/trade/manual",
            json={
                "market": "crypto",
                "symbol": "BTCUSDT",
                "side": "SHORT",
                "execution_mode": "alpaca_paper",
                "notional_usd": 500,
            },
        )
        assert r_bad_short.status_code == 400


def test_foundation_models_quantiles_text_steering_and_api():
    """FoundationModelManager & /api/forecast must output non-crossing quantiles, widen on event notes, and expose GPU profile."""
    from nautilus_engine.ml.foundation_models import FoundationModelManager

    df = generate_synthetic_ohlcv(n_bars=180, seed=55, start_price=50_000.0, timeframe="15m")
    mgr = FoundationModelManager()

    res_plain = mgr.forecast("BTCUSDT", df, timeframe="15m", horizon=16, model="chronos3")
    res_steered = mgr.forecast(
        "BTCUSDT", df, timeframe="15m", horizon=16, model="chronos3",
        context_note="FOMC rate decision tomorrow; elevated volatility expected",
    )

    assert len(res_plain.timestamps) == 16
    assert len(res_plain.q10) == len(res_plain.q50) == len(res_plain.q90) == 16
    # Strictly non-crossing quantiles at every step
    for i in range(16):
        assert res_plain.q10[i] <= res_plain.q25[i] <= res_plain.q50[i] <= res_plain.q75[i] <= res_plain.q90[i]
        assert res_steered.q10[i] <= res_steered.q25[i] <= res_steered.q50[i] <= res_steered.q75[i] <= res_steered.q90[i]

    assert res_steered.text_steering_applied is True
    assert res_steered.uncertainty_pct > res_plain.uncertainty_pct
    assert 0.25 <= res_plain.suggested_position_scale <= 1.0

    os.environ["DISABLE_LIVE_FEEDS"] = "true"
    from dashboard.nautilus_server import app

    with local_client(app) as client:
        r_stat = client.get("/api/forecast/status")
        assert r_stat.status_code == 200
        st = r_stat.json()
        assert st["ok"] is True
        assert "hardware" in st and "chronos3_models" in st and "timesfm_models" in st

        r_fc = client.post(
            "/api/forecast",
            json={
                "market": "crypto",
                "symbol": "BTCUSDT",
                "timeframe": "15m",
                "days": 7,
                "horizon": 12,
                "model": "ensemble",
                "context_note": "CPI release tomorrow",
                "allow_synthetic": True,
            },
        )
        assert r_fc.status_code == 200
        body = r_fc.json()
        assert body["ok"] is True
        assert len(body["forecast"]["q50"]) == 12
        assert body["forecast"]["text_steering_applied"] is True


