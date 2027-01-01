"""End-to-end paper automation tests using synthetic bars and isolated SQLite."""
from datetime import datetime
from unittest.mock import Mock

import pytest

from helpers import local_client
from dashboard.automation import AutomationRequest, NS, SignalWindow
from nautilus_engine.data.catalog import generate_synthetic_ohlcv
from nautilus_engine.features.streaming import StreamingFeatureEngine
from nautilus_engine.strategies.base import SignalDecision


@pytest.fixture
def hub(tmp_path, monkeypatch):
    from dashboard import nautilus_server as server
    instance = server.UnifiedMarketHub(str(tmp_path / "paper.db"))
    monkeypatch.setattr(server, "hub", instance)
    return instance


def ingest(hub, df, *, market="crypto", sym="BTCUSDT", live=False):
    for ts, o, h, l, c, v in df.itertuples():
        hub._ingest_bar(market, sym, o, h, l, c, v, int(ts.value), allow_trading=live)


def seed(hub, sym="BTCUSDT"):
    frame = generate_synthetic_ohlcv(80, 100, "1m")
    ingest(hub, frame, sym=sym)
    return int(frame.index[-1].value)


def configure(hub, **kwargs):
    hub.automation["crypto"].configure(AutomationRequest(market="crypto", **kwargs), hub.crypto_symbols)


def open_long(hub, sym="BTCUSDT"):
    ledger = hub.crypto_ledger
    pos = ledger.open_position(sym, SignalDecision(1, 0.8, 2, 4, "TEST"), ledger.last_snapshots[sym])
    assert pos
    hub.persist_position("crypto", pos)
    return pos


def flat(hub, ts, price, **kwargs):
    hub._ingest_bar("crypto", "BTCUSDT", price, price, price, price, 100, ts, **kwargs)


def test_partial_updates_are_one_bar_and_time_stop_counts_closed_bars(hub):
    start = seed(hub)
    pos = open_long(hub)
    ledger = hub.crypto_ledger
    horizon = ledger.exit_policy.max_holding_bars
    engine = ledger.get_engine("BTCUSDT")
    prev = ledger.last_snapshots["BTCUSDT"]
    for _ in range(horizon):
        flat(hub, start + 60 * NS, pos.entry_price, closed=False)
    assert ledger.last_snapshots["BTCUSDT"] is prev
    assert pos.bars_held == 0 and engine.count == 80 and not ledger.trades
    assert len(hub.crypto_symbols["BTCUSDT"].candles) == 81
    assert not hub.crypto_symbols["BTCUSDT"].candles[-1]["closed"]
    for number in range(1, horizon + 1):
        ts = start + number * 60 * NS
        flat(hub, ts, pos.entry_price)
        flat(hub, ts, pos.stop_loss)
        flat(hub, ts - 60 * NS, pos.stop_loss, closed=False)
        assert pos.bars_held == number and engine.count == 80 + number
        assert len(ledger.trades) == int(number == horizon)
    assert ledger.trades[0].reason == "TIME_STOP"
    assert len(ledger.equity_curve) == horizon
    assert hub.crypto_symbols["BTCUSDT"].candles[-1]["closed"]


def test_partial_updates_do_not_change_indicators_or_hide_last_check(hub):
    frame = generate_synthetic_ohlcv(100, 120, "1m")
    engine = StreamingFeatureEngine()
    configure(hub, enabled=True)
    for ts, o, h, l, c, v in frame.itertuples():
        snap = engine.update_ohlcv(o, h, l, c, v, int(ts.value))
        for price in (o, (o + c) / 2):
            flat(hub, int(ts.value), price, closed=False)
        hub._ingest_bar("crypto", "BTCUSDT", o, h, l, c, v, int(ts.value))
    actual = hub.crypto_ledger.last_snapshots["BTCUSDT"]
    assert actual.to_dashboard_dict() == snap.to_dashboard_dict()
    previous = hub.automation["crypto"].latest["BTCUSDT"].copy()
    flat(hub, int(ts.value) + 60 * NS, c, closed=False)
    assert hub.automation["crypto"].latest["BTCUSDT"] == previous


def test_intrabar_exit_works_while_paused_and_cooldown_only_counts_later_closes(hub):
    start = seed(hub)
    pos = open_long(hub)
    ledger = hub.crypto_ledger
    ts = start + 60 * NS
    flat(hub, ts, pos.stop_loss, closed=False)
    assert ledger.trades[0].reason == "STOP_LOSS"
    assert not ledger.auto_trade_enabled
    configure(hub, enabled=True)
    evaluate = Mock(return_value=SignalDecision(0, 0, 2, 3))
    hub.automation["crypto"].evaluate = evaluate
    for number in range(4):
        bar_ts = ts + number * 60 * NS
        flat(hub, bar_ts, pos.stop_loss, closed=False)
        flat(hub, bar_ts, pos.stop_loss)
        flat(hub, bar_ts, pos.stop_loss)
        assert ledger.cooldown_bars["BTCUSDT"] == 3 - number
        assert not evaluate.called
    flat(hub, ts + 4 * 60 * NS, pos.stop_loss)
    evaluate.assert_called_once()


def test_stock_poll_uses_previous_close_once_skips_stale_and_handles_forming_row(hub):
    frame = generate_synthetic_ohlcv(84, 200, "5m")
    ledger = hub.stocks_ledger
    ledger.auto_trade_enabled = True
    evaluate = Mock(return_value=SignalDecision(0, 0, 2, 3))
    hub.automation["stocks"].evaluate = evaluate
    ts = frame.index[80].value
    hub._ingest_frame("stocks", "AAPL", frame.iloc[:81], preload=True, now_ns=ts + 60 * NS)
    assert ledger.get_engine("AAPL").count == 80
    for count in range(4):
        hub._ingest_frame("stocks", "AAPL", frame.iloc[:82], preload=False, now_ns=ts + (301 + 60 * count) * NS)
    assert ledger.get_engine("AAPL").count == 81
    assert ledger.last_snapshots["AAPL"].ts_ns == ts
    assert hub.stock_symbols["AAPL"].current_price == frame.iloc[81].close
    assert len(hub.stock_symbols["AAPL"].candles) == 82
    evaluate.assert_called_once()
    hub._ingest_frame("stocks", "AAPL", frame, preload=False, now_ns=ts + 86400 * NS)
    assert ledger.get_engine("AAPL").count == 84
    evaluate.assert_called_once()
    info = hub.automation["stocks"].describe("AAPL", ts // NS + 86400)
    assert info["stale"] and info["next_evaluation"] is None


def test_pause_resume_first_eligible_bar_and_provenance_survive_restart(hub):
    from dashboard.nautilus_server import UnifiedMarketHub
    frame = generate_synthetic_ohlcv(1200, 50_000, "1m")
    ingest(hub, frame.iloc[2:182])
    assert not hub.crypto_ledger.auto_trade_enabled
    configure(hub, enabled=True)
    assert not hub.crypto_ledger.positions
    ingest(hub, frame.iloc[182:183], live=True)
    signal = hub.automation["crypto"].latest["BTCUSDT"]
    assert signal["status"] == "short" and all(signal["checks"].values())
    pos = hub.crypto_ledger.positions["BTCUSDT"]
    assert pos.source == "auto" and "RANGE_MR_SHORT" in pos.reason
    configure(hub, enabled=False)
    ts = frame.index[183].value
    flat(hub, ts, pos.entry_price)
    restored = UnifiedMarketHub(hub.db.db_path)
    ledger = restored.crypto_ledger
    assert not ledger.auto_trade_enabled
    assert ledger.cash == pytest.approx(hub.crypto_ledger.cash)
    assert ledger.total_fees == pytest.approx(pos.entry_fee)
    assert ledger.positions["BTCUSDT"].bars_held == 1
    assert ledger.positions["BTCUSDT"].reason == pos.reason
    # An old preload containing prices beyond both stops must not close it.
    ingest(restored, frame.iloc[:184] * 2)
    assert ledger.positions["BTCUSDT"].bars_held == 1 and not ledger.trades
    flat(restored, ts + 60 * NS, pos.stop_loss, closed=False)
    assert not restored.db.load_all_positions()
    new_hub = UnifiedMarketHub(hub.db.db_path)
    tr = new_hub.crypto_ledger.trades[0]
    assert tr.entry_time == pos.entry_time and tr.entry_reason == pos.reason
    assert datetime.fromisoformat(tr.timestamp) > datetime.fromisoformat(tr.entry_time)
    assert tr.source == "auto" and tr.bars_held == 1
    assert new_hub.crypto_ledger.cooldown_bars["BTCUSDT"] == 3
    assert new_hub.crypto_ledger.cash == pytest.approx(ledger.cash)
    seed(new_hub)
    assert open_long(new_hub).id != pos.id


def test_settings_are_market_scoped_persistent_and_halt_does_not_rearm(hub):
    from dashboard.nautilus_server import UnifiedMarketHub, app
    with local_client(app) as client:
        cfg = dict(market="crypto", strategy="trend", timeframe="5m", risk_pct=0.25)
        assert client.post("/api/automation", json=cfg).status_code == 200
        assert client.post("/api/automation", json={**cfg, "market": "stocks", "timeframe": "1m"}).status_code == 409
        for bad in ({"risk_pct": 1.1}, {"enabled": "true"}, {"execution_mode": "alpaca_paper"}):
            assert client.post("/api/automation", json={"market": "crypto", **bad}).status_code == 422
        with client.websocket_connect("/ws/crypto") as ws:
            assert not ws.receive_json()["auto_trade_enabled"]
            for _ in range(2):
                ws.send_json({"action": "set_auto_trade", "enabled": True})
                assert ws.receive_json()["auto_trade_enabled"]
        assert client.post("/api/automation", json=cfg).status_code == 409
        restored = UnifiedMarketHub(hub.db.db_path)
        assert restored.crypto_ledger.auto_trade_enabled and not restored.stocks_ledger.auto_trade_enabled
        assert restored.automation["crypto"].config()["timeframe"] == "5m"
        assert restored.crypto_ledger.auto_risk_per_trade_pct == 0.0025
        assert client.post("/api/kill-switch", json={"market":"crypto"}).status_code == 200
        assert UnifiedMarketHub(hub.db.db_path).crypto_ledger.kill_switch_active
        assert client.post("/api/automation", json={"market":"crypto","enabled":True}).status_code == 409
        result = client.post("/api/kill-switch", json={"market":"crypto","action":"reset"}).json()
        assert not result["crypto"]["auto_trade_enabled"]
        restored = UnifiedMarketHub(hub.db.db_path)
        assert not restored.crypto_ledger.kill_switch_active and not restored.crypto_ledger.auto_trade_enabled


def test_aggregated_signal_uses_contiguous_bars_only_and_native_stops(hub):
    window = SignalWindow(60, 300)
    for ts in (0, 60, 180, 240):
        assert window.push(ts, 100, 101, 99, 100, 100) is None
    assert window.engine.count == 0
    frame = generate_synthetic_ohlcv(285, 100, "1m")
    ingest(hub, frame.iloc[:275])
    configure(hub, timeframe="5m")
    configure(hub, enabled=True)
    auto = hub.automation["crypto"]
    assert auto.windows["BTCUSDT"].engine.count == 55
    auto.evaluate = Mock(return_value=SignalDecision(0, 0, 2, 3))
    ingest(hub, frame.iloc[275:284], live=True)
    auto.evaluate.assert_called_once()
    snap = auto.evaluate.call_args.args[0]
    assert snap.ts_ns == frame.index[275].value
    assert snap.volume == pytest.approx(frame.iloc[275:280].volume.sum())
    assert snap.close == frame.iloc[279].close
    assert hub.crypto_ledger.get_engine("BTCUSDT").count == 284


def test_risk_rejection_has_concrete_reason_and_no_false_buy(hub):
    start = seed(hub)
    configure(hub, enabled=True)
    hub.automation["crypto"].evaluate = Mock(return_value=SignalDecision(1, 1, 2, 0.01))
    flat(hub, start + 60 * NS, 100)
    auto = hub.automation["crypto"]
    info = auto.describe("BTCUSDT", start // NS + 120)
    assert info["status"] == "blocked" and "cost threshold" in info["reason"]
    assert info["next_evaluation"] == start // NS + 180
    assert hub.crypto_symbols["BTCUSDT"].last_signal["direction"] == 0
    assert not hub.crypto_ledger.positions


def test_multi_position_risk_halt_cleans_all_persisted_positions(hub):
    from dashboard.nautilus_server import UnifiedMarketHub
    start = seed(hub)
    seed(hub, "ETHUSDT")
    pos = open_long(hub)
    open_long(hub, "ETHUSDT")
    ledger = hub.crypto_ledger
    ledger.equity_monitor.max_drawdown_pct = 0.00001
    flat(hub, start + 60 * NS, pos.entry_price, closed=False)
    assert ledger.kill_switch_active and len(ledger.trades) == 2
    other = UnifiedMarketHub(hub.db.db_path)
    assert other.crypto_ledger.kill_switch_active and not other.crypto_ledger.positions
    assert len(other.crypto_ledger.trades) == 2


def test_incremental_websocket_preserves_closing_tick_and_refreshes_on_reconnect(hub):
    from dashboard.nautilus_server import app
    start = seed(hub)
    ts = start + 60 * NS
    flat(hub, ts, 100, closed=False)
    with local_client(app) as client:
        with client.websocket_connect("/ws/crypto?stream=delta") as ws:
            first = ws.receive_json()
            assert not first.get("delta") and len(first["coins"]["BTCUSDT"]["candles"]) == 81
            ws.send_json({"action": "refresh"})
            tick = ws.receive_json()
            assert tick["delta"] and not tick["coins"] and tick["keep_trades"]
            flat(hub, ts, 101)
            flat(hub, ts + 60 * NS, 102, closed=False)
            ws.send_json({"action": "refresh"})
            update = ws.receive_json()
            assert list(update["coins"]) == ["BTCUSDT"]
            bars = update["coins"]["BTCUSDT"]["candles"]
            assert [(b["close"], b["closed"]) for b in bars] == [(101, True), (102, False)]
            ws.send_json({"action":"remove_symbol", "symbol":"SOLUSDT"})
            assert ws.receive_json()["removed_symbols"] == ["SOLUSDT"]
        for url in ("/ws/crypto?stream=delta", "/ws/crypto"):
            with client.websocket_connect(url) as ws:
                data = ws.receive_json()
                assert not data.get("delta") and len(data["coins"]["BTCUSDT"]["candles"]) == 82
                if "?" not in url:
                    ws.send_json({"action":"refresh"})
                    assert len(ws.receive_json()["coins"]["BTCUSDT"]["candles"]) == 82


def test_cursor_handles_eviction_and_symbol_replacement(hub):
    from dashboard.stream import FeedCursor
    start = seed(hub)
    cursor = FeedCursor()
    cursor.encode(hub.build_payload("crypto"))
    hub.crypto_symbols["BTCUSDT"].candles.clear()
    flat(hub, start + 120 * NS, 102)
    update = cursor.encode(hub.build_payload("crypto"))
    assert not update["coins"]["BTCUSDT"].get("candles_delta")
    hub.remove_symbol("crypto", "BTCUSDT")
    flat(hub, start + 120 * NS, 104)
    update = cursor.encode(hub.build_payload("crypto"))
    assert not update["coins"]["BTCUSDT"].get("candles_delta")


def test_three_symbol_feed_size_budget_and_idle_tick(hub):
    import json
    from dashboard.stream import FeedCursor
    frame = generate_synthetic_ohlcv(180, 50_000, "1m")
    for sym in hub.crypto_symbols:
        ingest(hub, frame, sym=sym)
    cursor = FeedCursor()
    cursor.encode(hub.build_payload("crypto"))
    for sym in hub.crypto_symbols:
        hub._ingest_bar("crypto", sym, 100, 101, 99, 100, 10, frame.index[-1].value + 60 * NS, closed=False)
    snapshot = hub.build_payload("crypto")
    lengths = [len(json.dumps(x, separators=(",", ":")).encode()) for x in (
        snapshot, cursor.encode(snapshot), cursor.encode(hub.build_payload("crypto")),
    )]
    print("Uncompressed JSON bytes (full, changed, idle)", lengths)
    assert lengths[1] < lengths[0] * 0.05 and lengths[2] < 2000


def test_an_operator_reset_survives_a_restart(hub):
    """A restart must not rebuild the old equity peak from past trades and halt again."""
    ledger = hub.crypto_ledger
    seed(hub)
    for move in (3.0, 0.2):     # a large win, then a large loss
        pos = open_long(hub)
        hub.persist_trade("crypto", ledger.close_position("BTCUSDT", pos.entry_price * move, reason="TEST"))
        hub.delete_persisted_position("crypto", pos.id)
        ledger._check_risk_guardrails()
    assert ledger.kill_switch_active

    ledger.reset_kill_switch()
    hub.automation["crypto"].save()
    restarted = type(hub)(db_path=hub.db.db_path).crypto_ledger

    assert restarted.total_equity() == pytest.approx(ledger.total_equity())
    restarted._check_risk_guardrails()
    assert not restarted.kill_switch_active
    assert restarted.drawdown_pct() == pytest.approx(0.0)
