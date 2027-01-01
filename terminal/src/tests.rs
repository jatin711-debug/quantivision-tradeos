use crossterm::event::{KeyCode, KeyEvent, KeyEventKind, KeyModifiers};
use unicode_width::UnicodeWidthStr;

use crate::{
    api::{Request, Update},
    app::{App, Load, VIEWS, View},
    model::*,
    snapshot,
};

fn key() -> ChartKey {
    ChartKey {
        market: Market::Crypto,
        symbol: "BTCUSDT".into(),
        interval: INTERVALS[2],
        days: 7,
    }
}

fn example() -> App {
    App::new(key(), View::Desk, true)
}

fn press(app: &mut App, code: KeyCode) {
    app.handle(KeyEvent::new(code, KeyModifiers::NONE));
}

fn enter(app: &mut App, text: &str) {
    press(app, KeyCode::Char('/'));
    for c in text.chars() {
        press(app, KeyCode::Char(c));
    }
    press(app, KeyCode::Enter);
}

#[test]
fn every_view_resizes_including_tiny_and_compact_terminals() {
    let mut app = example();
    for (width, height) in [
        (20, 5),
        (63, 17),
        (64, 18),
        (76, 18),
        (77, 24),
        (78, 24),
        (80, 24),
        (90, 22),
        (104, 30),
        (124, 32),
        (125, 32),
        (132, 38),
        (165, 50),
    ] {
        for (i, view) in VIEWS.iter().enumerate() {
            press(&mut app, KeyCode::F(i as u8 + 1));
            assert_eq!(app.view, *view);
            let frame = snapshot(&app, width, height).unwrap();
            assert_eq!(
                frame.lines().count(),
                if width < 64 {
                    height as usize - 1
                } else {
                    height as usize
                }
            );
            assert!(frame.lines().all(|l| l.width() <= width as usize));
            if width < 64 {
                assert!(frame.contains("Resize"));
            } else {
                assert!(frame.contains("DEMO"));
                assert!(frame.contains("q Quit"));
                if *view == View::Desk {
                    let hints = frame.lines().last().unwrap();
                    assert!(
                        !hints.contains("p Led") || hints.contains("p Ledger"),
                        "{hints}"
                    );
                }
            }
        }
    }
    assert!(app.requests.is_empty());
}

#[test]
fn desk_scales_the_forecast_horizon_and_handles_ohlc_navigation() {
    let mut app = example();
    let desk = snapshot(&app, 132, 38).unwrap();
    for text in [
        "WATCHLIST",
        "POSITIONS",
        "CLOSED TRADES",
        "q90",
        "q50",
        "q10",
        "+6h",
        "RISK",
        "15:34",
    ] {
        assert!(desk.contains(text), "{text}");
    }
    enter(&mut app, "tf 1h 30d");
    assert_eq!(app.key.interval.secs, 3600);
    assert_eq!(app.key.days, 30);
    assert!(snapshot(&app, 120, 32).unwrap().contains("+24h"));
    press(&mut app, KeyCode::Char('c'));
    press(&mut app, KeyCode::Char('z'));
    press(&mut app, KeyCode::Left);
    let chart = snapshot(&app, 105, 24).unwrap();
    assert!(chart.contains("OHLC") && chart.contains("Inspect") && chart.contains('◆'));
    assert!(!chart.contains("WATCHLIST") && !chart.contains("q50"));
    press(&mut app, KeyCode::Home);
    assert_eq!(app.selected_bar().unwrap().timestamp, app.bars[0].timestamp);
    press(&mut app, KeyCode::Esc);
    assert!(app.forecast_for_chart().is_some());
    press(&mut app, KeyCode::Char('f'));
    assert!(app.forecast_for_chart().is_none());
}

#[test]
fn extreme_zooms_work_on_single_and_flat_bars() {
    let mut app = example();
    app.execute("tf 1d 1d").unwrap();
    assert_eq!(app.bars.len(), 1);
    app.bars[0] = Candle {
        timestamp: app.bars[0].timestamp,
        open: 0.01,
        low: 0.01,
        high: 0.01,
        close: 0.01,
        volume: 0.0,
    };
    for fc in [true, false] {
        app.forecast_visible = fc;
        for candles in [true, false] {
            app.candles = candles;
            for zoom in [-5, 0, 3] {
                app.zoom = zoom;
                assert!(snapshot(&app, 90, 18).unwrap().contains("BTCUSDT"));
            }
        }
    }
}

#[test]
fn prompt_edits_unicode_and_keeps_shortcuts_out_of_text_input() {
    let mut app = example();
    enter(&mut app, "eth");
    assert_eq!(app.key.symbol, "ETHUSDT");
    press(&mut app, KeyCode::Char('/'));
    press(&mut app, KeyCode::Up);
    assert_eq!(app.prompt.text, "eth");
    press(&mut app, KeyCode::Down);
    assert!(app.prompt.text.is_empty());
    for c in "mkts".chars() {
        press(&mut app, KeyCode::Char(c));
    }
    press(&mut app, KeyCode::Tab);
    assert_eq!(app.prompt.text, "markets ");
    press(&mut app, KeyCode::Enter);
    assert_eq!(app.view, View::Markets);
    app.prompt.open("fc αβ");
    press(&mut app, KeyCode::Left);
    press(&mut app, KeyCode::Backspace);
    press(&mut app, KeyCode::Char('q'));
    assert_eq!(app.prompt.text, "fc qβ");
    assert!(!app.quit);
    press(&mut app, KeyCode::Esc);
    app.handle(KeyEvent::new_with_kind(
        KeyCode::Char('q'),
        KeyModifiers::NONE,
        KeyEventKind::Release,
    ));
    assert!(!app.quit);
    press(&mut app, KeyCode::Char('q'));
    assert!(app.quit);
}

#[test]
fn offline_demo_and_read_only_commands_never_queue_orders() {
    let mut app = example();
    for cmd in [
        "markets",
        "stocks nvda",
        "fc ensemble FOMC volatility",
        "alpaca",
        "backtest msft 90d",
        "desk",
        "crypto",
    ] {
        app.execute(cmd).unwrap();
    }
    assert!(app.requests.is_empty());
    let mut live = App::new(key(), View::Desk, false);
    live.requests.clear();
    for cmd in [
        "buy btc",
        "sell",
        "short eth",
        "kill",
        "close",
        "flatten",
        "order",
    ] {
        assert!(live.execute(cmd).unwrap_err().contains("Read-only"));
    }
    for c in ['b', 's', 'x', 'K'] {
        press(&mut live, KeyCode::Char(c));
    }
    assert!(live.requests.is_empty());
}

#[test]
fn commands_validate_inputs_before_issuing_requests() {
    let mut app = App::new(key(), View::Desk, false);
    app.requests.clear();
    for cmd in [
        "tf 1s",
        "tf 15m 366d",
        "days 0",
        "days 1dd",
        "symbol ../x",
        "backtest btc 7d",
        "backtest btc 90d unknown",
    ] {
        assert!(app.execute(cmd).is_err(), "{cmd}");
    }
    assert_eq!(app.key, key());
    assert!(app.requests.is_empty());
    app.execute("fc timesfm fomc volatility").unwrap();
    assert!(
        matches!(&app.requests[0],Request::Forecast(k,m,n) if *k==key() && m=="timesfm" && n=="fomc volatility")
    );
    app.execute("stocks nvda").unwrap();
    assert!(matches!(app.forecast, Load::Idle));
    assert_eq!(app.key.symbol, "NVDA");
    assert!(app.execute("backtest nvda 90d carry").is_err());
    app.execute("backtest nvda 90d ml").unwrap();
    assert_eq!(app.lab.chart.market.asset(), "equities");
    assert_eq!(app.lab.strategy, Strategy::WalkForward);
    assert_eq!(app.lab.bars(), 5000);
    assert!(app.execute("backtest nvda 90d").is_err());
}

#[test]
fn demo_commands_preview_walk_forward_and_scenario_without_network() {
    let mut app = example();
    app.execute("backtest btc 90d ml").unwrap();
    assert!(snapshot(&app, 100, 28).unwrap().contains("OUT-OF-SAMPLE"));
    app.execute("fc ensemble fomc volatility").unwrap();
    assert!(app.forecast_for_chart().unwrap().text_steering_applied);
    assert!(app.requests.is_empty());
}

#[test]
fn mismatched_or_malformed_forecasts_do_not_plot() {
    let mut app = example();
    let Load::Ready(fc) = &mut app.forecast else {
        panic!()
    };
    fc.timestamps[0] += 1;
    assert!(fc.validate(&app.key).is_err());
    assert!(app.forecast_for_chart().is_none());
    let Load::Ready(fc) = &mut app.forecast else {
        panic!()
    };
    fc.timestamps[0] -= 1;
    fc.q90[0] = fc.q10[0] - 1.0;
    assert!(fc.validate(&app.key).is_err());
    fc.q10.clear();
    assert!(fc.validate(&app.key).is_err());
}

fn bar(ts: i64, close: f64, volume: f64) -> Candle {
    Candle {
        timestamp: ts,
        open: 10.0,
        high: close.max(10.0),
        low: close.min(10.0),
        close,
        volume,
    }
}

fn feed(bars: Vec<Candle>) -> Update {
    let mut data = Snapshot::default();
    data.coins.insert(
        "BTCUSDT".into(),
        Quote {
            candles: bars,
            ..Quote::default()
        },
    );
    Update::Feed(data)
}

#[test]
fn partial_bars_replace_instead_of_duplicating_volume() {
    let mut app = App::new(
        ChartKey {
            interval: INTERVALS[0],
            ..key()
        },
        View::Desk,
        false,
    );
    app.apply(feed(vec![bar(60, 11., 5.), bar(120, 12., 10.)]));
    app.apply(feed(vec![bar(60, 11., 5.), bar(120, 13., 12.)]));
    assert_eq!(app.bars.len(), 2);
    assert_eq!(app.bars[1].volume, 12.);
    assert_eq!(app.bars[1].close, 13.);
    press(&mut app, KeyCode::Left);
    app.apply(feed(vec![bar(120, 13., 12.), bar(180, 15., 20.)]));
    assert_eq!(app.selected_bar().unwrap().timestamp, 60);
}

#[test]
fn larger_crypto_buckets_require_the_open_and_no_missing_bars() {
    let mut app = App::new(key(), View::Desk, false);
    app.apply(feed(vec![bar(60, 11., 5.), bar(120, 12., 10.)]));
    assert!(app.bars.is_empty());
    app.apply(feed(vec![bar(900, 15., 20.), bar(1020, 14., 10.)]));
    assert!(app.bars.is_empty());
    app.apply(feed(vec![bar(900, 15., 20.), bar(960, 9., 10.)]));
    app.apply(feed(vec![bar(900, 15., 20.), bar(960, 8., 13.)]));
    assert_eq!(app.bars.len(), 1);
    let b = app.bars[0];
    assert_eq!(
        (b.open, b.high, b.low, b.close, b.volume),
        (10., 15., 8., 8., 33.)
    );
}

#[test]
fn a_short_closed_stream_bucket_cannot_replace_a_complete_history_bar() {
    let mut app = App::new(key(), View::Desk, false);
    app.apply(Update::History(Ok(History {
        symbol: "BTCUSDT".into(),
        timeframe: "15m".into(),
        latest_indicators: Indicators::default(),
        candles: vec![bar(900, 22., 140.)],
    })));
    app.apply(feed(vec![
        bar(900, 15., 20.),
        bar(960, 9., 10.),
        bar(1800, 30., 1.),
    ]));
    assert_eq!(app.bars.len(), 2);
    assert_eq!(app.bars[0].close, 22.);
    assert_eq!(app.bars[0].volume, 140.);
    assert_eq!(app.bars[1].timestamp, 1800);
}

#[test]
fn stock_chart_does_not_rebucket_intraday_bars_or_accept_previous_market() {
    let mut app = App::new(key(), View::Desk, false);
    app.execute("stocks").unwrap();
    app.apply(feed(vec![bar(900, 15., 20.)]));
    assert!(app.feed.is_none());
    let mut stock = Snapshot {
        market_type: Market::Stocks,
        ..Snapshot::default()
    };
    stock.coins.insert(
        "AAPL".into(),
        Quote {
            candles: vec![bar(900, 14., 20.)],
            ..Quote::default()
        },
    );
    app.apply(Update::Feed(stock));
    assert!(app.bars.is_empty());
    assert!(app.quote().is_some());
}

#[test]
fn reconnect_keeps_last_snapshot_labelled_stale_and_recovers() {
    let mut app = App::new(key(), View::Desk, false);
    app.apply(feed(vec![]));
    app.apply(Update::Disconnected("test".into()));
    let stale = snapshot(&app, 100, 24).unwrap();
    assert!(stale.contains("STALE DATA") && stale.contains("OFFLINE"));
    app.apply(feed(vec![]));
    assert!(!snapshot(&app, 100, 24).unwrap().contains("OFFLINE"));
}

#[test]
fn broker_positions_and_order_statuses_are_separate_from_local_ledger() {
    let mut app = App::new(key(), View::Alpaca, false);
    let reply = serde_json::json!({
        "mode":"live","connected":true,
        "account":{"equity":20000,"cash":12500,"day_pnl":15.5,"buying_power":10000,"trading_blocked":false},
        "positions":[{"symbol":"AAPL","side":"LONG","qty":2.5,"avg_entry_price":99,"current_price":100,"unrealized_pl":2.5}],
        "open_orders":[{"symbol":"MSFT","side":"BUY","qty":2,"order_type":"limit","limit_price":55,"status":"accepted"}],
    });
    app.apply(Update::Alpaca(Ok(serde_json::from_value(reply).unwrap())));
    let rendered = snapshot(&app, 120, 32).unwrap();
    for value in ["LIVE", "read only", "AAPL", "MSFT", "accepted", "20,000.00"] {
        assert!(rendered.contains(value), "{value}");
    }
    assert!(!rendered.contains("LOCAL SIM"));
}

#[test]
fn compact_desk_keeps_risk_and_can_scroll_beyond_the_trade_preview() {
    let mut app = example();
    let compact = snapshot(&app, 80, 24).unwrap();
    for section in ["WATCHLIST", "RISK", "POSITIONS", "CLOSED TRADES"] {
        assert!(compact.contains(section));
    }
    app.execute("stocks").unwrap();
    let ledger = app.feed.as_mut().unwrap();
    for i in 1..50 {
        ledger.trades.push(Trade {
            symbol: format!("TEST{i}"),
            side: "LONG".into(),
            time: "09:30:34".into(),
            pnl: 2.,
            size: 1.,
            entry_price: 100.,
            exit_price: 102.,
            fees: 0.,
            reason: "TEST".into(),
            ..Trade::default()
        });
    }
    press(&mut app, KeyCode::Char('p'));
    let short = snapshot(&app, 80, 24).unwrap();
    assert!(short.contains("Stop 201.60"));
    assert!(short.contains("TAKE_PROFIT"));
    assert!(!short.contains("TEST49"));
    press(&mut app, KeyCode::End);
    let end = snapshot(&app, 100, 24).unwrap();
    assert!(end.contains("TEST49") && end.contains("09:30"));
    press(&mut app, KeyCode::Esc);
    assert_eq!(app.scroll, 0);
    assert!(app.overlay.is_none());
}

#[test]
fn reloading_history_keeps_the_inspected_bar_anchored() {
    let mut app = App::new(key(), View::Desk, false);
    let history = |n| {
        Update::History(Ok(History {
            symbol: "BTCUSDT".into(),
            timeframe: "15m".into(),
            latest_indicators: Indicators::default(),
            candles: (1..=n).map(|i| bar(i * 900, 11., 5.)).collect(),
        }))
    };
    app.apply(history(4));
    press(&mut app, KeyCode::Left);
    assert_eq!(app.selected_bar().unwrap().timestamp, 2700);
    press(&mut app, KeyCode::Char('r'));
    app.apply(history(6));
    assert_eq!(app.selected_bar().unwrap().timestamp, 2700);
    assert_eq!(app.indicator_time, Some(5400));
}

#[test]
fn cli_lookback_targets_the_requested_view_with_its_own_limits() {
    use clap::Parser;
    let launch = |view, days| {
        crate::Args::parse_from(["qv", "--demo", "--view", view, "--days", days]).initial_app()
    };
    let chart = launch("desk", "14").unwrap();
    assert_eq!((chart.key.days, chart.lab.chart.days), (14, 90));
    assert!(launch("desk", "366").is_err());
    let lab = launch("backtest", "730").unwrap();
    assert_eq!((lab.key.days, lab.lab.chart.days), (7, 730));
    assert!(snapshot(&lab, 80, 24).unwrap().contains("730d requested"));
    assert!(launch("backtest", "29").is_err());
    assert!(launch("backtest", "2001").is_err());
}

#[test]
fn backtest_period_commands_control_the_request_and_keep_the_desk_lookback() {
    let mut app = App::new(key(), View::Backtest, false);
    app.requests.clear();
    app.execute("tf 1h 30d").unwrap();
    assert_eq!(
        (app.lab.chart.interval.name, app.lab.chart.days),
        ("1h", 30)
    );
    assert_eq!(app.lab.bars(), 720);
    assert!(app.execute("tf 1d 7d").is_err());
    assert_eq!(app.lab.chart.interval.name, "1h");
    app.execute("days 730").unwrap();
    assert_eq!(app.key.days, 7);
    press(&mut app, KeyCode::Enter);
    assert!(matches!(app.requests.as_slice(), [Request::Backtest(spec)]
        if spec.chart.days == 730 && spec.chart.interval.name == "1h"));
    assert!(app.execute("days 90").is_err());
    assert_eq!(app.lab.chart.days, 730);
    app.apply(Update::Backtest(Ok(Report::default())));
    app.execute("days 365").unwrap();
    assert!(matches!(app.report, Load::Idle));
    app.execute("desk").unwrap();
    assert_eq!((app.key.interval.name, app.key.days), ("1h", 7));
}

#[test]
fn changing_interval_preserves_the_symbol_chosen_by_backtest_command() {
    let mut app = example();
    app.execute("backtest eth 180d adaptive").unwrap();
    press(&mut app, KeyCode::Char('t'));
    assert_eq!(app.lab.chart.symbol, "ETHUSDT");
    assert_eq!(app.lab.chart.interval.name, "1h");
    assert_eq!(app.lab.chart.days, 180);
    assert!(matches!(app.report, Load::Idle));
}

#[test]
fn compact_screens_preserve_prices_and_market_direction() {
    let mut app = example();
    app.execute("ledger").unwrap();
    let ledger = snapshot(&app, 64, 18).unwrap();
    for token in ["EXIT", "50,100.50", "50,100.00", "+0.35", "Qty 1"] {
        assert!(ledger.contains(token), "{token}\n{ledger}");
    }
    press(&mut app, KeyCode::Esc);
    press(&mut app, KeyCode::Left);
    let offset = app.bars.len() - 2;
    app.bars[offset] = Candle {
        open: 50100.12,
        high: 50200.23,
        low: 50050.34,
        close: 50150.45,
        ..app.bars[offset]
    };
    let inspect = snapshot(&app, 80, 24).unwrap();
    for token in [
        "O 50,100.12",
        "H 50,200.23",
        "L 50,050.34",
        "C 50,150.45",
        "1 bar ago",
    ] {
        assert!(inspect.contains(token), "{token}\n{inspect}");
    }
    app.execute("markets").unwrap();
    app.feed
        .as_mut()
        .unwrap()
        .coins
        .get_mut("BTCUSDT")
        .unwrap()
        .indicators
        .regime = "trending_down".into();
    let markets = snapshot(&app, 64, 18).unwrap();
    assert!(markets.contains("TRENDING DOWN"), "{markets}");
}

#[test]
fn old_quotes_cannot_display_a_current_market_signal() {
    let mut app = App::new(key(), View::Markets, false);
    let Update::Feed(mut data) = feed(vec![bar(60, 11., 1.)]) else {
        unreachable!()
    };
    let quote = data.coins.get_mut("BTCUSDT").unwrap();
    quote.price = 11.;
    quote.signal_direction = "BUY".into();
    app.apply(Update::Feed(data));
    let frame = snapshot(&app, 80, 24).unwrap();
    assert!(frame.contains("OLD") && !frame.contains("BUY"), "{frame}");
    app.execute("desk").unwrap();
    let frame = snapshot(&app, 80, 24).unwrap();
    assert!(
        frame.contains("OLD · 1m feed") && !frame.contains("BUY"),
        "{frame}"
    );
}

#[test]
fn stalled_and_disconnected_feeds_hide_signals_until_the_next_snapshot() {
    use std::time::{Duration, Instant};
    let mut app = App::new(key(), View::Desk, false);
    let fresh = || {
        let now = time::OffsetDateTime::now_utc().unix_timestamp();
        let Update::Feed(mut data) = feed(vec![bar(now, 11., 1.)]) else {
            unreachable!()
        };
        let quote = data.coins.get_mut("BTCUSDT").unwrap();
        quote.price = 11.;
        quote.signal_direction = "SELL".into();
        quote.signal_confidence = 0.95;
        Update::Feed(data)
    };
    app.apply(fresh());
    assert!(snapshot(&app, 80, 24).unwrap().contains("SELL 95%"));
    app.last_snapshot = Some(Instant::now() - Duration::from_secs(6));
    for status in ["STALE", "OFFLINE"] {
        if status == "OFFLINE" {
            app.apply(Update::Disconnected("test".into()));
        }
        for view in ["desk", "markets"] {
            app.execute(view).unwrap();
            let frame = snapshot(&app, 80, 24).unwrap();
            assert!(
                frame.contains(status) && frame.contains("OLD") && !frame.contains("SELL"),
                "{frame}"
            );
        }
    }
    app.apply(fresh());
    assert!(snapshot(&app, 80, 24).unwrap().contains("SELL"));
    app.execute("desk").unwrap();
    assert!(snapshot(&app, 80, 24).unwrap().contains("SELL 95%"));
}

#[test]
fn overlapping_preloads_keep_the_latest_update_per_minute() {
    let mut quote = Quote {
        candles: vec![
            bar(60, 11., 1.),
            bar(120, 12., 2.),
            bar(60, 13., 3.),
            bar(120, 14., 4.),
        ],
        ..Quote::default()
    };
    quote.normalize_candles();
    assert_eq!(quote.candles.len(), 2);
    assert_eq!(
        (quote.candles[0].timestamp, quote.candles[0].close),
        (60, 13.)
    );
    assert_eq!(
        (quote.candles[1].timestamp, quote.candles[1].volume),
        (120, 4.)
    );
}

#[test]
fn an_older_partial_aggregate_cannot_erase_newer_history() {
    let mut app = App::new(key(), View::Desk, false);
    app.apply(feed(vec![bar(900, 13., 8.), bar(960, 14., 2.)]));
    app.apply(Update::History(Ok(History {
        symbol: "BTCUSDT".into(),
        timeframe: "15m".into(),
        latest_indicators: Indicators::default(),
        candles: vec![bar(900, 22., 140.)],
    })));
    assert_eq!((app.bars[0].close, app.bars[0].volume), (22., 140.));
    app.apply(feed(vec![bar(900, 13., 8.), bar(960, 23., 133.)]));
    assert_eq!((app.bars[0].close, app.bars[0].volume), (23., 141.));
}

#[test]
fn history_and_stream_merge_without_reverting_a_newer_minute() {
    let mut app = App::new(
        ChartKey {
            interval: INTERVALS[0],
            ..key()
        },
        View::Desk,
        false,
    );
    app.apply(feed(vec![bar(120, 12., 1.)]));
    app.apply(Update::History(Ok(History {
        symbol: "BTCUSDT".into(),
        timeframe: "1m".into(),
        latest_indicators: Indicators {
            rsi_14: 51.,
            ..Indicators::default()
        },
        candles: vec![bar(60, 11., 5.), bar(120, 17., 10.)],
    })));
    assert_eq!((app.bars[1].close, app.indicators.rsi_14), (17., 51.));
    app.apply(feed(vec![bar(120, 12., 1.), bar(180, 18., 1.)]));
    assert_eq!(app.bars.len(), 3);
    assert_eq!((app.bars[1].close, app.bars[2].close), (17., 18.));
    app.apply(feed(vec![bar(180, 20., 2.)]));
    assert_eq!(app.bars[2].close, 20.);
}

#[test]
fn initial_gap_backfill_is_independent_of_arrival_order_and_does_not_loop() {
    let history = || {
        Update::History(Ok(History {
            symbol: "BTCUSDT".into(),
            timeframe: "1m".into(),
            latest_indicators: Indicators::default(),
            candles: vec![bar(60, 11., 5.)],
        }))
    };
    for feed_first in [true, false] {
        let mut app = App::new(
            ChartKey {
                interval: INTERVALS[0],
                ..key()
            },
            View::Desk,
            false,
        );
        app.requests.clear();
        let mut messages = [history(), feed(vec![bar(180, 15., 7.)])];
        if feed_first {
            messages.reverse();
        }
        for message in messages {
            app.apply(message);
        }
        assert!(matches!(
            app.requests.as_slice(),
            [Request::History(_, true)]
        ));
        app.apply(history());
        app.apply(feed(vec![bar(180, 16., 8.)]));
        assert!(!app.loading_history);
        assert_eq!(app.requests.len(), 1);
        assert_eq!(app.bars.last().unwrap().close, 16.);
        app.apply(feed(vec![bar(300, 19., 3.)]));
        assert_eq!(app.requests.len(), 2);
    }
}

#[test]
fn returning_to_desk_merges_latest_feed_and_backfills_a_gap_once() {
    let mut app = App::new(
        ChartKey {
            interval: INTERVALS[0],
            ..key()
        },
        View::Desk,
        false,
    );
    app.apply(Update::History(Ok(History {
        symbol: "BTCUSDT".into(),
        timeframe: "1m".into(),
        latest_indicators: Indicators::default(),
        candles: vec![bar(60, 11., 5.), bar(120, 12., 10.)],
    })));
    app.requests.clear();
    press(&mut app, KeyCode::Left);
    app.execute("markets").unwrap();
    app.apply(feed(vec![bar(240, 14., 3.)]));
    press(&mut app, KeyCode::Enter);
    assert_eq!(app.bars.last().unwrap().timestamp, 240);
    assert_eq!(app.selected_bar().unwrap().timestamp, 60);
    assert!(matches!(
        app.requests.as_slice(),
        [Request::History(_, true)]
    ));
    app.apply(feed(vec![bar(240, 15., 4.)]));
    app.apply(Update::History(Ok(History {
        symbol: "BTCUSDT".into(),
        timeframe: "1m".into(),
        latest_indicators: Indicators::default(),
        candles: vec![
            bar(60, 11., 5.),
            bar(120, 12., 10.),
            bar(180, 13., 2.),
            bar(240, 14., 3.),
        ],
    })));
    app.apply(feed(vec![bar(240, 15., 4.)]));
    assert_eq!(app.bars.len(), 4);
    assert_eq!(app.bars.last().unwrap().close, 15.);
    assert_eq!(app.selected_bar().unwrap().timestamp, 60);
    assert_eq!(app.requests.len(), 1);
}

#[test]
fn ema_seeds_from_the_mean_and_restarts_only_after_a_crypto_gap() {
    let mut bars: Vec<_> = (1..=22).map(|i| bar(i * 900, i as f64, 1.)).collect();
    bars.push(bar(24 * 900, 40., 1.));
    let series: Vec<_> = chart_emas(&key(), &bars).collect();
    assert_eq!(series[7], [None, None]);
    assert_eq!(series[8], [Some(5.), None]);
    assert_eq!(series[20], [Some(17.), Some(11.)]);
    assert_eq!(series[21], [Some(18.), Some(12.)]);
    assert_eq!(series[22], [None, None]);
    let stock = ChartKey {
        market: Market::Stocks,
        symbol: "AAPL".into(),
        ..key()
    };
    let next = chart_emas(&stock, &bars).last().unwrap();
    assert!((next[0].unwrap() - 22.4).abs() < 1e-10);
    assert!((next[1].unwrap() - (12. + 28. / 11.)).abs() < 1e-10);
}

#[test]
fn chart_emas_are_independent_of_partial_updates_and_zoom() {
    let chart = ChartKey {
        interval: INTERVALS[0],
        ..key()
    };
    let mut app = App::new(chart.clone(), View::Desk, false);
    let prefix: Vec<_> = (1..=100).map(|i| bar(i * 60, i as f64, 1.)).collect();
    app.apply(feed(prefix));
    for i in 1..=20 {
        app.apply(feed(vec![bar(6000, 80. + i as f64, i as f64)]));
    }
    assert_eq!(app.bars.len(), 100);
    assert_eq!(
        chart_emas(&chart, &app.bars).last(),
        Some([Some(96.), Some(90.)])
    );
    app.requests.clear();
    press(&mut app, KeyCode::Char('e'));
    for zoom in [-5, 0, 3] {
        app.zoom = zoom;
        let frame = snapshot(&app, 80, 18).unwrap();
        assert!(
            frame.contains("EMA 9 96.00") && frame.contains("EMA 21 90.00"),
            "{frame}"
        );
    }
    press(&mut app, KeyCode::Left);
    let inspect = snapshot(&app, 80, 24).unwrap();
    assert!(inspect.contains("EMA 9 95.00") && inspect.contains("EMA 21 89.00"));
    app.execute("ema off").unwrap();
    assert!(!snapshot(&app, 80, 24).unwrap().contains("EMA 9"));
    assert!(app.requests.is_empty());
}

#[test]
fn chart_emas_share_space_with_forecasts_and_short_history() {
    let mut app = example();
    enter(&mut app, "ema on");
    press(&mut app, KeyCode::Char('c'));
    for (width, height) in [(64, 18), (80, 18), (80, 22), (120, 32)] {
        let frame = snapshot(&app, width, height).unwrap();
        assert!(frame.contains("EMA 9 ") && frame.contains("q50") && frame.contains("VOL "));
        assert!(frame.lines().all(|l| l.width() <= width as usize));
    }
    app.execute("tf 1d 1d").unwrap();
    let single = snapshot(&app, 80, 18).unwrap();
    assert!(single.contains("EMA 9 —") && single.contains("EMA 21 —"));
    assert!(app.requests.is_empty());
}

#[test]
fn auto_fib_vwap_bollinger_and_oscillators_render_cleanly() {
    let mut app = example();
    // Auto-Fib + Golden Pocket math check
    let levels = chart_fib_levels(&app.bars);
    assert_eq!(levels.len(), FIB_RATIOS.len());
    assert!(levels.iter().filter(|l| l.is_golden).count() == 2);
    // Toggle Auto-Fib, VWAP+BB+VP overlays, and cycle all oscillators
    press(&mut app, KeyCode::Char('i'));
    assert!(app.fib);
    let with_fib = snapshot(&app, 132, 38).unwrap();
    assert!(with_fib.contains("FIB GP") && with_fib.contains("0.618 GP"));

    press(&mut app, KeyCode::Char('v'));
    assert!(app.vwap);
    press(&mut app, KeyCode::Char('v'));
    assert!(app.bb);
    press(&mut app, KeyCode::Char('v'));
    assert!(app.vp);
    let with_overlays = snapshot(&app, 132, 38).unwrap();
    assert!(with_overlays.contains("VWAP") && with_overlays.contains("BB "));
    assert!(with_overlays.contains("POC"));

    for expected in ["RSI(14)", "MACD", "SQZ", "VOL"] {
        press(&mut app, KeyCode::Char('o'));
        let frame = snapshot(&app, 120, 32).unwrap();
        assert!(frame.contains(expected), "missing {expected}\n{frame}");
    }
    assert!(app.requests.is_empty());
}

#[test]
fn multi_chart_grid_and_themes_switch_cleanly() {
    let mut app = example();
    assert_eq!(app.theme, ThemeKind::Noir);
    press(&mut app, KeyCode::Char('w'));
    assert_eq!(app.theme, ThemeKind::Slate);
    press(&mut app, KeyCode::Char('w'));
    assert_eq!(app.theme, ThemeKind::Amber);
    enter(&mut app, "theme noir");
    assert_eq!(app.theme, ThemeKind::Noir);

    press(&mut app, KeyCode::Char('g'));
    assert!(app.grid_mode);
    let grid = snapshot(&app, 132, 38).unwrap();
    for token in ["BTCUSDT · MATRIX", "ETHUSDT · MATRIX", "SOLUSDT · MATRIX"] {
        assert!(grid.contains(token), "missing {token}\n{grid}");
    }
    press(&mut app, KeyCode::Esc);
    assert!(!app.grid_mode);
}

#[test]
fn depth_and_gpu_views_render_l2_orderbook_tape_and_vram() {
    let mut app = example();
    enter(&mut app, "depth");
    assert_eq!(app.view, View::Depth);
    let depth_frame = snapshot(&app, 132, 38).unwrap();
    for token in ["ORDERBOOK L2", "LIVE TRADE TAPE", "OFI", "SPREAD", "MID"] {
        assert!(
            depth_frame.contains(token),
            "missing {token}\n{depth_frame}"
        );
    }

    enter(&mut app, "gpu");
    assert_eq!(app.view, View::Gpu);
    let gpu_frame = snapshot(&app, 132, 38).unwrap();
    for token in [
        "HARDWARE & VRAM",
        "FOUNDATION MODELS",
        "Chronos-3",
        "TimesFM 3.0",
        "RESIDENT ON GPU",
        "2,197",
    ] {
        assert!(gpu_frame.contains(token), "missing {token}\n{gpu_frame}");
    }
}

#[test]
fn portfolio_backtest_renders_attribution_and_rank_ic() {
    let mut app = example();
    app.execute("portfolio 90d").unwrap();
    assert_eq!(app.view, View::Backtest);
    assert_eq!(app.lab.strategy, Strategy::PortfolioFactor);
    let factor_frame = snapshot(&app, 132, 38).unwrap();
    assert!(factor_frame.contains("PORTFOLIO") && factor_frame.contains("PNL ATTRIBUTION"));
    assert!(
        factor_frame.contains("1.640 (93% > 0)"),
        "missing the Sharpe confidence\n{factor_frame}"
    );

    app.execute("portfolio 90d ml").unwrap();
    assert_eq!(app.lab.strategy, Strategy::PortfolioMl);
    let ml_frame = snapshot(&app, 132, 38).unwrap();
    assert!(ml_frame.contains("Rank IC") && ml_frame.contains("Maker / Taker"));
    assert!(ml_frame.contains("PNL ATTRIBUTION"));
}

#[test]
fn price_and_rsi_alerts_trigger_with_bell_and_overlay() {
    let mut app = App::new(key(), View::Desk, false);
    app.requests.clear();
    app.execute("alert btc > 50000").unwrap();
    app.execute("alert rsi < 40").unwrap();
    assert_eq!(app.alerts.len(), 2);

    let mut snap = Snapshot::default();
    snap.coins.insert(
        "BTCUSDT".into(),
        Quote {
            price: 51_250.0,
            indicators: Indicators {
                initialized: true,
                rsi_14: 35.0,
                ..Indicators::default()
            },
            ..Quote::default()
        },
    );
    app.apply(Update::Feed(snap));
    assert!(app.take_bell());
    assert!(!app.take_bell());
    assert!(app.alerts.iter().all(|a| a.triggered));
    assert!(app.notice.contains("ALERT"));

    press(&mut app, KeyCode::Char('A'));
    let overlay = snapshot(&app, 100, 28).unwrap();
    assert!(overlay.contains("PRICE & RSI ALERTS") && overlay.contains("TRIGGERED"));
    press(&mut app, KeyCode::Esc);

    app.execute("alert reset").unwrap();
    assert!(app.alerts.iter().all(|a| !a.triggered));
    app.execute("alert clear").unwrap();
    assert!(app.alerts.is_empty());
}

#[test]
fn opt_in_trade_mode_requires_two_step_confirmation() {
    let mut app = App::new(key(), View::Desk, false).with_trade(true);
    app.requests.clear();
    // Pressing 'b' opens confirmation modal, never queues Request::Trade immediately.
    press(&mut app, KeyCode::Char('b'));
    assert!(matches!(
        app.overlay,
        Some(crate::app::Overlay::ConfirmTrade(TradeAction::Open {
            side: "LONG",
            ..
        }))
    ));
    assert!(app.requests.is_empty());
    let modal = snapshot(&app, 120, 32).unwrap();
    assert!(modal.contains("CONFIRM EXECUTION") && modal.contains("SUBMIT LONG MARKET ORDER"));
    assert!(modal.contains("ARMED·TRADE"));

    // Cancelling with 'n' discards without sending any request.
    press(&mut app, KeyCode::Char('n'));
    assert!(app.overlay.is_none());
    assert!(app.requests.is_empty());

    // Confirming with 'y' queues Request::Trade.
    app.execute("short eth").unwrap();
    assert!(app.requests.is_empty());
    press(&mut app, KeyCode::Char('y'));
    assert!(matches!(
        app.requests.as_slice(),
        [Request::Trade(TradeAction::Open {
            symbol,
            side: "SHORT",
            ..
        })] if symbol == "ETHUSDT"
    ));
}

#[test]
fn paper_monitor_scales_and_only_confirms_local_changes() {
    let mut demo = example();
    enter(&mut demo, "auto");
    assert_eq!(demo.view, View::Automation);
    for (width, height) in [(64, 18), (80, 24), (100, 24), (124, 32), (170, 44)] {
        let frame = snapshot(&demo, width, height).unwrap();
        for token in [
            "LOCAL SIM",
            "ADAPTIVE",
            "00:23",
            "LAST CHECK",
            "DECISION HISTORY",
            "RSI",
        ] {
            assert!(frame.contains(token), "{token}\n{frame}");
        }
        if width >= 80 {
            assert!(frame.contains("PASS") && frame.contains("WAIT"));
        }
    }
    assert!(demo.execute("auto on").is_err() && demo.requests.is_empty());
    let mut app = App::new(key(), View::Automation, false);
    app.requests.clear();
    app.apply(Update::Feed(demo.feed.take().unwrap()));
    for request in [
        "auto off",
        "auto on",
        "auto tf 5m",
        "auto risk 0.3",
        "auto filter trend",
    ] {
        assert!(app.execute(request).unwrap_err().contains("Read-only"));
    }
    app.trade_enabled = true;
    app.alpaca_paper = true;
    assert!(app.execute("auto tf 5m").is_err());
    press(&mut app, KeyCode::Char(' '));
    let modal = snapshot(&app, 100, 26).unwrap();
    assert!(modal.contains("LOCAL SIM") && modal.contains("PAUSE AUTOMATIC ENTRIES"));
    press(&mut app, KeyCode::Esc);
    assert!(app.requests.is_empty());
    enter(&mut app, "auto off");
    press(&mut app, KeyCode::Enter);
    assert!(matches!(
        app.requests.pop(),
        Some(Request::Trade(TradeAction::Automation {
            market: Market::Crypto,
            change: PaperChange::Entries(false)
        }))
    ));
    app.feed.as_mut().unwrap().auto_trade_enabled = false;
    for request in [
        "auto risk 0",
        "auto risk NaN",
        "auto risk 1.1",
        "auto risk 0.001",
        "auto tf 7m",
        "auto filter invalid",
    ] {
        assert!(app.execute(request).is_err());
    }
    app.execute("auto risk 0.25").unwrap();
    press(&mut app, KeyCode::Char('y'));
    assert!(matches!(
        app.requests.pop(),
        Some(Request::Trade(TradeAction::Automation {
            market: Market::Crypto,
            change: PaperChange::RiskBps(25)
        }))
    ));
    app.apply(Update::Disconnected("fixture".into()));
    assert!(app.execute("auto on").is_err());
    let frame = snapshot(&app, 120, 30).unwrap();
    assert!(frame.contains("OFFLINE") && !frame.contains("00:23"));
}

#[test]
fn delta_feed_keeps_history_replaces_partial_and_resets_on_reconnect() {
    let mut app = example();
    let original = app.quote().unwrap().candles.len();
    let latest = app.quote().unwrap().candles.last().unwrap().timestamp;
    let mut change = Snapshot {
        delta: true,
        keep_trades: true,
        keep_decisions: true,
        removed_symbols: vec!["ETHUSDT".into()],
        ..Snapshot::default()
    };
    change.coins.insert(
        "BTCUSDT".into(),
        Quote {
            candles: vec![bar(latest, 14., 8.), bar(latest + 60, 15., 2.)],
            candles_delta: true,
            ..Quote::default()
        },
    );
    app.apply(Update::Feed(change));
    let q = app.quote().unwrap();
    assert_eq!(q.candles.len(), original + 1);
    assert_eq!(q.candles[original - 1].close, 14.);
    let s = app.feed.as_ref().unwrap();
    assert_eq!(s.trades.len(), 1);
    assert_eq!(s.decisions.len(), 3);
    assert!(!s.coins.contains_key("ETHUSDT") && s.coins.contains_key("SOLUSDT"));
    app.apply(Update::Feed(Snapshot {
        delta: true,
        ..Snapshot::default()
    }));
    assert_eq!(app.quote().unwrap().candles.len(), original + 1);
    assert!(app.feed.as_ref().unwrap().trades.is_empty());
    app.apply(Update::Disconnected("test".into()));
    app.apply(feed(vec![bar(900, 19., 1.)]));
    assert_eq!(app.quote().unwrap().candles.len(), 1);
    assert_eq!(app.feed.as_ref().unwrap().coins.len(), 1);
}

#[test]
fn ledger_shows_entry_origin_and_distinct_times() {
    let mut app = example();
    app.execute("ledger").unwrap();
    let frame = snapshot(&app, 120, 32).unwrap();
    for token in [
        "AUTO",
        "15:10:00",
        "15:34:00",
        "24 bars",
        "Range reversal",
        "TAKE_PROFIT",
    ] {
        assert!(frame.contains(token), "{token}\n{frame}");
    }
}

#[test]
fn markets_sorting_and_mouse_navigation_work() {
    use crossterm::event::{MouseButton, MouseEvent, MouseEventKind};
    use ratatui::layout::Rect;

    let mut app = example();
    enter(&mut app, "markets");
    assert_eq!(app.market_sort, MarketSort::Symbol);
    press(&mut app, KeyCode::Char('o'));
    assert_eq!(app.market_sort, MarketSort::ChangeDesc);
    let ordered = app.sorted_market_symbols();
    // In demo CRYPTO, ETH (+0.84%) > SOL (-0.72%) > BTC (-1.32%)
    assert_eq!(ordered[0], "ETHUSDT");
    let frame = snapshot(&app, 132, 38).unwrap();
    assert!(frame.contains("MARKETS · SORT CHG%") && frame.contains("TREND"));

    // Mouse click on header tab 3 (Depth) at width 132: brand=14, Desk=10, Markets=13 => Depth starts at 37
    let area = Rect::new(0, 0, 132, 38);
    app.handle_mouse(
        MouseEvent {
            kind: MouseEventKind::Down(MouseButton::Left),
            column: 39,
            row: 0,
            modifiers: KeyModifiers::NONE,
        },
        area,
    );
    assert_eq!(app.view, View::Depth);

    // Switch back to Desk and scroll wheel to zoom
    app.execute("desk").unwrap();
    app.handle_mouse(
        MouseEvent {
            kind: MouseEventKind::ScrollUp,
            column: 50,
            row: 15,
            modifiers: KeyModifiers::NONE,
        },
        area,
    );
    assert_eq!(app.zoom, 1);
}

#[test]
fn alpaca_orders_show_and_carry_an_explicit_dollar_size() {
    let mut app = App::new(key(), View::Desk, false);
    app.requests.clear();
    assert!(app.execute("size 500").unwrap_err().contains("Read-only"));
    app.trade_enabled = true;

    enter(&mut app, "buy");
    assert!(
        snapshot(&app, 100, 26)
            .unwrap()
            .contains("LOCAL SIMULATOR · sized by risk")
    );
    press(&mut app, KeyCode::Enter);
    assert!(matches!(
        app.requests.pop(),
        Some(Request::Trade(TradeAction::Open {
            alpaca_usd: None,
            ..
        }))
    ));

    app.execute("exec alpaca").unwrap();
    for bad in ["size 9", "size 50001", "size 12.5", "size -40", "size abc"] {
        assert!(app.execute(bad).is_err(), "{bad}");
    }
    app.execute("size $750").unwrap();
    press(&mut app, KeyCode::Char('b'));
    assert!(
        snapshot(&app, 100, 26)
            .unwrap()
            .contains("ALPACA PAPER · $750")
    );
    press(&mut app, KeyCode::Char('y'));
    assert!(matches!(
        app.requests.pop(),
        Some(Request::Trade(TradeAction::Open {
            alpaca_usd: Some(750),
            side: "LONG",
            ..
        }))
    ));
}
