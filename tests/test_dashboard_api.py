"""Broker endpoints, data labelling and paper-trading limits of the real app."""
from __future__ import annotations

from unittest.mock import Mock

import pytest
from helpers import local_client

from dashboard import broker_api
from nautilus_engine.data.catalog import generate_synthetic_ohlcv
from nautilus_engine.live.broker import BrokerError
from nautilus_engine.live.planning import RebalanceAborted


@pytest.fixture
def client():
    from dashboard.nautilus_server import app

    return local_client(app)


@pytest.fixture
def catalog(monkeypatch):
    """Candle source whose frames a test can label as real or synthetic."""
    from dashboard.nautilus_server import hub

    source = Mock()
    monkeypatch.setattr(hub.catalog, "load_ohlcv", source)
    return source


# ----------------------------------------------------------------------
# Brokers
# ----------------------------------------------------------------------

def test_flatten_isolates_brokers_and_reports_failure(client, monkeypatch):
    alpaca, binance = Mock(), Mock()
    alpaca.return_value.emergency_flatten_all.side_effect = RuntimeError("alpaca is down")
    binance.return_value.emergency_flatten_all.return_value = {"ok": True, "configured": True, "flat": True}
    monkeypatch.setattr(broker_api, "AlpacaBrokerClient", alpaca)
    monkeypatch.setattr(broker_api, "BinanceTestnetClient", binance)
    body = client.post("/api/live/emergency-flatten").json()
    assert body["ok"] is False
    assert body["alpaca"]["reason"] == "alpaca is down" and body["binance"]["flat"] is True

    # An unconfigured broker has nothing to flatten and does not count as a failure
    alpaca.return_value.emergency_flatten_all.side_effect = None
    alpaca.return_value.emergency_flatten_all.return_value = {"ok": False, "configured": False}
    assert client.post("/api/live/emergency-flatten").json()["ok"] is True


def test_flatten_without_any_broker_is_not_reported_as_success(client):
    assert client.post("/api/live/emergency-flatten").json()["ok"] is False


@pytest.mark.parametrize(
    "error, status",
    [(RebalanceAborted("stale"), 409), (PermissionError("mode"), 403), (BrokerError("refused"), 502)],
)
def test_rebalance_errors_keep_their_meaning(client, monkeypatch, error, status):
    executor = Mock()
    executor.return_value.reconcile_portfolio.side_effect = error
    monkeypatch.setitem(broker_api.EXECUTORS, "alpaca", executor)
    response = client.post("/api/live/rebalance", json={"dry_run": False})
    assert (response.status_code, response.json()["detail"]) == (status, str(error))


def test_rebalance_is_a_dry_run_on_real_data_by_default(client, monkeypatch):
    executor = Mock()
    executor.return_value.reconcile_portfolio.return_value = {"ok": True}
    monkeypatch.setitem(broker_api.EXECUTORS, "binance", executor)
    client.post("/api/live/rebalance", json={"broker": "binance"})
    request = executor.return_value.reconcile_portfolio.call_args.args[0]
    assert request.dry_run and not request.allow_synthetic and not request.liquidate_unlisted
    assert request.symbols == ("BTCUSDT", "ETHUSDT", "SOLUSDT")


def test_real_rebalance_without_credentials_is_refused(client):
    response = client.post("/api/live/rebalance", json={"dry_run": False})
    assert response.status_code == 409 and "credentials" in response.json()["detail"]


def test_alpaca_orders_need_an_explicit_amount_that_buys_something(client, monkeypatch):
    broker = Mock()
    broker.return_value.is_configured = True
    broker.return_value.get_latest_quotes.return_value = {"AAPL": {"mid": 200.0}}
    broker.return_value.submit_order.return_value = {"id": "1"}
    monkeypatch.setattr(broker_api, "AlpacaBrokerClient", broker)
    order = {"market": "stocks", "symbol": "AAPL", "side": "LONG", "execution_mode": "alpaca_paper"}

    assert client.post("/api/trade/manual", json=order).status_code == 422
    small = client.post("/api/trade/manual", json={**order, "notional_usd": 150})
    assert small.status_code == 400 and "less than one tradable unit" in small.json()["detail"]
    short_crypto = {**order, "market": "crypto", "symbol": "BTCUSDT", "side": "SHORT", "notional_usd": 150}
    assert "spot-only" in client.post("/api/trade/manual", json=short_crypto).json()["detail"]
    broker.return_value.submit_order.assert_not_called()

    assert client.post("/api/trade/manual", json={**order, "notional_usd": 1000}).status_code == 200
    assert broker.return_value.submit_order.call_args.kwargs["qty"] == 5
    broker.assert_called_with(paper=True)


def test_unknown_market_is_rejected(client):
    assert client.post("/api/positions/forex/EURUSD/close").status_code == 422


@pytest.mark.parametrize(
    "market, symbol, expected",
    [("crypto", "btcusdt", "BTC/USD"), ("crypto", "ETHUSD", "ETH/USD"), ("crypto", "SOL", "SOL/USD"),
     ("crypto", "BTC/USD", "BTC/USD"), ("stocks", "aapl", "AAPL")],
)
def test_alpaca_symbols(market, symbol, expected):
    assert broker_api.to_alpaca_symbol(market, symbol) == expected


# ----------------------------------------------------------------------
# Data labelling
# ----------------------------------------------------------------------

@pytest.mark.parametrize(
    "method, path, body",
    [
        ("GET", "/api/candles/crypto/BTC?timeframe=1h&days=5", None),
        ("POST", "/api/forecast", {"symbol": "BTC"}),
        ("POST", "/api/backtest", {"symbol": "BTCUSDT"}),
        ("POST", "/api/backtest/portfolio", {"symbols": ["AAPL", "MSFT", "NVDA"]}),
    ],
)
def test_simulated_data_is_opt_in_and_labelled(client, catalog, method, path, body):
    catalog.side_effect = lambda **kw: generate_synthetic_ohlcv(300, 100, kw["timeframe"], seed=len(kw["symbol"]))
    response = client.request(method, path, json=body)
    assert response.status_code == 200, response.text
    assert all(call.kwargs["allow_synthetic_fallback"] is False for call in catalog.call_args_list)
    result = response.json()
    assert result["synthetic"] is True and result["data_source"] == "synthetic"


def test_portfolio_backtest_names_the_symbols_it_skipped(client, catalog):
    def load(**kw):
        if kw["symbol"] == "GONE":
            raise ConnectionError("delisted")
        frame = generate_synthetic_ohlcv(300, 100, "1d", seed=len(kw["symbol"]))
        frame.attrs = {"data_source": "alpaca"}
        return frame

    catalog.side_effect = load
    result = client.post("/api/backtest/portfolio", json={"symbols": ["AAPL", "TSM", "GONE"]}).json()
    assert result["skipped_symbols"] == {"GONE": "no data: delisted"}
    assert (result["synthetic"], result["data_source"]) == (False, "alpaca")


def test_backtests_use_closed_candles_and_charts_keep_the_forming_one(client, catalog):
    catalog.side_effect = lambda **kw: generate_synthetic_ohlcv(300, 100, "15m")
    client.post("/api/backtest", json={})
    assert catalog.call_args.kwargs["closed_only"] is True
    client.get("/api/candles/crypto/BTC")
    assert "closed_only" not in catalog.call_args.kwargs
