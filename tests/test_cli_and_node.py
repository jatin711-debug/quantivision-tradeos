"""Command line behaviour and the live Nautilus node configuration."""

from __future__ import annotations

import dataclasses
import json
import sys

import pytest
from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment

import nautilus_cli
from nautilus_engine.config import RiskGuardrailConfig, get_settings
from nautilus_engine.live.node import (
    binance_instrument_id,
    build_binance_trading_node,
    build_node_config,
)
from nautilus_engine.live.planning import RebalanceAborted
from nautilus_engine.live.risk_state import LiveRiskState


@pytest.fixture
def cli(monkeypatch):
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["nautilus_cli.py", *args])
        nautilus_cli.main()

    return run


@pytest.fixture
def requests_made(monkeypatch):
    """Record rebalance requests instead of running them."""
    made = []

    def reconcile(self, request):
        made.append(request)
        return {"ok": True}

    monkeypatch.setattr(nautilus_cli.PortfolioReconciler, "reconcile_portfolio", reconcile)
    return made


def test_rebalances_preview_by_default(cli, requests_made):
    cli("live-alpaca")
    cli("live-binance-portfolio")
    for request in requests_made:
        assert request.dry_run and request.passive_orders and not request.liquidate_unlisted

    cli("live-alpaca", "--execute", "--market-orders", "--liquidate-unlisted", "--symbols", "AAPL", "MSFT")
    request = requests_made[-1]
    assert not request.dry_run and not request.passive_orders and request.liquidate_unlisted
    assert request.symbols == ("AAPL", "MSFT")


def test_a_rebalance_that_did_not_complete_fails_the_command(cli, monkeypatch):
    monkeypatch.setattr(nautilus_cli.PortfolioReconciler, "reconcile_portfolio", lambda *_: {"ok": False})
    with pytest.raises(SystemExit) as exit_:
        cli("live-alpaca")
    assert exit_.value.code == 1

    def abort(*_):
        raise RebalanceAborted("AAPL data is stale")

    monkeypatch.setattr(nautilus_cli.PortfolioReconciler, "reconcile_portfolio", abort)
    with pytest.raises(SystemExit, match="error: AAPL data is stale"):
        cli("live-alpaca", "--execute")


@pytest.mark.parametrize(
    "flags, maker",
    [
        (["--strategy", "adaptive"], False),
        (["--strategy", "carry_trend"], True),
        (["--strategy", "carry_trend", "--no-maker"], False),
        (["--strategy", "adaptive", "--maker"], True),
    ],
)
def test_only_carry_trend_enters_passively_unless_told(cli, monkeypatch, flags, maker):
    seen = []
    monkeypatch.setattr(nautilus_cli, "cmd_backtest", lambda args: seen.append(nautilus_cli.wants_maker(args)))
    cli("backtest", *flags)
    assert seen == [maker]


def test_live_risk_lists_and_resets_halted_accounts(cli, capsys):
    settings = get_settings()
    state = LiveRiskState(settings.live_state_path, settings.risk)
    state.reset("none")     # the file may not exist yet
    settings.live_state_path.unlink(missing_ok=True)

    with pytest.raises(SystemExit, match="Known accounts: none"):
        cli("live-risk", "--reset", "alpaca:paper")
    capsys.readouterr()
    cli("live-risk")
    assert json.loads(capsys.readouterr().out) == {}


@pytest.fixture
def credentials(monkeypatch):
    settings = dataclasses.replace(
        get_settings(),
        binance_api_key="key",
        binance_api_secret="secret",
        risk=RiskGuardrailConfig(max_orders_per_minute=7),
    )
    monkeypatch.setattr("nautilus_engine.live.node.get_settings", lambda: settings)
    return settings


def test_node_names_perpetuals_and_picks_the_environment(credentials):
    perpetual, spot = binance_instrument_id("btcusdt", futures=True), binance_instrument_id("BTCUSDT", futures=False)
    assert (str(perpetual), str(spot)) == ("BTCUSDT-PERP.BINANCE", "BTCUSDT.BINANCE")

    for testnet, environment in ((True, BinanceEnvironment.TESTNET), (False, BinanceEnvironment.LIVE)):
        config = build_node_config([perpetual], credentials, testnet=testnet, futures=True)
        for client in (config.data_clients["BINANCE"], config.exec_clients["BINANCE"]):
            assert client.environment == environment
            assert client.instrument_provider.load_ids == frozenset([perpetual])
    assert config.risk_engine.max_order_submit_rate == "7/00:01:00" and not config.risk_engine.bypass


def test_node_trades_every_requested_symbol(credentials):
    node = build_binance_trading_node(["BTCUSDT", "ETHUSDT"], "15m")
    try:
        traded = {strategy.config.instrument_id for strategy in node.trader.strategies()}
        assert traded == {"BTCUSDT-PERP.BINANCE", "ETHUSDT-PERP.BINANCE"}
    finally:
        node.dispose()


def test_node_refuses_real_money_and_missing_keys(credentials, monkeypatch):
    with pytest.raises(PermissionError, match="TRADING_MODE"):
        build_binance_trading_node(["BTCUSDT"], testnet=False)
    monkeypatch.setattr("nautilus_engine.live.node.get_settings", get_settings)
    with pytest.raises(ValueError, match="BINANCE_API_KEY"):
        build_binance_trading_node(["BTCUSDT"])
