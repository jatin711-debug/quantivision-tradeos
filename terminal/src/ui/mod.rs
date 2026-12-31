mod chart;
mod desk;
mod views;

use ratatui::{
    Frame,
    layout::{Margin, Rect},
    style::{Color, Style, Stylize},
    symbols::merge::MergeStrategy,
    text::{Line, Span},
    widgets::{Block, Clear, Paragraph},
};
use time::OffsetDateTime;
use unicode_width::UnicodeWidthStr;

use crate::{
    app::{App, Load, Overlay, View},
    model::*,
};

const BLACK: Color = Color::Rgb(9, 12, 16);
const STRIP: Color = Color::Rgb(22, 28, 35);
const RULE: Color = Color::Rgb(69, 80, 92);
const GRID: Color = Color::Rgb(43, 52, 63);
const SUB: Color = Color::Rgb(151, 166, 181);
const TEXT: Color = Color::Rgb(214, 222, 229);
const WHITE: Color = Color::Rgb(243, 246, 249);
const GREEN: Color = Color::Rgb(69, 214, 164);
const RED: Color = Color::Rgb(255, 110, 123);
const GOLD: Color = Color::Rgb(250, 192, 92);

fn sign(n: f64) -> Color {
    if n > 0.0 {
        GREEN
    } else if n < 0.0 {
        RED
    } else {
        TEXT
    }
}

fn num(n: f64, decimals: usize) -> String {
    let mut digits = format!("{:.*}", decimals, n.abs());
    let mut i = digits.find('.').unwrap_or(digits.len());
    while i > 3 {
        i -= 3;
        digits.insert(i, ',');
    }
    if n < 0.0 {
        digits.insert(0, '-');
    }
    digits
}

fn px(n: f64) -> String {
    if n <= 0.0 {
        return "—".into();
    }
    num(
        n,
        if n < 1.0 {
            6
        } else if n < 10.0 {
            4
        } else {
            2
        },
    )
}

fn compact(n: f64) -> String {
    if n >= 10000.0 { num(n, 0) } else { px(n) }
}

fn qty(n: f64) -> String {
    format!("{n:.6}")
        .trim_end_matches('0')
        .trim_end_matches('.')
        .to_string()
}

fn stamp(ts: i64, date: bool) -> String {
    let Ok(d) = OffsetDateTime::from_unix_timestamp(ts) else {
        return "—".into();
    };
    if date {
        format!("{:02}-{:02}", d.month() as u8, d.day())
    } else {
        format!("{:02}:{:02}", d.hour(), d.minute())
    }
}

fn feed_is_stale(app: &App) -> bool {
    !app.demo
        && (app.feed_error.is_some()
            || app
                .last_snapshot
                .is_some_and(|last| last.elapsed().as_secs() > 4))
}

fn quote_is_old(app: &App, quote: &Quote) -> bool {
    feed_is_stale(app)
        || (!app.demo
            && quote.candles.last().is_none_or(|last| {
                OffsetDateTime::now_utc()
                    .unix_timestamp()
                    .saturating_sub(last.timestamp)
                    > 2 * app.key.market.native_interval().secs
            }))
}

fn line<'a>(f: &mut Frame, a: Rect, row: u16, content: impl Into<Line<'a>>) {
    if row < a.height && a.width > 0 {
        f.buffer_mut()
            .set_line(a.x, a.y + row, &content.into(), a.width);
    }
}

fn right(f: &mut Frame, a: Rect, row: u16, s: &str, style: impl Into<Style>) {
    if row >= a.height {
        return;
    }
    let width = UnicodeWidthStr::width(s).min(a.width as usize);
    f.buffer_mut()
        .set_stringn(a.right() - width as u16, a.y + row, s, width, style);
}

fn pair(f: &mut Frame, a: Rect, row: u16, label: &str, value: &str, color: Color) {
    let w = a.width.saturating_sub(value.width() as u16 + 1);
    line(f, Rect { width: w, ..a }, row, label.fg(SUB));
    right(f, a, row, value, color);
}

fn panel(f: &mut Frame, a: Rect, title: &str) -> Rect {
    let block = Block::bordered()
        .merge_borders(MergeStrategy::Exact)
        .border_style(RULE)
        .title(format!(" {title} ").fg(WHITE).bold());
    let inner = block.inner(a);
    f.render_widget(block, a);
    inner.inner(Margin::new(1, 0))
}

fn header(f: &mut Frame, a: Rect, app: &App) {
    let status = if app.demo {
        ("● DEMO", GOLD)
    } else if app.feed_error.is_some() {
        ("● OFFLINE", RED)
    } else if feed_is_stale(app) {
        ("● STALE", GOLD)
    } else if app.feed.is_some() {
        ("● WS", GREEN)
    } else {
        ("○ SYNC", SUB)
    };
    let width = a.width;
    let mut nav = vec![Span::styled(
        if width < 78 { " QV " } else { " QUANTIVISION " },
        Style::new().fg(WHITE).bold(),
    )];
    for (i, name) in ["Desk", "Markets", "Backtest", "Alpaca"].iter().enumerate() {
        let marker = if i == app.view as usize { "▸" } else { " " };
        let label = if width < 75 {
            format!("{marker}{}:{name} ", i + 1)
        } else {
            format!("{marker}[{}] {name} ", i + 1)
        };
        let style = if i == app.view as usize {
            Style::new().fg(BLACK).bg(TEXT).bold()
        } else {
            Style::new().fg(SUB)
        };
        nav.push(Span::styled(label, style));
    }
    f.buffer_mut()
        .set_style(Rect { height: 1, ..a }, Style::new().bg(STRIP));
    line(f, a, 0, Line::from(nav));
    let tag = if width >= 94 {
        format!("{}   READ ONLY ", status.0)
    } else {
        format!("{} ", status.0)
    };
    right(f, a, 0, &tag, Style::new().fg(status.1).bold());
    if app.view == View::Alpaca {
        let mode = match &app.broker {
            Load::Ready(b) if b.connected => b.mode.to_ascii_uppercase(),
            _ => "NO ACCOUNT".into(),
        };
        let color = if mode == "LIVE" { RED } else { GOLD };
        line(
            f,
            a,
            1,
            Line::from(vec![
                " ALPACA  ".bold(),
                mode.fg(color).bold(),
                "  │  Account inspector · read only".fg(SUB),
            ]),
        );
        if a.width > 80
            && let Some(t) = app.broker_at
        {
            right(
                f,
                a,
                1,
                &format!("Checked {}s ago ", t.elapsed().as_secs()),
                SUB,
            );
        }
        return;
    }
    if app.view == View::Backtest {
        let b = &app.lab;
        line(
            f,
            a,
            1,
            format!(
                " {}  │  {}  │  {}  │  {}  │  {}d",
                b.chart.market.name().to_uppercase(),
                b.chart.symbol,
                b.strategy.name(),
                b.chart.interval,
                b.chart.days
            )
            .fg(TEXT),
        );
        return;
    }
    let mut bar = vec![
        format!(" {} ", app.key.market.name().to_uppercase()).bold(),
        "│ LOCAL SIM ".fg(SUB),
    ];
    if let Some(s) = &app.feed {
        bar.push("│ EQ ".fg(SUB));
        let equity = num(s.capital, 2);
        bar.push(format!("${equity} ").fg(TEXT));
        if width >= 72 {
            bar.push("│ P&L ".fg(SUB));
            bar.push(format!("{:+.2} ", s.total_pnl).fg(sign(s.total_pnl)));
        }
        if width >= 95 {
            bar.push("│ DD ".fg(SUB));
            bar.push(format!("{:.2}%/{:.0}% ", s.drawdown_pct, s.max_drawdown_limit_pct).fg(TEXT));
        }
        if s.kill_switch_active {
            bar.push(" HALTED ".fg(BLACK).bg(RED).bold());
        } else if width >= 112 {
            bar.push(if s.auto_trade_enabled {
                "│ AUTO ON ".fg(GOLD)
            } else {
                "│ AUTO OFF ".fg(SUB)
            });
        }
    } else {
        bar.push("│ No snapshot ".fg(SUB));
    }
    let period = format!(" {}  {}d ", app.key.interval, app.key.days);
    line(
        f,
        Rect {
            width: a.width.saturating_sub(period.width() as u16),
            ..a
        },
        1,
        Line::from(bar),
    );
    right(f, a, 1, &period, TEXT);
}

fn status(app: &App) -> (String, Color) {
    if !app.notice.is_empty() {
        return (app.notice.clone(), GOLD);
    }
    if app.view != View::Alpaca {
        if let Some(err) = &app.feed_error {
            return (
                format!(
                    "{} · {err}",
                    if app.feed.is_some() {
                        "STALE DATA"
                    } else {
                        "OFFLINE"
                    }
                ),
                RED,
            );
        }
        if let Some(s) = &app.feed
            && s.kill_switch_active
        {
            return (
                format!("Local simulation halted · {}", s.kill_switch_reason),
                RED,
            );
        }
    }
    if app.view == View::Desk {
        if let Some(err) = &app.history_error {
            return (format!("History · {err}"), RED);
        }
        if app.forecast_visible {
            match &app.forecast {
                Load::Loading => return (format!("Computing {} forecast…", app.model), GOLD),
                Load::Error(e) => return (format!("Forecast · {e}"), RED),
                Load::Ready(_)
                    if app.cursor == 0
                        && !app.bars.is_empty()
                        && app.forecast_for_chart().is_none() =>
                {
                    return (
                        "Forecast and chart times differ · r refreshes history, /fc recomputes"
                            .into(),
                        GOLD,
                    );
                }
                Load::Ready(fc) if fc.is_fallback => {
                    return (
                        format!("Statistical fallback · {}", fc.fallback_reason),
                        GOLD,
                    );
                }
                _ => {}
            }
        }
        if app.loading_history {
            return (
                format!("Loading {} {} history…", app.key.symbol, app.key.interval),
                SUB,
            );
        }
        if app.feed.is_some() && app.quote().is_none() {
            return (
                "History only · ticker is outside the server watchlist".into(),
                GOLD,
            );
        }
    }
    let ticker = match app.key.market {
        Market::Crypto => "btc",
        Market::Stocks => "aapl",
    };
    if app.demo {
        (
            format!("DEMO · sample data only   /{ticker}   /tf 1h 30d   /fc ensemble"),
            SUB,
        )
    } else {
        (
            format!(
                "Press / for commands   ·   {ticker}   ·   tf 1h 30d   ·   fc ensemble   ·   risk"
            ),
            SUB,
        )
    }
}

fn footer(f: &mut Frame, a: Rect, app: &App) {
    f.buffer_mut()
        .set_style(Rect { height: 1, ..a }, Style::new().bg(STRIP));
    if app.prompt.active {
        let p = &app.prompt;
        let mut before = &p.text[..p.cursor];
        while before.width() + 4 >= a.width as usize {
            before = &before[before.chars().next().unwrap().len_utf8()..];
        }
        let mut spans = vec![
            " ❯ ".fg(GOLD),
            before.fg(WHITE),
            p.text[p.cursor..].fg(WHITE),
        ];
        if let Some(word) = p.suggestion(app.symbols()) {
            spans.push(format!("  ⇥ {word}").fg(SUB));
        }
        line(f, a, 0, Line::from(spans));
        f.set_cursor_position((a.x + 3 + before.width() as u16, a.y));
        line(
            f,
            a,
            1,
            " Enter run    Tab complete    ↑↓ history    Esc cancel".fg(SUB),
        );
        return;
    }
    let (msg, color) = status(app);
    line(f, a, 0, Line::from(vec![" ❯ ".fg(TEXT), msg.fg(color)]));
    if app.overlay == Some(Overlay::Ledger) {
        line(
            f,
            a,
            1,
            " ↑↓ Scroll   Home/End First/last   p or Esc Return   q Quit".fg(SUB),
        );
        return;
    }
    let hints = match app.view {
        View::Desk if a.width >= 125 => {
            " ↑↓ Symbol  m Market  t TF  d Days  c Chart  e EMA  f Forecast  ←→ Inspect  +/- Zoom  z Full  p Ledger"
        }
        View::Desk if a.width >= 90 => {
            " ↑↓ Symbol  m Mkt  t TF  d Days  c Chart  e EMA  f FC  p Ledger"
        }
        View::Desk if a.width >= 78 => " ↑↓ Symbol  m Mkt  t TF  c Chart  e EMA  f FC  p Ledger",
        View::Desk => " ↑↓ Symbol  m Mkt  t TF  c Chart  f FC",
        View::Markets if a.width < 76 => " ↑↓ Select  Enter Desk  m Mkt  r Retry",
        View::Markets => " ↑↓ Select    Enter Desk    m Market    r Reconnect",
        View::Backtest if a.width >= 94 => {
            " ↑↓ Symbol   m Market   t Interval   d Days   a Strategy   Enter Run"
        }
        View::Backtest => " t TF   d Days   a Strategy   Enter Run",
        View::Alpaca => " ↑↓ Scroll    r Refresh account",
    };
    let end = " / Cmd  ? Help  q Quit ";
    line(
        f,
        Rect {
            width: a.width.saturating_sub(end.len() as u16),
            ..a
        },
        1,
        hints.fg(SUB),
    );
    right(f, a, 1, end, TEXT);
}

fn overlay(f: &mut Frame, app: &App, overlay: Overlay) {
    let screen = f.area();
    let (title, width, height) = match overlay {
        Overlay::Ledger => return,
        Overlay::Risk => ("LOCAL RISK  ·  Esc close", 48, 15),
        Overlay::Help => ("QUANTIVISION  ·  KEYBOARD  ·  Esc close", 76, 19),
    };
    let a = screen.inner(Margin::new(
        screen.width.saturating_sub(width) / 2,
        screen.height.saturating_sub(height) / 2,
    ));
    f.render_widget(Clear, a);
    f.buffer_mut().set_style(a, Style::new().bg(BLACK).fg(TEXT));
    let inner = panel(f, a, title);
    if overlay == Overlay::Risk {
        desk::risk(f, inner, app);
        return;
    }
    for (i, (key, description)) in [
        ("1–4 / F1–F4", "Desk, Markets, Backtest, Alpaca"),
        ("↑↓  j/k  m", "Select ticker · m switches markets"),
        ("t  d  r", "Interval · days · refresh"),
        ("c  e  z  +/-", "Line/candles · EMA 9/21 · expand · zoom"),
        ("←→  PgUp/Dn", "Inspect bars · End returns to latest"),
        ("f  /fc off", "Show or hide 24 forecast bars"),
        ("a  Enter", "Backtest strategy · run"),
        ("/  :  Ctrl+K", "Command · Tab completes · ↑↓ history"),
        ("p  /ledger", "Positions and recent closed trades"),
        ("stocks NVDA", "Change market and ticker"),
        ("tf 1h 30d", "Set interval and lookback"),
        ("fc ensemble", "Also chronos3 or timesfm"),
        ("fc fomc volatility", "Request a scenario adjustment"),
        ("backtest btc 90d", "Choose adaptive, carry or ml"),
        ("risk", "Local paper ledger limits"),
        ("q  Ctrl+C", "Quit · no order submission"),
    ]
    .into_iter()
    .enumerate()
    {
        line(
            f,
            inner,
            i as u16,
            Line::from(vec![format!("{key:<20}").fg(GOLD), description.fg(TEXT)]),
        );
    }
}

pub fn render(f: &mut Frame, app: &App) {
    let a = f.area();
    f.buffer_mut().set_style(a, Style::new().bg(BLACK).fg(TEXT));
    if a.width < 64 || a.height < 18 {
        f.render_widget(
            Paragraph::new("QuantiVision\nResize to at least 64 × 18.\nPress q to quit.").fg(GOLD),
            a,
        );
        return;
    }
    header(f, a, app);
    let content = Rect::new(a.x, a.y + 2, a.width, a.height - 4);
    match app.view {
        View::Desk if app.overlay == Some(Overlay::Ledger) => desk::ledger(f, content, app),
        View::Desk => desk::draw(f, content, app),
        View::Markets => views::markets(f, content, app),
        View::Backtest => views::backtest(f, content, app),
        View::Alpaca => views::alpaca(f, content, app),
    }
    footer(f, Rect::new(a.x, a.bottom() - 2, a.width, 2), app);
    if let Some(layer) = app.overlay {
        overlay(f, app, layer);
    }
}
