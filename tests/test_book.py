"""The diversified book: rules without hindsight, honest accounting, and safe live orders."""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd
import pytest
from test_live_orders import FakeBroker, RecordedData

import nautilus_cli
from nautilus_engine.book import BookDataError, BookMode, BookPrices, backtest_book, load_book_prices, rules
from nautilus_engine.book import data as book_data
from nautilus_engine.book import target_weights
from nautilus_engine.book.definition import COINS, ETFS, SLEEVES, SYMBOLS
from nautilus_engine.book.simulator import simulate, trading_costs
from nautilus_engine.config import RiskGuardrailConfig
from nautilus_engine.live.book_executor import BROKER_SYMBOLS, BookExecutor, book_request
from nautilus_engine.live.planning import RebalanceAborted
from nautilus_engine.live.reconcile import RebalanceGate
from nautilus_engine.live.risk_state import LiveRiskState

TODAY = pd.Timestamp("2026-06-10 00:05", tz="UTC")      # Just after Tuesday 9 June has ended
ALL_RULES = {
    rules.coin_breakout: COINS, rules.coin_momentum: COINS, rules.etf_trend: ETFS[:8],
    rules.dip_buying: ("SPY", "QQQ"), rules.volatility_target: ("SPY",),
}


def candles(symbols=SYMBOLS, last_day="2026-06-09", years=4):
    """Daily candles as the providers stamp them: coins every day, ETFs on weekdays at 04:00 UTC."""
    frames = {}
    for i, symbol in enumerate(symbols):
        coin = symbol in COINS
        days = pd.date_range(end=last_day, periods=365 * years, freq="D", tz="UTC")
        days = days if coin else days[days.weekday < 5] + pd.Timedelta(hours=4)
        rng = np.random.default_rng(i)
        drift = np.sin(np.arange(len(days)) / 90.0 + i) * (0.004 if coin else 0.0012)
        close = 100.0 * np.exp(np.cumsum(rng.normal(0.0003, 0.03 if coin else 0.01, len(days)) + drift))
        if symbol == "BIL":
            close = 90.0 * np.exp(np.arange(len(days)) * 0.04 / 252)
        open_ = np.concatenate([[100.0], close[:-1]]) * (1.0 + rng.normal(0.0, 0.0002, len(days)))
        frames[symbol] = pd.DataFrame(
            dict(open=open_, high=np.maximum(open_, close), low=np.minimum(open_, close), close=close, volume=1e6),
            index=days,
        )
    return frames


@pytest.fixture(scope="module")
def frames():
    return candles()


@pytest.fixture(scope="module")
def prices(frames):
    return BookPrices.from_frames(frames)


# ----------------------------------------------------------------------
# Rules
# ----------------------------------------------------------------------

@pytest.mark.parametrize("rule", ALL_RULES, ids=lambda rule: rule.__name__)
def test_rules_never_use_the_future(rule, prices):
    closes = prices.closes[list(ALL_RULES[rule])].dropna()
    full = rule(closes)
    assert (full.to_numpy() > 0).any() and (full >= 0).all().all() and full.sum(axis=1).max() <= 1.0 + 1e-9
    for end in (700, 851, 902):
        pd.testing.assert_frame_equal(rule(closes.iloc[:end]), full.iloc[:end])


def test_breakout_buys_the_high_and_sells_at_the_raised_stop():
    path = [100, 101, 99, 100, 105, 110, 120, 116, 112, 108, 104]
    close = pd.Series(path, dtype=float)
    held = rules._breakout(close, lookback=3, size=np.ones(len(path)))
    #       warm-up     high at 105, held to 112 while the stop rises to 115 after the 120 close
    assert held.tolist() == [0, 0, 0, 0, 1, 1, 1, 1, 0, 0, 0]


def test_dips_are_bought_in_an_uptrend_only():
    days = pd.date_range("2024-01-01", periods=300, freq="B")
    wobble = np.where(np.arange(300) % 2, 1.001, 0.999)
    for slope, bought in ((0.001, True), (-0.001, False)):
        close = pd.Series(100.0 * np.exp(slope * np.arange(300)) * wobble, index=days)
        close.iloc[-4:] = close.iloc[-5] * np.array([0.98, 0.95, 0.96, 1.03])
        assert rules._dip_position(close).iloc[-4:].tolist() == ([1, 1, 1, 0] if bought else [0, 0, 0, 0])


def test_volatility_target_cuts_exposure_when_markets_shake():
    calm, wild = np.full(60, 0.002), np.full(40, 0.03)
    moves = np.concatenate([calm, wild]) * np.where(np.arange(100) % 2, 1, -1)
    weights = rules.volatility_target(pd.DataFrame({"SPY": 100.0 * np.cumprod(1.0 + moves)}))["SPY"]
    assert weights.iloc[59] == 1.0
    # Within the 10% band that saves small trades
    assert weights.iloc[-1] == pytest.approx(0.15 / (0.03 * np.sqrt(252)), rel=0.10)


# ----------------------------------------------------------------------
# Combined weights
# ----------------------------------------------------------------------

@pytest.mark.parametrize("mode", BookMode)
def test_the_book_never_borrows_and_keeps_cash_for_coins(mode, prices):
    weights = target_weights(prices.closes, mode)
    assert list(weights) == list(SYMBOLS)
    coin_capital = SLEEVES[mode][0].capital
    assert (weights >= 0).all().all()
    assert weights[list(COINS)].sum(axis=1).max() <= coin_capital + 1e-9
    assert weights[list(ETFS)].sum(axis=1).to_numpy() == pytest.approx(1.0 - coin_capital)


def test_a_live_run_gets_the_same_weights_as_the_backtest(frames, prices):
    history = target_weights(prices.closes)
    for day in ("2026-06-05", "2026-06-06", "2026-06-07"):      # Friday and the weekend
        end = pd.Timestamp(day, tz="UTC") + pd.Timedelta(hours=23)
        live = BookPrices.from_frames({s: df.loc[:end] for s, df in frames.items()})
        pd.testing.assert_series_equal(target_weights(live.closes).iloc[-1], history.loc[day], check_freq=False)


# ----------------------------------------------------------------------
# Prices and simulation
# ----------------------------------------------------------------------

def test_orders_fill_at_the_next_price_on_offer(frames, prices):
    friday, sunday, monday = (pd.Timestamp(f"2026-06-0{d}", tz="UTC") for d in (5, 7, 8))
    monday_open = frames["SPY"]["open"].loc[monday + pd.Timedelta(hours=4)]
    assert prices.executions.loc[friday, "SPY"] == prices.executions.loc[sunday, "SPY"] == monday_open
    assert prices.executions.loc[sunday, "BTCUSDT"] == frames["BTCUSDT"]["close"].loc[sunday]
    assert np.isnan(prices.executions.iloc[-1]["SPY"])      # Tomorrow's open is not known yet


def simulated(weights, path, bps=0.0):
    index = pd.date_range("2026-01-01", periods=len(path), freq="D")
    targets = pd.DataFrame({"SPY": weights}, index=index, dtype=float)
    return simulate(targets, pd.DataFrame({"SPY": path}, index=index, dtype=float), pd.Series({"SPY": bps}))


def test_a_signal_earns_the_following_move_not_its_own():
    assert simulated([0, 1, 1], [100, 110, 121]).equity.tolist() == pytest.approx([1.0, 1.0, 1.1])


def test_costs_are_charged_on_what_is_traded():
    result = simulated([1, 1, 0, 0], [100, 100, 100, 100], bps=10)
    assert result.equity.iloc[-1] == pytest.approx((1 - 0.001) - 0.001, abs=1e-5)
    assert result.traded.sum() == pytest.approx(2.0, abs=0.01)


def test_small_drifts_are_left_alone_but_exits_are_complete():
    result = simulated([0.5, 0.505, 0.52, 0.0], [100, 100, 100, 100])
    assert result.traded.tolist() == pytest.approx([0.5, 0.0, 0.02, 0.52])


def test_untimed_portfolio_matches_a_hand_calculation(prices):
    spy = backtest_book(prices, start=pd.Timestamp("2024-01-01", tz="UTC"))[2]
    path = prices.executions["SPY"].loc["2024-01-01":].dropna()
    growth = path.iloc[-1] / path.iloc[0]
    assert spy.name == "SPY" and spy.stats.total_return_pct == pytest.approx((growth - 1) * 100, abs=0.15)


def test_higher_costs_and_more_trials_lower_the_result(prices):
    options = dict(start=pd.Timestamp("2024-01-01", tz="UTC"))
    base, costly, doubtful = (
        backtest_book(prices, **options, **extra)[0].stats
        for extra in ({}, {"cost_multiplier": 3.0}, {"trials": 50})
    )
    assert costly.final_equity < base.final_equity
    assert doubtful.sharpe_ratio == base.sharpe_ratio
    assert doubtful.sharpe_confidence_pct < base.sharpe_confidence_pct
    assert trading_costs(2.0)["BTCUSDT"] == 60.0
    spy, spy_after_trials = (backtest_book(prices, **options, trials=n)[2].stats for n in (1, 50))
    assert spy == spy_after_trials      # A benchmark is not a pick from a list
    with pytest.raises(ValueError, match="days of prices"):
        backtest_book(prices, start=pd.Timestamp("2026-06-01", tz="UTC"))


# ----------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------

def without(frames, symbol):
    return {s: df for s, df in frames.items() if s != symbol}


def test_the_book_needs_every_market_and_current_prices(frames):
    assert load_book_prices(RecordedData(frames), require_current=True, now=TODAY).closes.index[-1].day == 9
    with pytest.raises(BookDataError, match="GLD: no data"):
        load_book_prices(RecordedData(without(frames, "GLD")))
    lagging = {**frames, "GLD": frames["GLD"].iloc[:-1]}
    with pytest.raises(BookDataError, match="GLD: out of date, last closed day 2026-06-08"):
        load_book_prices(RecordedData(lagging), require_current=True, now=TODAY)
    with pytest.raises(BookDataError, match="BTCUSDT: out of date"):
        load_book_prices(RecordedData(frames), require_current=True, now=TODAY + pd.Timedelta(days=9))


# ----------------------------------------------------------------------
# Live
# ----------------------------------------------------------------------

@pytest.fixture
def executor(tmp_path, frames, monkeypatch):
    monkeypatch.setattr(book_data, "is_stale", lambda *args, **kwargs: False)

    def build(broker, risk=RiskGuardrailConfig(), mode=BookMode.PASSIVE, data=frames):
        return BookExecutor(
            mode, broker, risk, risk_state=LiveRiskState(tmp_path / "risk.json", risk),
            catalog=RecordedData(data), gate=RebalanceGate(),
        )

    return build


def test_live_book_orders_match_its_targets(executor, prices):
    broker = FakeBroker(equity=1_000_000.0)
    result = executor(broker, RiskGuardrailConfig(max_orders_per_minute=20)).reconcile_portfolio(
        book_request(dry_run=False)
    )
    wanted = target_weights(prices.closes, BookMode.PASSIVE).iloc[-1]
    assert result["ok"] and result["diagnostics"]["decided_on"] == "2026-06-09"
    sent = {order.symbol: order for order in broker.orders}
    assert "BTC/USD" in sent and "BTCUSDT" not in sent and "ETH/USD" not in sent
    assert all(order.order_type == "market" and order.side == "buy" for order in broker.orders)
    for symbol, weight in wanted.items():
        if weight > 0 and symbol not in COINS:      # The fake broker trades whole units only
            assert sent[BROKER_SYMBOLS[symbol]].est_notional == pytest.approx(weight * 1e6, rel=0.01)


def test_account_limits_still_apply(executor):
    strict = RiskGuardrailConfig(max_position_notional_pct=0.02, max_total_exposure_pct=0.5)
    targets = executor(FakeBroker(), strict).reconcile_portfolio(book_request())["target_weights"]
    assert targets["BTC/USD"] <= 0.02 and targets["SPY"] > 0.10
    assert sum(targets.values()) == pytest.approx(0.5, abs=0.001)

    broker = FakeBroker(equity=100_000.0)
    book = executor(broker)
    book.risk_state.observe("fake:paper", 120_000.0)
    halted = book.reconcile_portfolio(book_request(dry_run=False))
    assert halted["halted_by_risk"] and not broker.orders


def test_no_orders_on_missing_prices(executor, frames):
    broker = FakeBroker()
    with pytest.raises(RebalanceAborted, match="DBC: no data"):
        executor(broker, data=without(frames, "DBC")).reconcile_portfolio(book_request(dry_run=False))
    assert not broker.orders and "cancel" not in broker.calls


# ----------------------------------------------------------------------
# Command line
# ----------------------------------------------------------------------

def test_book_commands(monkeypatch, capsys, prices, tmp_path):
    monkeypatch.setattr(nautilus_cli, "load_book_prices", lambda **kwargs: prices)
    out = tmp_path / "book.json"
    monkeypatch.setattr(sys, "argv", ["cli", "book", "--start", "2023-07-01", "--json-out", str(out)])
    nautilus_cli.main()
    text = capsys.readouterr().out
    assert "From 2024, unseen" in text and text.count("Same assets, untimed") == 3
    assert len(json.loads(out.read_text())["Whole period"]) == 3

    requests = []
    monkeypatch.setattr(nautilus_cli.BookExecutor, "reconcile_portfolio", lambda self, r: requests.append(r) or {"ok": True})
    monkeypatch.setattr(sys, "argv", ["cli", "live-book", "--mode", "timed"])
    nautilus_cli.main()
    assert requests[0].dry_run and not requests[0].passive_orders
    monkeypatch.setattr(sys, "argv", ["cli", "live-book"])
    with pytest.raises(SystemExit):     # The choice between timed and passive is never implicit
        nautilus_cli.main()
