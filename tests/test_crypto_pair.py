"""The crypto pair: rules without hindsight, complete data, and a paper account that adds up."""
from __future__ import annotations

import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

import nautilus_cli
from nautilus_engine.config import RiskGuardrailConfig, get_settings
from nautilus_engine.crypto_pair import PairMarket, load_pair_market, pair_weights, rules
from nautilus_engine.data import binance_futures
from nautilus_engine.data.binance_futures import BinanceDataError, BinanceFuturesData, Perpetual
from nautilus_engine.live.broker import BrokerError, OrderIntent, Quote, SymbolRules
from nautilus_engine.live.pair_executor import PairExecutor
from nautilus_engine.live.paper_perps import PaperPerpsAccount, public_binance_futures
from nautilus_engine.live.planning import RebalanceAborted
from nautilus_engine.live.reconcile import RebalanceGate
from nautilus_engine.live.risk_state import LiveRiskState

DAY = pd.Timedelta(days=1)
START = pd.Timestamp("2026-06-10 00:05", tz="UTC")
COINS = [f"C{i:02d}USDT" for i in range(60)]
HALF_SPREAD = 0.0002


class FakeExchange:
    """A small futures market with a clock. Stands in for both the data source and the venue."""

    def __init__(self, coins=COINS, days=420):
        self.now = START
        self.coins = list(coins)
        self.index = pd.date_range(end=START.floor("D") + 30 * DAY, periods=days, freq="D")
        rng = np.random.default_rng(7)
        shape = (days, len(self.coins))
        self.closes = pd.DataFrame(100.0 * np.exp(rng.normal(0, 0.03, shape).cumsum(axis=0)), self.index, self.coins)
        size = np.linspace(9e7, 1e6, len(self.coins))       # C00 trades most
        self.volume = pd.DataFrame(size * rng.uniform(0.8, 1.2, shape), self.index, self.coins)
        self.taker_buy = self.volume * rng.uniform(0.4, 0.6, shape)
        self.rates = pd.DataFrame(rng.normal(1e-4, 2e-4, shape), self.index, self.coins)
        self.listed = dict.fromkeys(self.coins, self.index[0])
        self.status = dict.fromkeys(self.coins, "TRADING")
        self.broken = set()                                 # Requests that fail

    def _check(self, request):
        if request in self.broken:
            raise BinanceDataError(f"{request} failed")

    def perpetuals(self):
        self._check("perpetuals")
        return {s: Perpetual(s, self.status[s], self.listed[s]) for s in self.coins}

    def daily_candles(self, symbol, days):
        self._check(f"candles {symbol}")
        frame = pd.DataFrame({
            "close": self.closes[symbol], "volume": self.volume[symbol], "taker_buy": self.taker_buy[symbol],
        })
        return frame[(frame.index <= self.now) & (frame.index >= self.listed[symbol].floor("D"))].tail(days)

    def funding(self, symbol, after):
        """One payment a day, at 08:00."""
        self._check(f"funding {symbol}")
        rates = self.rates[symbol].set_axis(self.index + pd.Timedelta(hours=8))
        rates = rates[(rates.index > after) & (rates.index <= self.now)]
        marks = self.closes[symbol].reindex(rates.index.floor("D")).to_numpy()
        return pd.DataFrame({"rate": rates.to_numpy(), "mark_price": marks}, index=rates.index)

    def price(self, symbol):
        return float(self.closes.loc[self.now.floor("D") - DAY, symbol])

    def quotes(self, symbols):
        closed = [s for s in symbols if self.status[s] != "TRADING"]
        if closed:
            raise BrokerError(f"No two-sided market for {closed[0]}")
        return {s: Quote(self.price(s) * (1 - HALF_SPREAD), self.price(s) * (1 + HALF_SPREAD)) for s in symbols}

    def symbol_rules(self, symbols):
        return {s: SymbolRules(Decimal("0.01"), Decimal("0.001"), Decimal("0.001"), 5.0) for s in symbols}


@pytest.fixture
def exchange():
    return FakeExchange()


@pytest.fixture
def account(exchange, tmp_path):
    """Opens the same paper account again on every call, like separate daily runs do."""
    return lambda: PaperPerpsAccount(
        tmp_path / "pair.json", data=exchange, venue=exchange, clock=lambda: exchange.now,
    )


@pytest.fixture
def run(account, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "live_state_path", tmp_path / "risk.json")
    return lambda risk=RiskGuardrailConfig(): PairExecutor(account(), risk, gate=RebalanceGate()).rebalance()


def market_of(exchange) -> PairMarket:
    return PairMarket(exchange.closes, exchange.volume, exchange.taker_buy, exchange.rates)


def order(symbol, side, qty, **options):
    return OrderIntent(symbol, side, Decimal(str(qty)), "market", options.pop("limit_price", None), 0.0, **options)


# ----------------------------------------------------------------------
# Rules
# ----------------------------------------------------------------------

def test_rules_never_use_the_future(exchange):
    full = pair_weights(market_of(exchange))
    assert (full.iloc[-60:] != 0).any(axis=1).all()
    for end in (300, 351, 402):
        cut = PairMarket(*(getattr(market_of(exchange), name).iloc[:end] for name in
                           ("closes", "volume", "taker_buy", "funding")))
        pd.testing.assert_frame_equal(pair_weights(cut), full.iloc[:end])


def test_the_loaded_history_is_long_enough(exchange):
    """A live run loads `CANDLE_DAYS` only, and must still decide what the whole history decides."""
    live = pair_weights(load_pair_market(exchange, now=exchange.now)).iloc[-1]
    whole = pair_weights(market_of(exchange)).loc[START.floor("D") - DAY]
    pd.testing.assert_series_equal(live, whole, check_names=False, check_exact=False, atol=1e-12)


def test_weights_are_balanced_and_stay_in_the_most_traded_markets(exchange):
    weights = pair_weights(market_of(exchange)).iloc[-60:]
    assert weights.sum(axis=1).abs().max() < 1e-12
    assert weights.abs().sum(axis=1).max() <= rules.FLOW_CAPITAL + rules.FUNDING_CAPITAL
    assert (weights[COINS[55:]] == 0).all().all()       # Ranked 56th to 60th by volume


def test_flow_buys_what_market_orders_buy_and_funding_shorts_what_is_expensive(exchange):
    recent = exchange.index[-14:]
    exchange.taker_buy.loc[recent, "C03USDT"] = 0.9 * exchange.volume.loc[recent, "C03USDT"]
    exchange.taker_buy.loc[recent, "C04USDT"] = 0.1 * exchange.volume.loc[recent, "C04USDT"]
    exchange.rates.loc[:, "C05USDT"], exchange.rates.loc[:, "C06USDT"] = 0.01, -0.01
    members = rules.universe(exchange.closes, exchange.volume)
    flow = rules.taker_flow(exchange.volume, exchange.taker_buy, members).iloc[-1]
    carry = rules.funding_carry(exchange.rates, members).iloc[-1]
    assert flow["C03USDT"] == pytest.approx(0.05) and flow["C04USDT"] == pytest.approx(-0.05)
    assert carry["C05USDT"] == pytest.approx(-0.05) and carry["C06USDT"] == pytest.approx(0.05)


def test_flow_is_judged_by_what_is_usual_for_the_market(exchange):
    """The same buying is news in a quiet market and noise in one that always swings."""
    quiet, wild, recent = "C04USDT", "C08USDT", exchange.index[-14:]
    swings = np.where((np.arange(len(exchange.index)) // 14) % 2, 0.8, 0.2)
    exchange.taker_buy[wild] = swings * exchange.volume[wild]
    exchange.taker_buy.loc[recent, [quiet, wild]] = 0.6 * exchange.volume.loc[recent, [quiet, wild]]
    members = rules.universe(exchange.closes, exchange.volume)
    flow = rules.taker_flow(exchange.volume, exchange.taker_buy, members).iloc[-1]
    assert flow[quiet] == pytest.approx(0.05) and flow[wild] == 0.0


def test_nobody_is_shorted_when_too_many_share_the_highest_funding(exchange):
    """Funding often sits at the same default rate. The tested rule then keeps its long side only."""
    exchange.rates.loc[:, COINS[:20]] = 0.01
    carry = rules.funding_carry(exchange.rates, rules.universe(exchange.closes, exchange.volume)).iloc[-1]
    assert (carry >= 0).all() and carry.sum() == pytest.approx(0.5)


# ----------------------------------------------------------------------
# Market data
# ----------------------------------------------------------------------

def test_only_open_markets_with_half_a_year_of_trading_are_loaded():
    exchange = FakeExchange([*COINS, "USDCUSDT"])
    yesterday = START.floor("D") - DAY
    exchange.status["C00USDT"] = "SETTLING"
    exchange.listed["C01USDT"] = yesterday - 178 * DAY + pd.Timedelta(hours=9)      # 179 days, today not counted
    exchange.listed["C02USDT"] = yesterday - 179 * DAY + pd.Timedelta(hours=9)
    market = load_pair_market(exchange, now=exchange.now)
    assert market.closes.index[-1] == yesterday         # Today's candle has only begun
    assert not {"C00USDT", "C01USDT", "USDCUSDT"} & set(market.closes)
    assert rules.universe(market.closes, market.volume).iloc[-1]["C02USDT"]


def test_incomplete_data_is_refused(exchange):
    exchange.broken = {"candles C40USDT"}
    with pytest.raises(BinanceDataError, match="C40USDT"):
        load_pair_market(exchange, now=exchange.now)
    exchange.broken = set()
    exchange.volume.loc[START.floor("D") - DAY] = 0.0
    with pytest.raises(BinanceDataError, match="2026-06-09 are not complete yet"):
        load_pair_market(exchange, now=exchange.now)


def test_missing_funding_counts_as_zero_unless_it_is_missing_everywhere(exchange, monkeypatch):
    real, gone = exchange.funding, {"C07USDT"}
    monkeypatch.setattr(exchange, "funding", lambda s, after: real(s, after).iloc[:0] if s in gone else real(s, after))
    assert (load_pair_market(exchange, now=exchange.now).funding["C07USDT"].iloc[-30:] == 0).all()
    gone.update(COINS)
    with pytest.raises(BinanceDataError, match="no recent funding"):
        load_pair_market(exchange, now=exchange.now)


class Replies:
    """Canned HTTP answers in the format of Binance's futures API."""

    def __init__(self, *bodies, status=200, used_weight=None):
        self.bodies, self.status, self.requests = list(bodies), status, []
        self.headers = {} if used_weight is None else {"X-MBX-USED-WEIGHT-1M": str(used_weight)}

    def get(self, url, params, timeout):
        self.requests.append((url.rsplit("/", 1)[1], params))
        reply = type("Reply", (), dict(status_code=self.status, ok=self.status < 400, headers=self.headers))()
        body = self.bodies.pop(0) if self.bodies else {}
        reply.json = lambda: body
        return reply


def source_with(replies) -> BinanceFuturesData:
    source = BinanceFuturesData()
    source._session = replies
    return source


def test_binance_answers_are_read_correctly(monkeypatch):
    candle = [1798761600000, "1", "4", "0.5", "2.5", "1000", 1798847999999, "2400.5", 7, "500", "1300.25", "0"]
    frame = source_with(Replies([candle])).daily_candles("BTCUSDT", 1)
    assert frame.loc[pd.Timestamp("2027-01-01", tz="UTC")].to_dict() == {"close": 2.5, "volume": 2400.5, "taker_buy": 1300.25}

    row = dict(contractType="PERPETUAL", quoteAsset="USDT", status="TRADING", onboardDate=1569398400000)
    listed = source_with(Replies({"rateLimits": [], "symbols": [
        {**row, "symbol": "BTCUSDT"}, {**row, "symbol": "TSLAUSDT", "contractType": "TRADIFI_PERPETUAL"},
        {**row, "symbol": "BTCUSDC", "quoteAsset": "USDC"}, {**row, "symbol": "X", "contractType": "CURRENT_QUARTER"},
    ]})).perpetuals()
    assert list(listed) == ["BTCUSDT", "TSLAUSDT"] and listed["BTCUSDT"].listed.year == 2019

    monkeypatch.setattr(binance_futures, "FUNDING_PAGE", 2)
    pays = [dict(fundingTime=i * 3_600_000, fundingRate="0.0001", markPrice=price) for i, price in ((1, "5"), (2, ""), (3, "7"))]
    replies = Replies(pays[:2], pays[2:])
    funding = source_with(replies).funding("BTCUSDT", pd.Timestamp(0, tz="UTC"))
    assert funding["rate"].tolist() == [0.0001] * 3 and np.isnan(funding["mark_price"].iloc[1])
    assert [params["startTime"] for _, params in replies.requests] == [1, 7_200_001]


def test_refusals_and_rate_limits(monkeypatch):
    for status, message in ((451, "location"), (429, "fewer requests"), (400, "400 on klines NOPEUSDT")):
        with pytest.raises(BinanceDataError, match=message):
            source_with(Replies(status=status)).daily_candles("NOPEUSDT", 1)
    waits = []
    monkeypatch.setattr(binance_futures.time, "sleep", waits.append)
    source_with(Replies([], used_weight=1700)).daily_candles("BTCUSDT", 1)
    assert not waits
    source_with(Replies([], used_weight=1900)).daily_candles("BTCUSDT", 1)
    assert len(waits) == 1 and 1 <= waits[0] <= 61


def test_threads_wait_for_the_rate_limit_together(monkeypatch):
    nap = threading.Barrier(4, timeout=5)               # Breaks if one thread waits for another to finish
    monkeypatch.setattr(binance_futures.time, "sleep", lambda seconds: nap.wait())
    source = source_with(Replies(*[[]] * 4, used_weight=1900))
    with ThreadPoolExecutor(4) as pool:
        assert all(frame.empty for frame in pool.map(lambda s: source.daily_candles(s, 1), COINS[:4]))


# ----------------------------------------------------------------------
# Paper account
# ----------------------------------------------------------------------

def test_fills_cross_the_spread_and_pay_the_fee(exchange, account):
    paper, price = account(), exchange.price("C01USDT")
    paper.quotes(["C01USDT"])
    paper.place(order("C01USDT", "buy", 10))
    bought = 10 * price * (1 + HALF_SPREAD)
    assert paper.report()["fees"] == pytest.approx(bought * 0.0005, abs=0.01)
    paper.get_account()
    assert paper.equity == pytest.approx(100_000 - bought * 0.0005 - 10 * price * HALF_SPREAD)
    paper.quotes(["C01USDT"])
    paper.place(order("C01USDT", "sell", 10))
    assert not paper.holdings() and paper.equity < 100_000
    with pytest.raises(BrokerError, match="No quote for C02USDT"):
        paper.place(order("C02USDT", "buy", 1))
    with pytest.raises(BrokerError, match="market orders only"):
        paper.place(order("C01USDT", "buy", 1, limit_price=Decimal(1)))


def test_longs_pay_funding_and_shorts_collect_it_only_while_open(exchange, account):
    exchange.rates.loc[:] = 0.001
    paper = account()
    paper.quotes(["C01USDT", "C02USDT"])
    paper.place(order("C01USDT", "buy", 10))
    paper.place(order("C02USDT", "sell", 30))
    today = exchange.now.floor("D")
    exchange.now += 2 * DAY                             # Two payments at 08:00, none from before
    marks = exchange.closes.loc[today:today + DAY]
    expected = 0.001 * (30 * marks["C02USDT"].sum() - 10 * marks["C01USDT"].sum())
    assert account().get_account()["funding"] == pytest.approx(expected, abs=0.01)
    assert account().get_account()["funding"] == pytest.approx(expected, abs=0.01)      # Never paid twice


def test_a_closed_market_is_settled_at_its_last_price(exchange, account):
    paper = account()
    paper.quotes(["C01USDT"])
    paper.place(order("C01USDT", "sell", 10))
    exchange.status["C01USDT"] = "SETTLING"
    exchange.now += DAY
    last = exchange.closes.loc[exchange.now.floor("D"), "C01USDT"]
    fees = paper.report()["fees"]
    paper = account()
    paper.get_account()
    assert not paper.holdings() and paper.report()["fees"] == fees
    sold = 10 * exchange.closes.loc[START.floor("D") - DAY, "C01USDT"] * (1 - HALF_SPREAD)
    gain = sold - 10 * last - fees + paper.report()["funding"]
    assert paper.equity == pytest.approx(100_000 + gain, abs=0.02)


def test_a_failed_download_changes_nothing(exchange, account, run):
    run()
    before = account().path.read_text()
    exchange.now += DAY
    exchange.broken = {f"funding {list(account().holdings())[-1]}"}
    with pytest.raises(BinanceDataError):
        run()
    assert account().path.read_text() == before


def test_a_damaged_account_is_never_replaced(account):
    path = account().path
    for content in ("{", "[]", '{"cash": 1}'):
        path.write_text(content)
        with pytest.raises(BrokerError, match="Cannot read the paper account"):
            account()
        assert path.read_text() == content


def test_the_account_has_no_key_and_no_real_money(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "key")
    monkeypatch.setenv("BINANCE_API_SECRET", "secret")
    venue = public_binance_futures()
    assert not venue.is_configured and not venue.api_key and not PaperPerpsAccount.is_real_money


# ----------------------------------------------------------------------
# Daily runs
# ----------------------------------------------------------------------

def test_daily_runs_hold_the_target_weights(exchange, account, run):
    for _ in range(3):
        result = run(RiskGuardrailConfig(max_orders_per_minute=10))
        assert result["ok"] and result["account"]["connected"]
        decided = exchange.now.floor("D") - DAY
        assert result["diagnostics"]["decided_on"] == f"{decided:%Y-%m-%d}"
        wanted = pair_weights(market_of(exchange)).loc[decided]
        held = account().report()["positions"]
        # Within the trading band, which also leaves the smallest positions unopened
        assert len(held) > 25 and all(held.get(s, 0.0) == pytest.approx(wanted[s], abs=0.0011) for s in COINS)
        assert not run()["orders"]                      # A second run on the same day has nothing to do
        exchange.now += DAY
    assert account().report()["days_recorded"] == 3


def test_a_drawdown_does_not_stop_the_record(exchange, run, tmp_path):
    run()
    exchange.now += DAY
    LiveRiskState(tmp_path / "risk.json", RiskGuardrailConfig()).observe("paper:binance-perpetuals", 200_000.0)
    result = run()
    assert result["ok"] and not result.get("halted_by_risk") and result["orders"]


def test_positions_stay_when_there_is_nothing_to_rank(exchange, account, run, monkeypatch):
    run()
    held = account().holdings()
    monkeypatch.setattr(rules, "MIN_MARKETS", 1000)
    with pytest.raises(RebalanceAborted, match="too few markets"):
        run()
    assert account().holdings().keys() == held.keys()


def test_paper_pair_command(exchange, monkeypatch, capsys, tmp_path):
    path, out = tmp_path / "cli.json", tmp_path / "out.json"
    settings = nautilus_cli.get_settings()
    monkeypatch.setattr(settings, "paper_pair_path", path)
    monkeypatch.setattr(settings, "live_state_path", tmp_path / "risk.json")
    monkeypatch.setattr(nautilus_cli, "PaperPerpsAccount", lambda path, capital: PaperPerpsAccount(
        path, capital, data=exchange, venue=exchange, clock=lambda: exchange.now,
    ))

    def cli(*arguments):
        monkeypatch.setattr(sys, "argv", ["cli", "paper-pair", *arguments])
        nautilus_cli.main()
        return capsys.readouterr().out

    with pytest.raises(SystemExit, match="No paper account yet"):
        cli("--status")
    with pytest.raises(SystemExit, match="above zero"):
        cli("--capital", "0")
    text = cli("--capital", "20000", "--json-out", str(out))
    assert "Signals of 2026-06-09" in text and "on $20,000" in text and "1 day recorded" in text
    assert json.loads(out.read_text())["rebalance"]["ok"]
    exchange.now += DAY
    before = json.loads(path.read_text())["orders"]
    assert "Sharpe ratio  after 90 days" in cli("--status")
    assert json.loads(path.read_text())["orders"] == before
    with pytest.raises(SystemExit, match="already open"):
        cli("--capital", "5000")
