"""Exercise the compiled Rust client against the actual FastAPI routes offline.

Run from the repository root after cargo build. No external data, model
downloads, account credentials, or existing ledger files are used.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TARGET = Path(os.environ.get("CARGO_TARGET_DIR") or ROOT / "target")
TOKEN = "smoke-test-token"
sys.path.insert(0, str(ROOT))


def exercise(directory: Path, *, release: bool) -> None:
    import uvicorn

    os.environ.update(
        DISABLE_LIVE_FEEDS="true",
        DISABLE_GPU_PREWARM="true",
        DATABASE_PATH=str(directory / "ledger.db"),
        DATA_CATALOG_PATH=str(directory / "catalog"),
        MODEL_STORE_PATH=str(directory / "models"),
        LIVE_STATE_PATH=str(directory / "live_risk_state.json"),
        DASHBOARD_API_TOKEN=TOKEN,
        DASHBOARD_ALLOWED_ORIGINS="",
        TRADING_MODE="paper",
        ALPACA_PAPER="true",
        BINANCE_TESTNET="true",
        HF_HUB_OFFLINE="1",
    )
    for name in list(os.environ):
        if name.startswith(("ALPACA_", "BINANCE_", "FINNHUB_")) and name not in {
            "ALPACA_PAPER", "BINANCE_TESTNET",
        }:
            os.environ[name] = ""

    from dashboard import broker_api, research
    from dashboard.nautilus_server import app, hub
    from nautilus_engine.data.catalog import generate_synthetic_ohlcv
    from nautilus_engine.live.paper import PaperTrade

    def bars(*, asset_class, symbol, timeframe, allow_synthetic_fallback, **_):
        assert not allow_synthetic_fallback, "The client enabled synthetic fallback"
        if symbol == "BADUSDT":
            raise ValueError("Fixture has no bars for BADUSDT")
        price = 50_000 if asset_class.value == "crypto" else 200
        return generate_synthetic_ohlcv(1200 if symbol == "ETHUSDT" else 500, price, timeframe)

    # The carry strategy also loads funding rates independently of the catalog.
    def funding(symbol: str, *, days: int):
        assert symbol == "BTCUSDT" and days >= 90
        frame = generate_synthetic_ohlcv(500, 50_000, "15m").iloc[::32]
        return frame.assign(funding_ann_pct=7.5, perp_premium_bps=1.0)

    hub.catalog.load_ohlcv = bars
    research.fetch_funding_history = funding
    for market, symbol, interval in [("crypto", "BTCUSDT", "1m"), ("stocks", "AAPL", "5m")]:
        frame = generate_synthetic_ohlcv(100, 120, interval)
        for ts, bar in frame.iterrows():
            hub._ingest_bar(market, symbol, *bar, int(ts.value), allow_trading=False)
    hub.crypto_ledger.trades.append(
        PaperTrade("example", "BTCUSDT", "SHORT", 121, 120, 1, 1, 0.01, 0.99, "test", "15:34:12")
    )
    assert not hub.settings.alpaca_api_key
    profile = "release" if release else "debug"
    binary = TARGET / profile / ("quantivision.exe" if os.name == "nt" else "quantivision")
    if not binary.exists():
        raise RuntimeError(f"Build the {profile} terminal first")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="off")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Local fixture server did not start")
                time.sleep(0.02)

            def terminal(args: list[str], token: str = TOKEN) -> subprocess.CompletedProcess:
                return subprocess.run(
                    [str(binary), "--server", f"http://127.0.0.1:{port}", "--snapshot", *args],
                    capture_output=True, encoding="utf-8", timeout=60,
                    env={**os.environ, "QV_API_TOKEN": token},
                )

            def check(label: str, args: list[str], *expected: str) -> None:
                result = terminal(args)
                assert result.returncode == 0, result.stderr
                for token in expected:
                    assert token in result.stdout, f"{label}: missing {token!r}\n{result.stdout}"
                print(f"Passed {label}")

            refused = terminal([], token="wrong")
            assert refused.returncode != 0 and "Dashboard unavailable" in refused.stderr, refused
            print("Passed wrong token refused")
            check("crypto desk", [], "BTCUSDT · 15m", "15:34", "SHORT", "LOCAL SIM", "Old bar", "OLD · 1m feed")
            check("paper automation", ["--view", "automation"], "LOCAL SIM", "PAUSED", "ADAPTIVE",
                  "1m", "LAST CHECK", "DECISION HISTORY", "100 bars")
            check("stock automation", ["--market", "stocks", "--command", "auto", "--width", "80", "--height", "24"],
                  "STOCKS", "5m", "AAPL", "PAUSED", "NEXT CHECK")
            check("paper control confirmation", ["--trade", "--view", "automation", "--command", "auto on"],
                  "ENABLE AUTOMATIC ENTRIES", "LOCAL SIM", "no broker orders")
            assert not hub.crypto_ledger.auto_trade_enabled and not hub.stocks_ledger.auto_trade_enabled
            closes = generate_synthetic_ohlcv(500, 50_000, "15m").close.round(6)
            expected_emas = []
            for period in (9, 21):
                seeded = closes.iloc[period - 1:].copy()
                seeded.iloc[0] = closes.iloc[:period].mean()
                value = seeded.ewm(span=period, adjust=False).mean().iloc[-1]
                expected_emas.append(f"EMA {period} {value:,.2f}")
            check("EMA overlay", ["--command", "ema on"], *expected_emas)
            check("ledger", ["--command", "ledger"], "15:34", "BTCUSDT", "SHORT", "121.00", "+0.99")
            check("stocks", ["--market", "stocks", "--view", "markets"], "AAPL", "5m FEED", "OLD")
            check("stock history", ["--market", "stocks", "--timeframe", "1h"], "AAPL · 1h", "Close")
            check("quantiles", ["--command", "fc ensemble"], "EWMA fallback", "+6h", "q90", "q50", "q10")
            check("backtest setup", ["--view", "backtest", "--timeframe", "1d", "--days", "730"],
                  "BTCUSDT · 1d · 730d requested", "730 bar limit", "Press Enter to run")
            check("backtest", ["--view", "backtest", "--command", "backtest btc 30d"],
                  "Final equity", "Sharpe", "Bars processed", "500")
            check("carry backtest", ["--view", "backtest", "--command", "backtest btc 90d carry"],
                  "carry_trend", "Final equity", "Bars processed", "500")
            check("walk-forward backtest", ["--view", "backtest", "--command", "backtest eth 90d ml"],
                  "ETHUSDT", "Mean AUC", "OUT-OF-SAMPLE", "Fold 3")
            check("Alpaca disabled", ["--view", "alpaca"], "Broker disconnected", "credentials are not configured")
            with patch.object(broker_api, "AlpacaBrokerClient") as broker:
                account = broker.return_value
                account.is_configured = True
                account.get_account.return_value = dict(
                    mode="paper", equity=22_000, cash=15_000, buying_power=30_000,
                    day_pnl=-13.5, trading_blocked=False,
                )
                account.list_positions.return_value = {
                    "NVDA": dict(symbol="NVDA", side="LONG", qty=5, avg_entry_price=121,
                                 current_price=123, unrealized_pl=10)
                }
                account.list_orders.return_value = [
                    dict(symbol="AAPL", side="buy", qty="3", type="limit", limit_price="120",
                         status="accepted")
                ]
                check("Alpaca paper fixture", ["--view", "alpaca", "--width", "64", "--height", "18"],
                      "PAPER", "22,000.00", "NVDA", "+10.00", "AAPL", "accepted")
                account.list_orders.assert_called_once_with(status="open")
            check("history failure", ["--symbol", "BAD"], "Fixture has no bars")
            assert hub.active_crypto_symbol == "BTCUSDT" and not hub.crypto_ledger.positions
        finally:
            server.should_exit = True
            thread.join(timeout=8)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", action="store_true", help="Test the optimized executable")
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory(prefix="qv-smoke-", ignore_cleanup_errors=True) as temp,
        patch("dotenv.load_dotenv", return_value=False),
        patch("requests.sessions.Session.request", side_effect=AssertionError("External request")),
    ):
        sys.modules.update(yfinance=None)
        from nautilus_engine.ml import foundation_models

        # Hide the GPU models from our own detection only. Blanking torch in
        # sys.modules breaks scipy, which looks it up there.
        foundation_models._has_module = lambda name: False
        exercise(Path(temp), release=args.release)
