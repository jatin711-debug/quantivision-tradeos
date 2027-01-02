"""The rules shared by backtests, paper trading and live execution."""

from __future__ import annotations

import pytest

from nautilus_engine.config import CRYPTO_FUTURES_COSTS, RiskGuardrailConfig
from nautilus_engine.trading.allocation import AllocationConfig, drawdown_scale, momentum
from nautilus_engine.trading.costs import clears_costs, round_trip_cost_bps
from nautilus_engine.trading.exits import BracketState, ExitPolicy, ExitReason
from nautilus_engine.trading.risk import BreachKind, EquityMonitor, loss_cooldown_bars
from nautilus_engine.trading.sizing import EntryBracket, entry_bracket, risk_sized_quantity


@pytest.fixture(params=[1, -1], ids=["long", "short"])
def side(request):
    return request.param


def open_bracket(side):
    return BracketState.open(side, 100.0, EntryBracket(stop_distance=2.0, target_distance=10.0))


def advance(state, side, best, worst, close, policy=ExitPolicy(), **options):
    """Advance by distances from entry: `best` in the trade's favour, `worst` against it."""
    levels = (100 + side * best, 100 - side * worst)
    return state.advance(
        high=max(levels), low=min(levels), close=100 + side * close,
        atr=1.0, policy=policy, round_trip_bps=20.0, **options,
    )


def test_stop_is_assumed_first_when_a_bar_spans_both_levels(side):
    assert advance(open_bracket(side), side, best=11, worst=3, close=0) is ExitReason.STOP_LOSS
    assert advance(open_bracket(side), side, best=11, worst=1, close=9) is ExitReason.TAKE_PROFIT


def test_trail_waits_for_the_trigger_and_never_loosens(side):
    state = open_bracket(side)
    assert advance(state, side, best=2.9, worst=0, close=2.5) is None
    assert not state.trailing_active and state.stop_price == 100 - side * 2

    advance(state, side, best=3.0, worst=0, close=3)        # +1.5R
    assert state.trailing_active
    assert (state.stop_price - 100) * side == pytest.approx(0.5)    # 2.5 ATR behind the best price

    advance(state, side, best=5.0, worst=-2, close=3)
    tightened = state.stop_price
    advance(state, side, best=4.0, worst=-3, close=3.5)
    assert (tightened - 100) * side == pytest.approx(2.5)
    assert state.stop_price == tightened


def test_quotes_protect_but_only_closed_bars_age_or_trail(side):
    state = open_bracket(side)
    policy = ExitPolicy(max_holding_bars=2)
    for _ in range(5):
        assert advance(state, side, best=4, worst=0, close=4, policy=policy, completed=False) is None
    assert state.bars_held == 0 and not state.trailing_active

    assert advance(state, side, best=0, worst=0, close=0.9, policy=ExitPolicy(max_holding_bars=2, trailing_enabled=False)) is None
    assert advance(state, side, best=0, worst=0, close=0.9, policy=ExitPolicy(max_holding_bars=2, trailing_enabled=False)) is ExitReason.TIME_STOP
    assert advance(open_bracket(side), side, best=0, worst=2, close=0, completed=False) is ExitReason.STOP_LOSS


def test_equity_monitor_reports_drawdown_and_daily_loss():
    monitor = EquityMonitor(max_drawdown_pct=0.10, max_daily_loss_pct=0.03, equity=100.0)
    assert monitor.update(120.0, day=1) is None
    assert monitor.update(117.0, day=2) is None
    assert monitor.update(113.0, day=2).kind is BreachKind.DAILY_LOSS
    assert monitor.update(108.0, day=3).kind is BreachKind.DRAWDOWN


def test_reset_measures_losses_from_the_current_equity():
    monitor = EquityMonitor(max_drawdown_pct=0.10, max_daily_loss_pct=0.03, equity=100.0)
    assert monitor.update(85.0, day=1) is not None
    monitor.rebase(85.0)
    assert monitor.update(84.0, day=1) is None
    assert monitor.update(75.0, day=2).kind is BreachKind.DRAWDOWN


def test_losing_streaks_extend_the_cooldown():
    risk = RiskGuardrailConfig(max_consecutive_losses=3, cooldown_bars_after_loss=4)
    assert [loss_cooldown_bars(n, risk) for n in (1, 2, 3, 5)] == [4, 4, 12, 12]


def test_costs_count_the_spread_on_every_crossing():
    taker, maker = round_trip_cost_bps(CRYPTO_FUTURES_COSTS), round_trip_cost_bps(CRYPTO_FUTURES_COSTS, maker_entry=True)
    saved_fee = (CRYPTO_FUTURES_COSTS.taker_fee - CRYPTO_FUTURES_COSTS.maker_fee) * 1e4
    assert taker - maker == pytest.approx(saved_fee + CRYPTO_FUTURES_COSTS.half_spread_bps)
    assert clears_costs(1.0, 100.0, round_trip_bps=20.0, min_reward_to_cost=5.0)
    assert not clears_costs(0.99, 100.0, round_trip_bps=20.0, min_reward_to_cost=5.0)


def test_position_size_risks_the_budget_and_respects_the_notional_cap():
    size = dict(equity=100_000.0, price=100.0, stop_distance=2.0, risk_pct=0.005, size_scale=1.0)
    assert risk_sized_quantity(**size, max_notional=1e9) * 2.0 == pytest.approx(500.0)
    assert risk_sized_quantity(**size, max_notional=10_000.0) == pytest.approx(100.0)
    assert risk_sized_quantity(**size, max_notional=-1.0) == 0.0
    assert entry_bracket(atr=0.0, price=100.0, stop_atr_mult=2, tp_atr_mult=4).stop_distance > 0


def test_momentum_skips_the_latest_week_and_handles_short_history():
    closes = [100.0] * 121 + [200.0] * 5       # the jump is inside the skipped window
    full = momentum(closes)
    assert (full.mom_60_skip5, full.mom_120_skip5) == (0.0, 0.0)
    assert full.mom_20 == pytest.approx(1.0)
    assert momentum([100.0] * 10).as_features() == [0.0, 0.0, 0.0]


def test_exposure_shrinks_as_drawdown_grows():
    cfg = AllocationConfig(bars_per_year=252)
    scales = [drawdown_scale(d, cfg) for d in (0.0, 0.04, 0.08, 0.12, 0.5)]
    assert scales[0] == 1.0
    assert scales == sorted(scales, reverse=True) and scales[-1] < 1.0
