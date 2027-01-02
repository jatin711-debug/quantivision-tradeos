"""REST behaviour of the Alpaca and Binance clients, against a scripted HTTP layer."""
from __future__ import annotations

import json
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from nautilus_engine.live import broker as broker_module
from nautilus_engine.live.alpaca_executor import AlpacaBrokerClient, AlpacaMultiAssetClient
from nautilus_engine.live.binance_executor import BinanceTestnetClient
from nautilus_engine.live.broker import BrokerError, BrokerUnreachable, OrderIntent


class Exchange:
    """Answers requests from a {(method, path): reply} table and logs them."""

    def __init__(self, monkeypatch):
        self.routes, self.log = {}, []
        monkeypatch.setattr(requests, "request", self.request)
        monkeypatch.setattr(broker_module.time, "sleep", lambda seconds: None)

    def on(self, method, path, reply, status=200):
        self.routes[(method, path)] = (reply, status)

    def request(self, method, url, params=None, json=None, **kwargs):
        parts = urlsplit(url)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()} | dict(params or {}) | dict(json or {})
        self.log.append((method, parts.path, query))
        reply, status = self.routes[(method, parts.path)]
        reply = reply(query) if callable(reply) else reply
        if isinstance(reply, Exception):
            raise reply
        return response(reply, status)

    def sent(self, method, path):
        return [query for m, p, query in self.log if (m, p) == (method, path)]


def response(body, status):
    resp = requests.Response()
    resp.status_code = status
    resp.reason = "scripted"
    resp._content = b"" if body is None else json.dumps(body).encode()
    return resp


@pytest.fixture
def exchange(monkeypatch):
    return Exchange(monkeypatch)


@pytest.fixture
def futures():
    return BinanceTestnetClient(api_key="key", api_secret="secret", testnet=True)


@pytest.fixture
def spot():
    return BinanceTestnetClient(api_key="key", api_secret="secret", testnet=True, futures=False)


@pytest.fixture
def alpaca():
    return AlpacaBrokerClient(api_key="key", api_secret="secret", paper=True)


def position(symbol, qty, side="BOTH"):
    return {"symbol": symbol, "positionAmt": str(qty), "markPrice": "100", "positionSide": side}


FUTURES_RULES = {"symbols": [{
    "symbol": "WIFUSDT", "status": "TRADING", "filters": [
        {"filterType": "PRICE_FILTER", "tickSize": "0.0001000"},
        {"filterType": "LOT_SIZE", "stepSize": "0.1", "minQty": "0.1"},
        {"filterType": "MIN_NOTIONAL", "notional": "5"},
    ]}]}
SPOT_RULES = {"symbols": [{
    "symbol": "BTCUSDT", "status": "TRADING", "filters": [
        {"filterType": "PRICE_FILTER", "tickSize": "0.01000000"},
        {"filterType": "LOT_SIZE", "stepSize": "0.00001000", "minQty": "0.00001000"},
        {"filterType": "NOTIONAL", "minNotional": "5.00000000"},
    ]}]}


# ----------------------------------------------------------------------
# Binance
# ----------------------------------------------------------------------

def test_binance_rules_come_from_the_exchange(exchange, futures):
    exchange.on("GET", "/fapi/v1/exchangeInfo", FUTURES_RULES)
    rules = futures.symbol_rules(["WIFUSDT"])["WIFUSDT"]
    assert rules.floor_qty(12.3456) == Decimal("12.3")
    assert rules.passive_price(2.34567, "buy") == Decimal("2.3456")
    assert rules.min_notional == 5.0 and rules.reductions_exempt_from_min_notional
    with pytest.raises(BrokerError, match="NOPEUSDT"):
        futures.symbol_rules(["WIFUSDT", "NOPEUSDT"])


@pytest.mark.parametrize("reduce_only", [True, False])
def test_binance_futures_orders_are_post_only_and_flag_reductions(exchange, futures, reduce_only):
    exchange.on("POST", "/fapi/v1/order", {"orderId": 7})
    order = OrderIntent("WIFUSDT", "sell", Decimal("100"), "limit", Decimal("2.3400"), 234.0, reduce_only)
    assert futures.place(order) == "7"
    sent, = exchange.sent("POST", "/fapi/v1/order")
    assert (sent["quantity"], sent["price"], sent["timeInForce"]) == ("100", "2.34", "GTX")
    assert sent.get("reduceOnly") == ("true" if reduce_only else None)


def test_binance_spot_holdings_count_as_positions_and_equity(exchange, spot):
    exchange.on("GET", "/api/v3/account", {"balances": [
        {"asset": "USDT", "free": "500", "locked": "100"},
        {"asset": "USDC", "free": "50", "locked": "0"},
        {"asset": "BTC", "free": "0.01", "locked": "0.01"},
        {"asset": "ETH", "free": "0", "locked": "0"},
    ]})
    exchange.on("GET", "/api/v3/ticker/price", [
        {"symbol": "BTCUSDT", "price": "50000"}, {"symbol": "USDCUSDT", "price": "1.0"},
        {"symbol": "ETHUSDT", "price": "3000"},
    ])
    assert spot.get_account()["equity"] == 1650.0
    holdings = spot.holdings()
    assert list(holdings) == ["BTCUSDT"] and holdings["BTCUSDT"].notional == 1000.0


def test_binance_hedge_mode_is_refused(exchange, futures):
    exchange.on("GET", "/fapi/v2/positionRisk", [position("BTCUSDT", 1, "LONG")])
    with pytest.raises(BrokerError, match="Hedge mode"):
        futures.holdings()


def test_binance_cancel_touches_only_the_given_symbols_and_confirms(exchange, futures):
    open_orders = {"BTCUSDT", "ETHUSDT"}
    exchange.on("GET", "/fapi/v1/openOrders", lambda q: [{"symbol": s} for s in sorted(open_orders)])
    exchange.on("DELETE", "/fapi/v1/allOpenOrders", lambda q: open_orders.discard(q["symbol"]) or {"code": 200})
    futures.cancel_open_orders({"BTCUSDT", "SOLUSDT"})
    assert open_orders == {"ETHUSDT"}

    exchange.on("DELETE", "/fapi/v1/allOpenOrders", {"code": 200})
    with pytest.raises(BrokerError, match="still open.*ETHUSDT"):
        futures.cancel_open_orders({"ETHUSDT"})


def test_binance_flatten_reports_what_is_left(exchange, futures):
    positions = {"BTCUSDT": 1.5, "ETHUSDT": -2}
    exchange.on("GET", "/fapi/v1/openOrders", [])
    exchange.on("GET", "/fapi/v2/positionRisk", lambda q: [position(s, n) for s, n in positions.items()])

    def fill(query):
        if query["symbol"] == "ETHUSDT":
            return requests.Timeout()
        assert (query["side"], query["quantity"], query["reduceOnly"]) == ("SELL", "1.5", "true")
        del positions["BTCUSDT"]
        return {"orderId": 1}

    exchange.on("POST", "/fapi/v1/order", fill)
    result = futures.emergency_flatten_all()
    assert (result["ok"], result["flat"]) == (False, False)
    assert result["flattened"] == ["BTCUSDT"] and result["remaining"] == ["ETHUSDT"]
    assert list(result["failed"]) == ["ETHUSDT"]


def test_binance_flatten_still_closes_positions_when_cancelling_fails(exchange, futures):
    positions = {"BTCUSDT": 1}
    exchange.on("GET", "/fapi/v1/openOrders", {"msg": "busy", "code": -1}, status=429)
    exchange.on("GET", "/fapi/v2/positionRisk", lambda q: [position(s, n) for s, n in positions.items()])
    exchange.on("POST", "/fapi/v1/order", lambda q: positions.clear() or {"orderId": 1})
    result = futures.emergency_flatten_all()
    assert result["flat"] and not result["ok"] and "busy" in result["failed"]["orders"]


def test_binance_spot_flatten_sells_only_named_coins(exchange, spot):
    balances = {"BTC": 0.123456789, "ADA": 1000.0}
    assert spot.emergency_flatten_all()["ok"] is False and not exchange.log
    exchange.on("GET", "/api/v3/openOrders", [])
    exchange.on("GET", "/api/v3/exchangeInfo", SPOT_RULES)
    exchange.on("GET", "/api/v3/ticker/price", [
        {"symbol": "BTCUSDT", "price": "50000"}, {"symbol": "ADAUSDT", "price": "1"}])
    exchange.on("GET", "/api/v3/account", lambda q: {"balances": [
        {"asset": a, "free": f"{n:.9f}", "locked": "0"} for a, n in balances.items()]})
    exchange.on("POST", "/api/v3/order", lambda q: balances.update(BTC=0.000006789) or {"orderId": 1})
    result = spot.emergency_flatten_all(["BTCUSDT"])
    assert result["ok"] and result["flat"]      # The unsellable dust does not count as a position
    order, = exchange.sent("POST", "/api/v3/order")
    assert (order["symbol"], order["side"], order["quantity"]) == ("BTCUSDT", "SELL", "0.12345")


def test_binance_errors_hide_the_signed_query(exchange, futures):
    exchange.on("GET", "/fapi/v2/account", {"code": -2015, "msg": "Invalid API-key"}, status=401)
    with pytest.raises(BrokerError, match="Invalid API-key") as refused:
        futures.get_account()
    exchange.on("GET", "/fapi/v2/account", requests.ConnectionError("https://host/x?signature=abc"))
    with pytest.raises(BrokerUnreachable) as lost:
        futures.get_account()
    assert "signature" not in str(refused.value) + str(lost.value)
    exchange.on("GET", "/fapi/v2/account", {}, status=503)
    with pytest.raises(BrokerUnreachable):
        futures.get_account()


# ----------------------------------------------------------------------
# Alpaca
# ----------------------------------------------------------------------

def alpaca_position(symbol, qty, asset_class="us_equity"):
    return {"symbol": symbol, "qty": str(qty), "side": "long", "avg_entry_price": "1",
            "current_price": "10", "market_value": "10", "unrealized_pl": "0", "asset_class": asset_class}


def test_alpaca_account_carries_the_prior_close(exchange, alpaca):
    exchange.on("GET", "/v2/account", {"equity": "97000", "last_equity": "100000"})
    account = alpaca.get_account()
    assert account["day_start_equity"] == 100000.0 and account["day_pnl_pct"] == -3.0


def test_alpaca_crypto_is_not_tradable_by_the_equity_reconciler(exchange, alpaca):
    exchange.on("GET", "/v2/positions", [alpaca_position("AAPL", -5), alpaca_position("BTCUSD", 1, "crypto")])
    holdings = alpaca.holdings()
    assert holdings["AAPL"].qty == -5 and holdings["AAPL"].tradable and not holdings["BTCUSD"].tradable


def test_alpaca_cancels_only_managed_symbols(exchange, alpaca):
    orders = [{"id": "1", "symbol": "AAPL"}, {"id": "2", "symbol": "TSLA"}]
    exchange.on("GET", "/v2/orders", lambda q: list(orders))
    exchange.on("DELETE", "/v2/orders/1", lambda q: orders.pop(0) and None, status=204)
    alpaca.cancel_open_orders({"AAPL", "MSFT"})
    assert [o["id"] for o in orders] == ["2"]


def test_alpaca_flatten_reads_the_status_of_every_position(exchange, alpaca):
    exchange.on("DELETE", "/v2/orders", [], status=207)
    exchange.on("DELETE", "/v2/positions", [
        {"symbol": "AAPL", "status": 200, "body": {}},
        {"symbol": "TSLA", "status": 403, "body": {"message": "insufficient qty"}},
    ], status=207)
    exchange.on("GET", "/v2/positions", [alpaca_position("TSLA", 5)])
    result = alpaca.emergency_flatten_all()
    assert (result["ok"], result["flat"], result["remaining"]) == (False, False, ["TSLA"])
    assert result["failed"] == {"TSLA": "403 insufficient qty"}


def test_alpaca_quantities_are_plain_decimals(exchange, alpaca):
    exchange.on("POST", "/v2/orders", {"id": "x"})
    for qty in (1000, 20.5, Decimal("100"), 0.00001):
        alpaca.submit_order("AAPL", "buy", qty, order_type="market")
    assert [o["qty"] for o in exchange.sent("POST", "/v2/orders")] == ["1000", "20.5", "100", "0.00001"]


def test_unconfigured_clients_make_no_requests(exchange):
    for client in (AlpacaBrokerClient(api_key="", api_secret=""), BinanceTestnetClient(api_key="", api_secret="")):
        assert client.get_account()["connected"] is False
        assert client.emergency_flatten_all()["configured"] is False
    assert not exchange.log


# ----------------------------------------------------------------------
# Alpaca: coins next to ETFs
# ----------------------------------------------------------------------

COIN_ASSET = {"symbol": "BTC/USD", "tradable": True, "min_order_size": "0.0001",
              "min_trade_increment": "0.00001", "price_increment": "1"}


@pytest.mark.parametrize("reported", ["BTCUSD", "BTC/USD"])
def test_coins_are_traded_by_the_multi_asset_client_only(exchange, alpaca, reported):
    exchange.on("GET", "/v2/positions", [
        alpaca_position("SPY", 2), alpaca_position(reported, 1, "crypto"),
    ])
    multi = AlpacaMultiAssetClient(api_key="key", api_secret="secret", paper=True)
    assert alpaca.holdings()[reported].tradable is False
    assert multi.holdings()["BTC/USD"].tradable and multi.holdings()["SPY"].tradable


def test_coin_orders_use_coin_rules(exchange, alpaca):
    exchange.on("GET", "/v2/assets/BTC%2FUSD", COIN_ASSET)
    exchange.on("POST", "/v2/orders", {"id": "1"})
    found = alpaca.symbol_rules(["BTC/USD", "SPY"])
    assert found["BTC/USD"].qty_step == Decimal("0.00001") and found["SPY"].qty_step == 1

    for symbol in ("BTC/USD", "SPY"):
        alpaca.place(OrderIntent(symbol, "buy", Decimal("1"), "market", None, 100.0))
    assert [order["time_in_force"] for order in exchange.sent("POST", "/v2/orders")] == ["gtc", "day"]

    exchange.on("GET", "/v2/assets/BTC%2FUSD", {**COIN_ASSET, "tradable": False})
    with pytest.raises(BrokerError, match="cannot be traded"):
        alpaca.symbol_rules(["BTC/USD"])


def test_quotes_come_from_the_right_market(exchange, alpaca):
    both = {"bp": 99.0, "ap": 101.0}
    exchange.on("GET", "/v2/stocks/quotes/latest", {"quotes": {"SPY": both}})
    exchange.on("GET", "/v1beta3/crypto/us/latest/quotes", {"quotes": {"BTC/USD": both}})
    assert set(alpaca.quotes(["BTC/USD", "SPY"])) == {"BTC/USD", "SPY"}
    assert exchange.sent("GET", "/v2/stocks/quotes/latest")[0]["symbols"] == "SPY"


@pytest.mark.parametrize("reported", ["BTCUSD", "BTC/USD"])
def test_open_coin_orders_are_cancelled(exchange, alpaca, reported):
    open_orders = [{"id": "7", "symbol": reported, "asset_class": "crypto"}]
    exchange.on("GET", "/v2/orders", lambda query: list(open_orders))
    exchange.on("DELETE", "/v2/orders/7", lambda query: open_orders.clear())
    alpaca.cancel_open_orders({"BTC/USD"})
    assert exchange.sent("DELETE", "/v2/orders/7")
