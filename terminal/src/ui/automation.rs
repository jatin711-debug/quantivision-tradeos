//! Local paper decisions. The clock represents the next eligible bar close.
use super::*;

fn summary(text: &str, width: u16) -> String {
    if text.width() <= width as usize {
        return text.to_owned();
    }
    let mut out = String::new();
    for word in text.split_whitespace() {
        if out.width() + word.width() + 1 + usize::from(!out.is_empty()) > width as usize {
            break;
        }
        if !out.is_empty() {
            out.push(' ');
        }
        out.push_str(word);
    }
    out.push('…');
    out
}

fn color(p: Palette, status: &str) -> Color {
    match status {
        "long" => p.green,
        "short" | "halted" => p.red,
        "blocked" | "cooldown" | "stale" => p.gold,
        "waiting" | "warming" => p.accent,
        _ => p.sub,
    }
}

fn next_check(app: &App, info: &DecisionState) -> String {
    if feed_is_stale(app) || info.stale {
        return "—".into();
    }
    let Some(at) = info.next_evaluation else {
        return "—".into();
    };
    let elapsed = if app.demo {
        0
    } else {
        app.last_snapshot
            .map_or(0, |t| t.elapsed().as_secs() as i64)
    };
    let now = app.feed.as_ref().map_or(0, |s| s.server_time) + elapsed;
    let secs = at.saturating_sub(now);
    if secs <= 0 {
        return "Await".into();
    }
    format!("{:02}:{:02}", secs / 60, secs % 60)
}

pub(super) fn header(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let market = app.key.market.name().to_uppercase();
    let Some(s) = &app.feed else {
        line(
            f,
            a,
            1,
            format!(" {market}  │  LOCAL SIM  ·  Awaiting confirmation").fg(p.sub),
        );
        return;
    };
    let (state, tint) = if feed_is_stale(app) {
        ("OFFLINE", p.red)
    } else if s.kill_switch_active {
        ("HALTED", p.red)
    } else if !s.auto_trade_enabled {
        ("PAUSED", p.gold)
    } else if s
        .coins
        .values()
        .all(|q| q.automation.as_ref().is_none_or(|info| info.stale))
    {
        ("NO DATA", p.gold)
    } else {
        ("ENABLED", p.green)
    };
    let mut spans = vec![
        format!(" {market}  │  LOCAL SIM  ").fg(p.text).bold(),
        format!("● {state}").fg(tint).bold(),
    ];
    if let Some(cfg) = &s.automation {
        spans.push(format!("  │  {}  {}", cfg.strategy.to_uppercase(), cfg.timeframe).fg(p.white));
        if a.width >= 73 {
            spans.push(format!("  │  Risk {:.2}%", cfg.risk_pct).fg(p.text));
        }
        if a.width >= 98 {
            spans.push(format!("  │  Stops on {} feed", cfg.native_timeframe).fg(p.sub));
        }
    }
    line(f, a, 1, Line::from(spans));
}

pub(super) fn draw(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let Some(feed) = &app.feed else {
        line(f, a, 1, "  Waiting for a paper account snapshot…".fg(p.sub));
        return;
    };
    if feed.automation.is_none() {
        line(
            f,
            a,
            1,
            "  Update the dashboard server to see automatic decisions.".fg(p.gold),
        );
        return;
    }

    let wide = a.width >= 98 && a.height >= 19;
    let history_h = if wide {
        (a.height / 3).clamp(6, 12)
    } else {
        (a.height / 4).clamp(3, 8)
    };
    let top = Rect {
        height: a.height - history_h + 1,
        ..a
    };
    let (list, detail) = if wide {
        let split = top.width - (top.width / 3).clamp(38, 52);
        (
            Rect {
                width: split,
                ..top
            },
            Rect::new(top.x + split - 1, top.y, top.width - split + 1, top.height),
        )
    } else {
        let h = (feed.coins.len() as u16 + 3).clamp(5, top.height - 5);
        (
            Rect { height: h, ..top },
            Rect::new(top.x, top.y + h - 1, top.width, top.height - h + 1),
        )
    };

    let list = panel(f, p, list, "AUTOMATION · NEXT CHECK");
    let show_last = list.width >= 78;
    let labels = if show_last {
        "  SYMBOL     STATE      LAST UTC  NEXT    REASON"
    } else {
        "  SYMBOL     STATE      NEXT    REASON"
    };
    line(f, list, 0, labels.fg(p.sub));
    let count = list.height.saturating_sub(1) as usize;
    let first = (app.selected_index() + 1).saturating_sub(count);
    for (i, (sym, q)) in feed.coins.iter().skip(first).take(count).enumerate() {
        let y = (i + 1) as u16;
        let Some(info) = &q.automation else { continue };
        let selected = sym == &app.key.symbol;
        let marker = if selected { "▸ " } else { "  " };
        if selected {
            f.buffer_mut().set_style(
                Rect::new(list.x, list.y + y, list.width, 1),
                Style::new().bg(p.strip),
            );
        }
        let status = if feed_is_stale(app) {
            "stale"
        } else {
            &info.status
        };
        let mut spans = vec![
            format!("{marker}{sym:<11}")
                .fg(if selected { p.white } else { p.text })
                .bold(),
            format!("{:<11}", status.to_uppercase()).fg(color(p, status)),
        ];
        if show_last {
            let last = info
                .last_evaluation
                .map_or_else(|| "—".into(), |t| stamp_hms(t.saturating_mul(1000)));
            spans.push(format!("{last:<10}").fg(p.sub));
        }
        spans.push(format!("{:<8}", next_check(app, info)).fg(p.text));
        spans.push(if feed_is_stale(app) {
            "Connection lost".fg(p.gold)
        } else {
            summary(
                &info.reason,
                list.width.saturating_sub(if show_last { 42 } else { 32 }),
            )
            .fg(p.sub)
        });
        line(f, list, y, Line::from(spans));
    }
    if wide && list.height > count.min(feed.coins.len()) as u16 + 4 {
        let y = list.height - 3;
        line(f, list, y, "PAPER RULES".fg(p.white).bold());
        line(
            f,
            list,
            y + 1,
            "The clock counts down to a candle close.".fg(p.sub),
        );
        line(
            f,
            list,
            y + 2,
            "Entries require a setup and a risk check.".fg(p.sub),
        );
    }

    let detail = panel_accent(
        f,
        p,
        detail,
        &format!("{} · LAST CHECK", app.key.symbol),
        p.accent,
    );
    if let Some(info) = app.quote().and_then(|q| q.automation.as_ref()) {
        let last = info
            .last_evaluation
            .map_or_else(|| "—".into(), |t| stamp_hms(t.saturating_mul(1000)));
        let regime = info.regime.replace('_', " ").to_uppercase();
        let warmup = if info.cooldown > 0 {
            format!("{} bars left", info.cooldown)
        } else if info.bars < info.warmup {
            format!("{}/{} bars", info.bars, info.warmup)
        } else {
            format!("{} bars", info.bars)
        };
        pair(
            f,
            p,
            detail,
            0,
            &format!("{last} UTC  {regime}"),
            &warmup,
            p.text,
        );
        let pos = app.quote().and_then(|q| q.positions.first());
        let holding_limit = app
            .feed
            .as_ref()
            .and_then(|feed| feed.automation.as_ref())
            .map_or(0, |cfg| cfg.max_holding_bars);
        let rows = detail.height.saturating_sub(u16::from(pos.is_some()));
        let cols = if detail.width >= 60 { 2 } else { 1 };
        let check_rows = (info.checks.len() as u16).div_ceil(cols);
        let full = !info.checks.is_empty() && rows >= check_rows + 3;
        let reason_height = if full {
            rows - check_rows - 1
        } else {
            rows.saturating_sub(2)
        }
        .clamp(1, 4);
        f.render_widget(
            Paragraph::new(info.reason.as_str())
                .fg(p.gold)
                .wrap(ratatui::widgets::Wrap { trim: true }),
            Rect::new(detail.x, detail.y + 1, detail.width, reason_height),
        );
        let start = reason_height + 1;
        if info.checks.is_empty() {
            line(f, detail, start, "No rule checks on this candle".fg(p.sub));
        } else if full {
            for (i, (name, ok)) in info.checks.iter().enumerate() {
                let (tag, tint) = if *ok {
                    ("PASS", p.green)
                } else {
                    ("WAIT", p.gold)
                };
                let col = i as u16 / check_rows;
                let width = detail.width / cols;
                let cell = Rect {
                    x: detail.x + col * width,
                    width: width.saturating_sub(cols - 1),
                    ..detail
                };
                pair(f, p, cell, start + i as u16 % check_rows, name, tag, tint);
            }
        } else {
            let passed = info.checks.values().filter(|ok| **ok).count();
            let failed = info
                .checks
                .iter()
                .filter(|(_, ok)| !**ok)
                .map(|(s, _)| s.as_str())
                .collect::<Vec<_>>();
            line(
                f,
                detail,
                start,
                format!(
                    "{passed}/{} passed   {}",
                    info.checks.len(),
                    failed.join(" · ")
                )
                .fg(p.text),
            );
        }
        if let Some(pos) = pos {
            line(
                f,
                detail,
                detail.height - 1,
                format!(
                    "{} · {} / {} bars held",
                    pos.source.to_uppercase(),
                    pos.bars_held,
                    holding_limit
                )
                .fg(p.text),
            );
        }
    } else {
        line(f, detail, 0, "Select a streamed symbol with ↑↓".fg(p.sub));
    }

    let history = panel(
        f,
        p,
        Rect::new(a.x, top.bottom() - 1, a.width, history_h),
        "DECISION HISTORY · UTC",
    );
    if feed.decisions.is_empty() {
        line(
            f,
            history,
            0,
            "No decisions recorded this session".fg(p.sub),
        );
    }
    for (i, event) in feed
        .decisions
        .iter()
        .skip(app.scroll)
        .take(history.height as usize)
        .enumerate()
    {
        line(
            f,
            history,
            i as u16,
            Line::from(vec![
                format!("{}  ", stamp_hms(event.at.saturating_mul(1000))).fg(p.sub),
                format!("{:<11}", event.symbol).fg(p.text),
                format!("{:<11}", event.status.to_uppercase()).fg(color(p, &event.status)),
                summary(&event.reason, history.width.saturating_sub(32)).fg(p.text),
            ]),
        );
    }
}
