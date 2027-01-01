mod automation;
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

#[derive(Clone, Copy)]
pub(super) struct Palette {
    pub bg: Color,
    pub strip: Color,
    pub rule: Color,
    pub grid: Color,
    pub sub: Color,
    pub text: Color,
    pub white: Color,
    pub green: Color,
    pub red: Color,
    pub gold: Color,
    pub accent: Color,
    pub accent2: Color,
}

impl Palette {
    pub(super) fn for_theme(theme: ThemeKind) -> Self {
        match theme {
            ThemeKind::Noir => Self {
                bg: Color::Rgb(5, 5, 5),
                strip: Color::Rgb(18, 18, 22),
                rule: Color::Rgb(62, 62, 72),
                grid: Color::Rgb(36, 36, 42),
                sub: Color::Rgb(148, 148, 160),
                text: Color::Rgb(224, 224, 232),
                white: Color::Rgb(248, 248, 252),
                green: Color::Rgb(52, 211, 153),
                red: Color::Rgb(248, 113, 113),
                gold: Color::Rgb(245, 194, 107),
                accent: Color::Rgb(125, 211, 252),
                accent2: Color::Rgb(192, 132, 252),
            },
            ThemeKind::Slate => Self {
                bg: Color::Rgb(9, 12, 16),
                strip: Color::Rgb(22, 28, 35),
                rule: Color::Rgb(69, 80, 92),
                grid: Color::Rgb(43, 52, 63),
                sub: Color::Rgb(151, 166, 181),
                text: Color::Rgb(214, 222, 229),
                white: Color::Rgb(243, 246, 249),
                green: Color::Rgb(69, 214, 164),
                red: Color::Rgb(255, 110, 123),
                gold: Color::Rgb(250, 192, 92),
                accent: Color::Rgb(117, 201, 225),
                accent2: Color::Rgb(203, 168, 238),
            },
            ThemeKind::Amber => Self {
                bg: Color::Rgb(4, 4, 2),
                strip: Color::Rgb(24, 18, 6),
                rule: Color::Rgb(120, 82, 24),
                grid: Color::Rgb(54, 38, 12),
                sub: Color::Rgb(186, 138, 64),
                text: Color::Rgb(255, 196, 77),
                white: Color::Rgb(255, 224, 138),
                green: Color::Rgb(96, 224, 120),
                red: Color::Rgb(255, 92, 72),
                gold: Color::Rgb(255, 164, 32),
                accent: Color::Rgb(255, 210, 110),
                accent2: Color::Rgb(220, 145, 70),
            },
        }
    }

    pub(super) fn sign(self, n: f64) -> Color {
        if n > 0.0 {
            self.green
        } else if n < 0.0 {
            self.red
        } else {
            self.text
        }
    }
}

pub(super) fn num(n: f64, decimals: usize) -> String {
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

pub(super) fn px(n: f64) -> String {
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

pub(super) fn compact(n: f64) -> String {
    if n >= 10000.0 { num(n, 0) } else { px(n) }
}

pub(super) fn qty(n: f64) -> String {
    format!("{n:.6}")
        .trim_end_matches('0')
        .trim_end_matches('.')
        .to_string()
}

pub(super) fn stamp(ts: i64, date: bool) -> String {
    let Ok(d) = OffsetDateTime::from_unix_timestamp(ts) else {
        return "—".into();
    };
    if date {
        format!("{:02}-{:02}", d.month() as u8, d.day())
    } else {
        format!("{:02}:{:02}", d.hour(), d.minute())
    }
}

pub(super) fn stamp_hms(ts_ms: i64) -> String {
    let Ok(d) = OffsetDateTime::from_unix_timestamp(ts_ms / 1000) else {
        return "—".into();
    };
    format!("{:02}:{:02}:{:02}", d.hour(), d.minute(), d.second())
}

pub(super) fn feed_is_stale(app: &App) -> bool {
    !app.demo
        && (app.feed_error.is_some()
            || app
                .last_snapshot
                .is_some_and(|last| last.elapsed().as_secs() > 4))
}

pub(super) fn quote_is_old(app: &App, quote: &Quote) -> bool {
    feed_is_stale(app)
        || (!app.demo
            && quote.candles.last().is_none_or(|last| {
                OffsetDateTime::now_utc()
                    .unix_timestamp()
                    .saturating_sub(last.timestamp)
                    > 2 * app.key.market.native_interval().secs
            }))
}

pub(super) fn line<'a>(f: &mut Frame, a: Rect, row: u16, content: impl Into<Line<'a>>) {
    if row < a.height && a.width > 0 {
        f.buffer_mut()
            .set_line(a.x, a.y + row, &content.into(), a.width);
    }
}

pub(super) fn right(f: &mut Frame, a: Rect, row: u16, s: &str, style: impl Into<Style>) {
    if row >= a.height {
        return;
    }
    let width = UnicodeWidthStr::width(s).min(a.width as usize);
    f.buffer_mut()
        .set_stringn(a.right() - width as u16, a.y + row, s, width, style);
}

pub(super) fn pair(
    f: &mut Frame,
    p: Palette,
    a: Rect,
    row: u16,
    label: &str,
    value: &str,
    color: Color,
) {
    let w = a.width.saturating_sub(value.width() as u16 + 1);
    line(f, Rect { width: w, ..a }, row, label.fg(p.sub));
    right(f, a, row, value, color);
}

pub(super) fn panel(f: &mut Frame, p: Palette, a: Rect, title: &str) -> Rect {
    let block = Block::bordered()
        .merge_borders(MergeStrategy::Exact)
        .border_style(p.rule)
        .title(format!(" {title} ").fg(p.white).bold());
    let inner = block.inner(a);
    f.render_widget(block, a);
    inner.inner(Margin::new(1, 0))
}

pub(super) fn panel_accent(f: &mut Frame, p: Palette, a: Rect, title: &str, border: Color) -> Rect {
    let block = Block::bordered()
        .merge_borders(MergeStrategy::Exact)
        .border_style(border)
        .title(format!(" {title} ").fg(p.white).bold());
    let inner = block.inner(a);
    f.render_widget(block, a);
    inner.inner(Margin::new(1, 0))
}

fn header(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let status = if app.demo {
        ("● DEMO", p.gold)
    } else if app.feed_error.is_some() {
        ("● OFFLINE", p.red)
    } else if feed_is_stale(app) {
        ("● STALE", p.gold)
    } else if app.feed.is_some() {
        ("● WS", p.green)
    } else {
        ("○ SYNC", p.sub)
    };
    let width = a.width;
    let (brand, names, bracketed) = crate::app::navigation(width);
    let mut nav = vec![Span::styled(brand, Style::new().fg(p.white).bold())];
    for (i, name) in names.iter().enumerate() {
        let active = i == app.view as usize;
        let marker = if active { "▸" } else { " " };
        let label = if bracketed {
            format!("{marker}[{}] {name} ", i + 1)
        } else {
            format!("{marker}{}:{name} ", i + 1)
        };
        let style = if active {
            Style::new().fg(p.bg).bg(p.text).bold()
        } else {
            Style::new().fg(p.sub)
        };
        nav.push(Span::styled(label, style));
    }
    f.buffer_mut()
        .set_style(Rect { height: 1, ..a }, Style::new().bg(p.strip));
    line(f, a, 0, Line::from(nav));

    let vram_chip = if width >= 140
        && let Load::Ready(boot) = &app.boot
        && boot.gpu.vram_total_mb > 0.0
    {
        format!(
            "VRAM {:.1}/{:.1}G  ",
            boot.gpu.vram_allocated_mb / 1024.0,
            boot.gpu.vram_total_mb / 1024.0
        )
    } else {
        String::new()
    };
    let (tag, tag_color) = if width >= 100 {
        if app.trade_enabled {
            (format!("{vram_chip}{}  ARMED·TRADE ", status.0), p.gold)
        } else {
            (format!("{vram_chip}{}  READ ONLY ", status.0), status.1)
        }
    } else {
        (format!("{} ", status.0), status.1)
    };
    right(f, a, 0, &tag, Style::new().fg(tag_color).bold());

    if app.view == View::Automation {
        automation::header(f, p, a, app);
        return;
    }
    if app.view == View::Alpaca {
        let mode = match &app.broker {
            Load::Ready(b) if b.connected => b.mode.to_ascii_uppercase(),
            _ => "NO ACCOUNT".into(),
        };
        let color = if mode == "LIVE" { p.red } else { p.gold };
        let desc = if app.trade_enabled {
            "  │  Account inspector · ARMED"
        } else {
            "  │  Account inspector · read only"
        };
        line(
            f,
            a,
            1,
            Line::from(vec![
                " ALPACA  ".bold(),
                mode.fg(color).bold(),
                desc.fg(p.sub),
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
                p.sub,
            );
        }
        return;
    }
    if app.view == View::Gpu {
        let summary = match &app.boot {
            Load::Ready(b) => format!(
                " GPU TELEMETRY  │  {}  │  VRAM {:.0}/{:.0} MB  │  Chronos-3 + TimesFM 3.0",
                if b.hardware.gpu_name.is_empty() {
                    b.hardware.device.to_ascii_uppercase()
                } else {
                    b.hardware.gpu_name.clone()
                },
                b.gpu.vram_allocated_mb,
                b.gpu.vram_total_mb
            ),
            Load::Loading => " GPU TELEMETRY  │  Querying /api/boot/status…".into(),
            Load::Error(_) => " GPU TELEMETRY  │  Backend status unavailable".into(),
            Load::Idle => " GPU TELEMETRY  │  Press r to refresh".into(),
        };
        line(f, a, 1, summary.fg(p.text));
        return;
    }
    if app.view == View::Depth {
        let d = &app.depth;
        let state_label = if app.demo {
            "DEMO L2"
        } else if d.connected {
            "BINANCE L2 · 100ms"
        } else {
            "CONNECTING"
        };
        let state_color = if d.connected { p.green } else { p.gold };
        line(
            f,
            a,
            1,
            Line::from(vec![
                format!(" L2 ORDERBOOK  │  {}  │  ", app.key.symbol)
                    .fg(p.white)
                    .bold(),
                state_label.fg(state_color).bold(),
                format!(
                    "  │  SPREAD {:.2} bps  │  OFI {:+.2}",
                    d.spread_bps(),
                    d.ofi
                )
                .fg(p.text),
            ]),
        );
        return;
    }
    if app.view == View::Backtest {
        let b = &app.lab;
        let scope = if b.strategy.is_portfolio() {
            format!(
                "PORTFOLIO ({} SYMS)",
                b.chart.market.default_portfolio().len()
            )
        } else {
            b.chart.symbol.clone()
        };
        line(
            f,
            a,
            1,
            format!(
                " {}  │  {}  │  {}  │  {}  │  {}d",
                b.chart.market.name().to_uppercase(),
                scope,
                b.strategy.name(),
                b.chart.interval,
                b.chart.days
            )
            .fg(p.text),
        );
        return;
    }
    let mut bar = vec![
        format!(" {} ", app.key.market.name().to_uppercase()).bold(),
        "│ LOCAL SIM ".fg(p.sub),
    ];
    if let Some(s) = &app.feed {
        bar.push("│ EQ ".fg(p.sub));
        let equity = num(s.capital, 2);
        bar.push(format!("${equity} ").fg(p.text));
        if width >= 72 {
            bar.push("│ P&L ".fg(p.sub));
            bar.push(format!("{:+.2} ", s.total_pnl).fg(p.sign(s.total_pnl)));
        }
        if width >= 95 {
            bar.push("│ DD ".fg(p.sub));
            bar.push(
                format!("{:.2}%/{:.0}% ", s.drawdown_pct, s.max_drawdown_limit_pct).fg(p.text),
            );
        }
        if s.kill_switch_active {
            bar.push(" HALTED ".fg(p.bg).bg(p.red).bold());
        } else if width >= 112 && !feed_is_stale(app) {
            bar.push(if s.auto_trade_enabled {
                "│ AUTO ON ".fg(p.gold)
            } else {
                "│ AUTO OFF ".fg(p.sub)
            });
        }
        if !app.alerts.is_empty() && width >= 122 {
            let armed = app.alerts.iter().filter(|r| !r.triggered).count();
            bar.push(format!("│ ALERTS {armed}/{} ", app.alerts.len()).fg(p.gold));
        }
    } else {
        bar.push("│ No snapshot ".fg(p.sub));
    }
    let period = format!(
        " {}  {}d  {} ",
        app.key.interval,
        app.key.days,
        app.theme.name().to_ascii_uppercase()
    );
    line(
        f,
        Rect {
            width: a.width.saturating_sub(period.width() as u16),
            ..a
        },
        1,
        Line::from(bar),
    );
    right(f, a, 1, &period, p.text);
}

fn status(app: &App, p: Palette) -> (String, Color) {
    if !app.notice.is_empty() {
        return (app.notice.clone(), p.gold);
    }
    if !matches!(app.view, View::Alpaca | View::Gpu) {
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
                p.red,
            );
        }
        if let Some(s) = &app.feed
            && s.kill_switch_active
        {
            return (
                format!("Local simulation halted · {}", s.kill_switch_reason),
                p.red,
            );
        }
    }
    if app.view == View::Desk {
        if let Some(err) = &app.history_error {
            return (format!("History · {err}"), p.red);
        }
        if app.forecast_visible {
            match &app.forecast {
                Load::Loading => return (format!("Computing {} forecast…", app.model), p.gold),
                Load::Error(e) => return (format!("Forecast · {e}"), p.red),
                Load::Ready(_)
                    if app.cursor == 0
                        && !app.bars.is_empty()
                        && app.forecast_for_chart().is_none() =>
                {
                    return (
                        "Forecast and chart times differ · r refreshes history, /fc recomputes"
                            .into(),
                        p.gold,
                    );
                }
                Load::Ready(fc) if fc.is_fallback => {
                    return (
                        format!("Statistical fallback · {}", fc.fallback_reason),
                        p.gold,
                    );
                }
                _ => {}
            }
        }
        if app.loading_history {
            return (
                format!("Loading {} {} history…", app.key.symbol, app.key.interval),
                p.sub,
            );
        }
        if app.feed.is_some() && app.quote().is_none() {
            return (
                "History only · ticker is outside the server watchlist".into(),
                p.gold,
            );
        }
    }
    if app.view == View::Automation {
        return (
            if app.demo {
                "DEMO · sample decisions · controls disabled".into()
            } else if app.trade_enabled {
                "/auto on|off   /auto tf 5m   /auto filter trend   /auto risk 0.25".into()
            } else {
                "Read only · --trade unlocks local paper settings and pause".into()
            },
            p.sub,
        );
    }
    let ticker = match app.key.market {
        Market::Crypto => "btc",
        Market::Stocks => "aapl",
    };
    if app.demo {
        (
            format!(
                "DEMO · sample data   /{ticker}   /fib   /grid   /portfolio   /alert btc > 52000"
            ),
            p.sub,
        )
    } else {
        (
            format!(
                "Press / for commands · {ticker} · fib · osc rsi · grid · portfolio · theme · alert"
            ),
            p.sub,
        )
    }
}

fn footer(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    f.buffer_mut()
        .set_style(Rect { height: 1, ..a }, Style::new().bg(p.strip));
    if app.prompt.active {
        let pr = &app.prompt;
        let mut before = &pr.text[..pr.cursor];
        while before.width() + 4 >= a.width as usize {
            before = &before[before.chars().next().unwrap().len_utf8()..];
        }
        let mut spans = vec![
            " ❯ ".fg(p.gold),
            before.fg(p.white),
            pr.text[pr.cursor..].fg(p.white),
        ];
        if let Some(word) = pr.suggestion(app.symbols()) {
            spans.push(format!("  ⇥ {word}").fg(p.sub));
        }
        line(f, a, 0, Line::from(spans));
        f.set_cursor_position((a.x + 3 + before.width() as u16, a.y));
        line(
            f,
            a,
            1,
            " Enter run    Tab complete    ↑↓ history    Esc cancel".fg(p.sub),
        );
        return;
    }
    let (msg, color) = status(app, p);
    line(f, a, 0, Line::from(vec![" ❯ ".fg(p.text), msg.fg(color)]));
    if app.overlay == Some(Overlay::Ledger) {
        line(
            f,
            a,
            1,
            " ↑↓ Scroll   Home/End First/last   p or Esc Return   q Quit".fg(p.sub),
        );
        return;
    }
    let hints = match app.view {
        View::Desk if a.width >= 132 => {
            " ↑↓ Sym  m Mkt  t TF  c OHLC  e EMA  i Fib  v Ovly  o Osc  g Grid  f FC  w Theme  p Ledger"
        }
        View::Desk if a.width >= 104 => {
            " ↑↓ Sym  m Mkt  t TF  c OHLC  e EMA  i Fib  o Osc  g Grid  f FC  p Ledger"
        }
        View::Desk if a.width >= 78 => " ↑↓ Symbol  m Mkt  t TF  c Chart  e EMA  f FC  p Ledger",
        View::Desk => " ↑↓ Symbol  m Mkt  t TF  c Chart  f FC",
        View::Markets if a.width < 76 => " ↑↓ Select  Enter Desk  o Sort  m Mkt",
        View::Markets => " ↑↓ Select   Enter Desk   o Sort   m Market   w Theme   r Reconnect",
        View::Depth => " ↑↓ Symbol   m Market   w Theme   r Reconnect L2",
        View::Backtest if a.width >= 96 => {
            " ↑↓ Symbol  m Mkt  t TF  d Days  a Strategy  P Portfolio  Enter Run"
        }
        View::Backtest => " t TF  d Days  a Strategy  P Port  Enter Run",
        View::Alpaca => " ↑↓ Scroll    r Refresh account    w Theme",
        View::Gpu => " r Refresh GPU & VRAM telemetry    w Theme",
        View::Automation if a.width >= 106 && app.trade_enabled && !app.demo => {
            " ↑↓ Select   m Market   Enter Desk   PgUp/Dn History   Space Pause/Resume"
        }
        View::Automation if a.width >= 90 => " ↑↓ Select   m Market   Enter Desk   PgUp/Dn History",
        View::Automation => " ↑↓ Select  m Mkt  Enter Desk  PgUp/Dn",
    };
    let end = " / Cmd  ? Help  q Quit ";
    line(
        f,
        Rect {
            width: a.width.saturating_sub(end.len() as u16),
            ..a
        },
        1,
        hints.fg(p.sub),
    );
    right(f, a, 1, end, p.text);
}

fn overlay(f: &mut Frame, p: Palette, app: &App, layer: &Overlay) {
    let screen = f.area();
    let (title, width, height, border) = match layer {
        Overlay::Ledger => return,
        Overlay::Risk => ("LOCAL RISK  ·  Esc close", 48, 15, p.rule),
        Overlay::Alerts => ("PRICE & RSI ALERTS  ·  Esc close", 68, 16, p.gold),
        Overlay::ConfirmTrade(_) => ("CONFIRM EXECUTION  ·  2-STEP GUARD", 62, 13, p.red),
        Overlay::Help => (
            "QUANTIVISION  ·  KEYBOARD & COMMANDS  ·  Esc close",
            78,
            22,
            p.rule,
        ),
    };
    let a = screen.inner(Margin::new(
        screen.width.saturating_sub(width) / 2,
        screen.height.saturating_sub(height) / 2,
    ));
    f.render_widget(Clear, a);
    f.buffer_mut()
        .set_style(a, Style::new().bg(p.bg).fg(p.text));
    let inner = panel_accent(f, p, a, title, border);
    match layer {
        Overlay::Ledger => {}
        Overlay::Risk => desk::risk(f, p, inner, app),
        Overlay::Alerts => {
            if app.alerts.is_empty() {
                line(f, inner, 0, "No active alerts configured.".fg(p.sub));
            } else {
                for (i, rule) in app
                    .alerts
                    .iter()
                    .take(inner.height.saturating_sub(4) as usize)
                    .enumerate()
                {
                    let (badge, color) = if rule.triggered {
                        ("TRIGGERED", p.gold)
                    } else {
                        ("ARMED", p.green)
                    };
                    pair(f, p, inner, i as u16, &rule.label(), badge, color);
                }
            }
            let base = inner.height.saturating_sub(4);
            line(f, inner, base, "COMMANDS".fg(p.white).bold());
            line(
                f,
                inner,
                base + 1,
                "/alert btc > 52000    ·  /alert rsi < 30".fg(p.gold),
            );
            line(
                f,
                inner,
                base + 2,
                "/alert reset          ·  /alert clear".fg(p.sub),
            );
        }
        Overlay::ConfirmTrade(action) => {
            let (headline, detail, target): (String, String, String) = match action {
                TradeAction::Automation { market, change } => (
                    change.to_string().to_uppercase(),
                    format!("LOCAL SIM · all {} symbols", market.name().to_uppercase()),
                    if matches!(change, PaperChange::Entries(false)) {
                        "Open positions keep their protective exits".into()
                    } else {
                        "Saved on this server · no broker orders".into()
                    },
                ),
                TradeAction::Open {
                    market,
                    symbol,
                    side,
                    alpaca_usd,
                } => (
                    format!("SUBMIT {side} MARKET ORDER"),
                    format!(
                        "Market: {}   Symbol: {symbol}",
                        market.name().to_uppercase()
                    ),
                    match alpaca_usd {
                        Some(usd) => format!("Execution target: ALPACA PAPER · ${usd}"),
                        None => "Execution target: LOCAL SIMULATOR · sized by risk".into(),
                    },
                ),
                TradeAction::Close {
                    market,
                    symbol,
                    alpaca_paper,
                } => (
                    format!("CLOSE OPEN POSITION · {symbol}"),
                    format!("Market: {}", market.name().to_uppercase()),
                    if *alpaca_paper {
                        "Execution target: ALPACA PAPER".into()
                    } else {
                        "Execution target: LOCAL SIMULATOR".into()
                    },
                ),
                TradeAction::KillSwitch { market, trigger } => (
                    if *trigger {
                        "TRIGGER EMERGENCY KILL SWITCH".into()
                    } else {
                        "RESET KILL SWITCH".into()
                    },
                    format!("Market: {}", market.name().to_uppercase()),
                    if *trigger {
                        "Closes all local positions and halts entries".into()
                    } else {
                        "Clears halt · local auto entries stay paused".into()
                    },
                ),
            };
            line(f, inner, 1, headline.fg(p.red).bold());
            line(f, inner, 3, detail.fg(p.white));
            line(f, inner, 4, target.fg(p.gold));
            line(
                f,
                inner,
                6,
                "Press [Y] or [Enter] to CONFIRM execution"
                    .fg(p.green)
                    .bold(),
            );
            line(f, inner, 7, "Press [N] or [Esc] to CANCEL".fg(p.sub));
        }
        Overlay::Help => {
            for (i, (key, description)) in [
                (
                    "1–7 / F1–F7",
                    "Desk, Markets, Depth, Backtest, Alpaca, GPU, Auto",
                ),
                (
                    "↑↓  j/k  m  Mouse",
                    "Select ticker · m switches market · click & scroll",
                ),
                (
                    "t  d  r  w",
                    "Interval · days · refresh · cycle theme (Noir/Slate/Amber)",
                ),
                (
                    "c  e  i  v",
                    "OHLC · EMA 9/21 · Auto-Fib GP · VWAP/BB/VP overlays",
                ),
                (
                    "o  g  z  +/-",
                    "Oscillator (VOL/RSI/MACD/SQZ) · 2×2 Grid · Full · Zoom",
                ),
                ("←→  PgUp/Dn  End", "Inspect bars · End returns to live bar"),
                (
                    "f  /fc ensemble",
                    "Toggle 24-bar AI forecast (Chronos-3 + TimesFM 3.0)",
                ),
                (
                    "a  P  Enter",
                    "Backtest strategy · P Portfolio Lab · Enter run",
                ),
                (
                    "o (Markets)",
                    "Sort screener by SYM / CHG% / PRICE / RSI / SIG",
                ),
                (
                    "A  /alert",
                    "Price & RSI alerts with bell (e.g. /alert btc > 52000)",
                ),
                (
                    "p  /ledger  /risk",
                    "Positions & closed trades · local risk limits",
                ),
                ("/  :  Ctrl+K", "Command bar · Tab completes · ↑↓ history"),
                (
                    "/auto  /auto off",
                    "Decision monitor · pause local entries with --trade",
                ),
                (
                    "/portfolio 90d ml",
                    "Multi-asset walk-forward portfolio backtest",
                ),
                (
                    "/theme noir|amber",
                    "Persist color theme & overlay preferences",
                ),
                (
                    "b  s  x  K",
                    "Orders & Kill Switch (requires --trade + 2-step confirm)",
                ),
                (
                    "E  /exec alpaca",
                    "Toggle Local Sim vs Alpaca Paper · /size 500 sets its $ size",
                ),
                ("q  Ctrl+C", "Quit · QuantiVision (quantivision.ca)"),
            ]
            .into_iter()
            .enumerate()
            {
                line(
                    f,
                    inner,
                    i as u16,
                    Line::from(vec![
                        format!("{key:<20}").fg(p.gold),
                        description.fg(p.text),
                    ]),
                );
            }
        }
    }
}

pub fn render(f: &mut Frame, app: &App) {
    let p = Palette::for_theme(app.theme);
    let a = f.area();
    f.buffer_mut()
        .set_style(a, Style::new().bg(p.bg).fg(p.text));
    if a.width < 64 || a.height < 18 {
        f.render_widget(
            Paragraph::new("QuantiVision\nResize to at least 64 × 18.\nPress q to quit.")
                .fg(p.gold),
            a,
        );
        return;
    }
    header(f, p, a, app);
    let content = Rect::new(a.x, a.y + 2, a.width, a.height - 4);
    match app.view {
        View::Desk if app.overlay == Some(Overlay::Ledger) => desk::ledger(f, p, content, app),
        View::Desk => desk::draw(f, p, content, app),
        View::Markets => views::markets(f, p, content, app),
        View::Depth => views::depth(f, p, content, app),
        View::Backtest => views::backtest(f, p, content, app),
        View::Alpaca => views::alpaca(f, p, content, app),
        View::Gpu => views::gpu(f, p, content, app),
        View::Automation => automation::draw(f, p, content, app),
    }
    footer(f, p, Rect::new(a.x, a.bottom() - 2, a.width, 2), app);
    if let Some(layer) = &app.overlay {
        overlay(f, p, app, layer);
    }
}
