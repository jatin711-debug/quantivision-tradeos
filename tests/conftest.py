"""Keep engine tests independent of local accounts, ledgers and data providers."""
import sys

import pytest


@pytest.fixture(scope="session", autouse=True)
def offline_engine(tmp_path_factory):
    from nautilus_engine import config

    root = tmp_path_factory.mktemp("engine")
    with pytest.MonkeyPatch.context() as patch:
        for key, value in {
            "DATABASE_PATH": root / "test.db",
            "DATA_CATALOG_PATH": root / "catalog",
            "MODEL_STORE_PATH": root / "models",
            "DISABLE_LIVE_FEEDS": "true",
            "DISABLE_GPU_PREWARM": "true",
            "TRADING_MODE": "paper",
            "HF_HUB_OFFLINE": "1",
            "ALPACA_PAPER": "true",
            "BINANCE_TESTNET": "true",
        }.items():
            patch.setenv(key, str(value))
        for key in ("ALPACA_RAW_KEY", "ALPACA_RAW_SECRET", "ALPACA_PAPER_KEY_ID",
                    "ALPACA_PAPER_SECRET_KEY", "ALPACA_API_KEY", "ALPACA_API_SECRET",
                    "BINANCE_API_KEY", "BINANCE_API_SECRET", "FINNHUB_API_KEY"):
            patch.setenv(key, "")
        patch.setattr(config, "_SETTINGS_SINGLETON", None)
        for name in ("yfinance", "chronos", "timesfm", "timesfm3", "torch"):
            patch.setitem(sys.modules, name, None)

        def offline(*args, **kwargs):
            raise AssertionError("External provider disabled during tests")

        patch.setattr("requests.sessions.Session.request", offline)
        yield
