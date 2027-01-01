"""Order safety: planning, circuit breakers and the live rebalance sequence."""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
import pytest

from nautilus_engine.config import AssetClassType, RiskGuardrailConfig, get_settings
from nautilus_engine.data.catalog import MarketDataCatalog, generate_synthetic_ohlcv
from nautilus_engine.live import reconcile
from nautilus_engine.live.broker import (
    BrokerError,
    BrokerUnreachable,
    Holding,
    Quote,
    SymbolRules,
)
from nautilus_engine.live.planning import PlanOptions, RebalanceAborted, cap_targets, plan_orders
from nautilus_engine.live.reconcile import PortfolioReconciler, RebalanceGate, RebalanceRequest
from nautilus_engine.live.risk_state import LiveRiskState

RISK = RiskGuardrailConfig()
WHOLE_UNITS = SymbolRules(tick_size=Decimal("0.01"), qty_step=Decimal(1), fractional_close=True)
UNIVERSE = ("AAA", "BBB", "CCC")


class FakeBroker:
    """In-memory broker that records the order of calls."""

    broker = "fake"
    asset_class = AssetClassType.EQUITIES
    supports_shorting = True
    supports_reversal = True

    def __init__(self, equity=100_000.0, positions=(), real_money=False, configured=True):
        self.equity = equity
        self.day_start_equity = equity
        self.positions = {h.symbol: h for h in positions}
        self.is_real_money = real_money
        self.is_configured = configured
        self.mode = "live" if real_money else "paper"
        self.calls, self.cancelled, self.orders = [], set(), []
        self.cancel_error = None
        self.place_hook = lambda order: None

    def get_account(self):
        self.calls.append("account")
        return {"connected": True, "equity": self.equity, "day_start_equity": self.day_start_equity}

    def holdings(self):
        self.calls.append("holdings")
        return dict(self.positions)

    def quotes(self, symbols):
        return {}

    def symbol_rules(self, symbols):
        return {s: WHOLE_UNITS for s in symbols}

    offline_symbol_rules = symbol_rules

    def cancel_open_orders(self, symbols):
        self.calls.append("cancel")
        self.cancelled |= set(symbols)
        if self.cancel_error:
            raise self.cancel_error

    def place(self, order):
        self.calls.append("place")
        self.place_hook(order)
        self.orders.append(order)
        return f"id-{len(self.orders)}"


class RecordedData(MarketDataCatalog):
    """Serves fixed candles as if a provider had returned them."""

    def __init__(self, frames):
        self.frames = frames

    def load_ohlcv(self, asset_class, symbol, timeframe, **kwargs):
        if symbol not in self.frames:
            raise ConnectionError("provider down")
        return self.frames[symbol]


def real_looking_frames(symbols=UNIVERSE, bars=300):
    """Trending candles labelled as provider data, ending on the latest closed bar."""
    frames = {}
    for i, symbol in enumerate(symbols):
        df = generate_synthetic_ohlcv(bars, 100 + 10 * i, "1d", seed=i, drift_regimes=True)
        df.index = pd.date_range(end=pd.Timestamp.now("UTC").normalize(), periods=bars, freq="D")
        df.attrs = {}       # Generated candles are labelled as synthetic
        frames[symbol] = df
    return frames


@pytest.fixture
def make(tmp_path, monkeypatch):
    """Build a reconciler whose strategy always wants 20% in AAA."""
    monkeypatch.setattr(reconcile, "compute_live_target_weights", _fixed_targets)

    def build(client, frames=None, risk=RISK, gate=None):
        return PortfolioReconciler(
            client,
            risk=risk,
            risk_state=LiveRiskState(tmp_path / "risk.json", risk),
            catalog=RecordedData(real_looking_frames() if frames is None else frames),
            gate=gate or RebalanceGate(),
        )

    return build


def _fixed_targets(universe, asset_class, timeframe, config, *, use_ml, drawdown):
    weights = {symbol: 0.0 for symbol in universe.frames}
    weights["AAA"] = 0.20
    return weights, {
        "latest_prices": {s: float(df["close"].iloc[-1]) for s, df in universe.frames.items()},
        "missing_symbols": universe.skipped,
        "drawdown_seen": drawdown,
    }


def live(**overrides):
    return RebalanceRequest(symbols=UNIVERSE, dry_run=False, **overrides)


# ----------------------------------------------------------------------
# Refusing to trade
# ----------------------------------------------------------------------

def test_missing_credentials_never_become_a_silent_dry_run(make):
    broker = FakeBroker(configured=False)
    with pytest.raises(RebalanceAborted, match="credentials"):
        make(broker).reconcile_portfolio(live())
    assert not broker.calls


def test_simulated_data_is_refused_for_real_orders(make):
    broker = FakeBroker()
    with pytest.raises(RebalanceAborted, match="Simulated data"):
        make(broker).reconcile_portfolio(live(allow_synthetic=True))
    assert not broker.calls


def test_real_money_needs_trading_mode_live(make):
    assert get_settings().trading_mode.value == "paper"
    broker = FakeBroker(real_money=True)
    with pytest.raises(PermissionError, match="TRADING_MODE=live"):
        make(broker).reconcile_portfolio(live())
    assert not broker.calls


def test_data_outage_aborts_instead_of_selling_the_missing_symbol(make):
    frames = real_looking_frames()
    del frames["BBB"]
    broker = FakeBroker(positions=[Holding("BBB", 100, 110.0)])
    with pytest.raises(RebalanceAborted, match="BBB: no data"):
        make(broker, frames).reconcile_portfolio(live())
    assert "cancel" not in broker.calls and not broker.orders


def test_stale_and_lagging_symbols_abort(make):
    frames = real_looking_frames()
    frames["CCC"] = frames["CCC"].iloc[:-1]
    with pytest.raises(RebalanceAborted, match="CCC: behind the other symbols"):
        make(FakeBroker(), frames).reconcile_portfolio(live())

    old = {symbol: df.iloc[:-30] for symbol, df in real_looking_frames().items()}
    with pytest.raises(RebalanceAborted, match="stale"):
        make(FakeBroker(), old).reconcile_portfolio(live())


def test_dry_run_reports_missing_symbols_and_sends_nothing(make):
    frames = real_looking_frames()
    del frames["CCC"]
    broker = FakeBroker()
    result = make(broker, frames).reconcile_portfolio(RebalanceRequest(symbols=UNIVERSE))
    assert result["mode"] == "dry_run" and list(result["missing_symbols"]) == ["CCC"]
    assert [o["status"] for o in result["orders"]] == ["DRY_RUN"]
    assert not broker.calls


# ----------------------------------------------------------------------
# Sequence and scope
# ----------------------------------------------------------------------

def test_orders_are_cancelled_before_positions_are_read(make):
    broker = FakeBroker()
    result = make(broker).reconcile_portfolio(live())
    assert broker.calls == ["account", "cancel", "holdings", "place"]
    assert result["ok"] and result["orders"][0]["status"] == "SUBMITTED"


def test_failed_cancel_sends_no_orders(make):
    broker = FakeBroker()
    broker.cancel_error = BrokerError("still open")
    with pytest.raises(BrokerError, match="still open"):
        make(broker).reconcile_portfolio(live())
    assert not broker.orders


def test_holdings_outside_the_universe_are_left_alone_by_default(make):
    broker = FakeBroker(positions=[Holding("ZZZ", 100, 50.0)])
    result = make(broker).reconcile_portfolio(live())
    assert result["unmanaged_positions"] == {"ZZZ": 5000.0}
    assert "ZZZ" not in broker.cancelled and {o.symbol for o in broker.orders} == {"AAA"}


def test_liquidate_unlisted_closes_them_when_asked(make):
    broker = FakeBroker(positions=[Holding("ZZZ", 100, 50.0), Holding("BTCUSD", 1, 50.0, tradable=False)])
    result = make(broker).reconcile_portfolio(live(liquidate_unlisted=True))
    first = broker.orders[0]
    assert (first.symbol, first.side, first.qty, first.reduce_only) == ("ZZZ", "sell", 100, True)
    assert list(result["unmanaged_positions"]) == ["BTCUSD"]


def test_order_limit_and_failures_are_reported_per_order(make):
    risk = RiskGuardrailConfig(max_orders_per_minute=2)
    broker = FakeBroker(positions=[Holding("BBB", 50, 110.0), Holding("CCC", 50, 120.0)])

    def hook(order):
        raise BrokerUnreachable("timeout") if order.symbol == "BBB" else BrokerError("no margin")

    broker.place_hook = hook
    result = make(broker, risk=risk).reconcile_portfolio(live())
    status = {o["symbol"]: o["status"] for o in result["orders"]}
    assert status == {"BBB": "UNKNOWN", "CCC": "REJECTED", "AAA": "SKIPPED"}
    assert result["ok"] is False


# ----------------------------------------------------------------------
# Circuit breakers
# ----------------------------------------------------------------------

def test_drawdown_halt_survives_a_restart_until_reset(make):
    broker = FakeBroker(equity=100_000)
    assert make(broker).reconcile_portfolio(live())["ok"]

    broker.equity = broker.day_start_equity = 89_000
    sent = len(broker.orders)
    for _ in range(2):      # Each make() is a new process reading the same file
        halted = make(broker).reconcile_portfolio(live())
        assert halted["halted_by_risk"] and "Max drawdown" in halted["reason"]
        assert "live-risk --reset fake:paper" in halted["reason"]
    assert len(broker.orders) == sent

    reconciler = make(broker)
    assert reconciler.risk_state.reset("fake:paper")
    assert reconciler.reconcile_portfolio(live())["ok"]


def test_drawdown_reaches_the_allocator(make):
    broker = FakeBroker(equity=100_000)
    make(broker).reconcile_portfolio(live())
    broker.equity = broker.day_start_equity = 95_000
    result = make(broker).reconcile_portfolio(live())
    assert result["diagnostics"]["drawdown_seen"] == pytest.approx(0.05)


def test_daily_loss_from_the_broker_halts(make):
    broker = FakeBroker(equity=96_000)
    broker.day_start_equity = 100_000
    result = make(broker).reconcile_portfolio(live())
    assert result["halted_by_risk"] and "Daily loss" in result["reason"]


def test_daily_baseline_is_the_previous_days_last_equity(tmp_path):
    state = LiveRiskState(tmp_path / "risk.json", RISK)
    day = date(2026, 3, 2)
    state.observe("a", 100.0, today=day)
    state.observe("a", 101.0, today=day)
    overnight = state.observe("a", 97.0, today=day + timedelta(days=1))
    assert overnight.day_start_equity == 101.0 and overnight.check(97.0) is not None
    # After a long gap the old value says nothing about today's loss
    assert state.observe("a", 90.0, today=day + timedelta(days=30)).day_start_equity == 90.0


def test_damaged_risk_state_fails_closed(tmp_path):
    path = tmp_path / "risk.json"
    path.write_text("{broken")
    with pytest.raises(RuntimeError, match="Cannot read"):
        LiveRiskState(path, RISK).observe("a", 1.0)
    assert path.read_text() == "{broken"


def test_flatten_stops_a_running_rebalance_and_blocks_new_ones(make):
    gate = RebalanceGate()
    gate.IN_FLIGHT_ORDER_WAIT = 0.01
    broker = FakeBroker(positions=[Holding("BBB", 50, 110.0), Holding("CCC", 50, 120.0)])

    def flatten_after_first(order):
        with gate.flatten():
            with pytest.raises(RebalanceAborted, match="flatten is running"):
                with gate.rebalance():
                    pass

    broker.place_hook = flatten_after_first
    result = make(broker, gate=gate).reconcile_portfolio(live())
    assert [o["status"] for o in result["orders"]] == ["SUBMITTED", "SKIPPED", "SKIPPED"]
    with gate.rebalance():
        with pytest.raises(RebalanceAborted, match="still running"):
            with gate.rebalance():
                pass


# ----------------------------------------------------------------------
# Planning
# ----------------------------------------------------------------------

def plan(target, held=0.0, *, price=100.0, quote=None, rules=WHOLE_UNITS, **options):
    return plan_orders(
        {"AAA": target},
        {"AAA": Holding("AAA", held, price)} if held else {},
        {"AAA": quote} if quote else {},
        {"AAA": price},
        {"AAA": rules},
        PlanOptions(equity=10_000, **options),
    )


def test_cap_targets_enforces_position_and_total_limits():
    capped = cap_targets({"A": 0.5, "B": -0.5, "C": 0.1}, RISK)
    assert capped == {"A": 0.2, "B": -0.2, "C": 0.1}
    risk = RiskGuardrailConfig(max_total_exposure_pct=0.5)
    scaled = cap_targets({"A": 0.2, "B": -0.2, "C": 0.1}, risk, unmanaged_exposure=0.25)
    assert sum(map(abs, scaled.values())) == pytest.approx(0.25)
    with pytest.raises(RebalanceAborted, match="outside the universe"):
        cap_targets({"A": 0.2}, risk, unmanaged_exposure=0.6)


@pytest.mark.parametrize(
    "target, held, side, qty, reduce_only",
    [
        (0.20, 0, "buy", 20, False),
        (0.10, 20, "sell", 10, True),
        (0.0, 20.5, "sell", 20.5, True),       # Fractions are closed in full
        (0.0, -20, "buy", 20, True),
        (-0.20, 20, "sell", 40, False),        # A reversal must not be reduce-only
    ],
)
def test_plan_side_quantity_and_reduce_only(target, held, side, qty, reduce_only):
    order, = plan(target, held)
    assert (order.side, float(order.qty), order.reduce_only) == (side, qty, reduce_only)


def test_plan_closes_before_reversing_when_the_broker_requires_it():
    order, = plan(-0.20, 20, allow_reversal=False)
    assert order.qty == 20 and order.reduce_only and "closing before reversing" in order.reason


def test_plan_skips_small_changes_but_always_closes():
    assert plan(0.22, 20) == []
    assert plan(0.0, 1)[0].qty == 1


def test_passive_prices_never_cross_and_wide_quotes_are_ignored():
    rules = SymbolRules(tick_size=Decimal("0.5"), qty_step=Decimal(1))
    tight = Quote(99.8, 100.2)
    assert plan(0.2, quote=tight, rules=rules)[0].limit_price == Decimal("99.5")
    assert plan(-0.2, quote=tight, rules=rules)[0].limit_price == Decimal("100.5")
    assert plan(0.2, quote=Quote(80.0, 120.0))[0].limit_price == Decimal("99.95")
    assert plan(0.2, passive=False)[0].limit_price is None


def test_minimum_notional_applies_to_entries_not_exempt_reductions():
    rules = SymbolRules(Decimal("0.01"), Decimal("0.001"), min_notional=500.0)
    assert plan(0.04, rules=rules) == []
    exempt = SymbolRules(
        Decimal("0.01"), Decimal("0.001"), min_notional=500.0, reductions_exempt_from_min_notional=True,
    )
    assert plan(0.0, 1, rules=exempt)[0].reduce_only
    assert plan(0.0, 1, rules=rules) == []


def test_risk_state_file_is_plain_json(tmp_path):
    path = tmp_path / "state" / "risk.json"
    LiveRiskState(path, RISK).observe("alpaca:paper", 50.0, today=date(2026, 1, 1))
    assert json.loads(path.read_text())["alpaca:paper"]["peak_equity"] == 50.0
    assert list(path.parent.iterdir()) == [path]
