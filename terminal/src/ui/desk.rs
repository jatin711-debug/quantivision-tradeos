use super::*;
use ratatui::widgets::canvas::{Canvas, Line as Stroke};

pub(super) fn draw(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    if app.grid_mode {
        draw_grid(f, p, a, app);
        return;
    }
    if app.expanded {
        chart::draw(f, p, a, app);
        return;
    }
    let mut top = a;
    if a.height >= 18 {
        let h = (a.height / 4).clamp(5, 10);
        top.height -= h - 1;
        let bottom = Rect::new(a.x, a.bottom() - h, a.width, h);
        if a.width >= 80 {
            let split = a.width * 3 / 5;
            positions(
                f,
                p,
                Rect {
                    width: split + 1,
                    ..bottom
                },
                app,
            );
            trades(
                f,
                p,
                Rect::new(a.x + split, bottom.y, a.width - split, h),
                app,
            );
        } else {
            positions(f, p, bottom, app);
        }
    }
    let mut center = top;
    if a.width >= 76 {
        let w = (a.width / 5).clamp(18, 26);
        let side = panel(f, p, Rect { width: w, ..top }, "WATCHLIST");
        watchlist(f, p, side, app);
        center.x += w - 1;
        center.width -= w - 1;
    }
    if a.width >= 80 {
        let w = (a.width / 6).clamp(18, 26);
        let side = panel(f, p, Rect::new(a.right() - w, a.y, w, top.height), "RISK");
        risk(f, p, side, app);
        center.width -= w - 1;
    }
    chart::draw(f, p, center, app);
}

fn draw_grid(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let half_w = a.width / 2;
    let half_h = a.height / 2;
    let quadrants = [
        Rect::new(a.x, a.y, half_w + 1, half_h + 1),
        Rect::new(a.x + half_w, a.y, a.width - half_w, half_h + 1),
        Rect::new(a.x, a.y + half_h, half_w + 1, a.height - half_h),
        Rect::new(
            a.x + half_w,
            a.y + half_h,
            a.width - half_w,
            a.height - half_h,
        ),
    ];
    let mut syms: Vec<String> = vec![app.key.symbol.clone()];
    for s in app.symbols() {
        if syms.len() >= 4 {
            break;
        }
        if !syms.contains(s) {
            syms.push(s.clone());
        }
    }
    for (idx, rect) in quadrants.into_iter().enumerate() {
        let Some(sym) = syms.get(idx) else {
            let inner = panel(f, p, rect, "EMPTY SLOT");
            line(f, inner, 0, "Add symbols to watchlist".fg(p.sub));
            continue;
        };
        let is_active = sym == &app.key.symbol;
        let border = if is_active { p.gold } else { p.rule };
        let inner = panel_accent(f, p, rect, &format!("{sym} · MATRIX"), border);
        if inner.height < 3 || inner.width < 12 {
            continue;
        }
        let quote = app.feed.as_ref().and_then(|s| s.coins.get(sym));
        let bars: &[Candle] = if is_active && !app.bars.is_empty() {
            &app.bars
        } else if let Some(q) = quote {
            &q.candles
        } else {
            &[]
        };
        if let Some(q) = quote {
            let sig_col = match q.signal_direction.as_str() {
                "BUY" => p.green,
                "SELL" => p.red,
                _ => p.sub,
            };
            line(
                f,
                inner,
                0,
                Line::from(vec![
                    px(q.price).fg(p.white).bold(),
                    format!(" {:+.2}%  ", q.change_pct).fg(p.sign(q.change_pct)),
                    q.signal_direction.as_str().fg(sig_col),
                    if q.indicators.initialized {
                        format!("  RSI {:.0}", q.indicators.rsi_14).fg(p.sub)
                    } else {
                        "".fg(p.sub)
                    },
                ]),
            );
        } else {
            line(f, inner, 0, "No live quote".fg(p.sub));
        }
        if bars.len() >= 2 && inner.height >= 3 {
            let take = (inner.width as usize).max(12).min(bars.len());
            let slice = &bars[bars.len() - take..];
            let lo = slice.iter().map(|b| b.low).fold(f64::INFINITY, f64::min);
            let hi = slice
                .iter()
                .map(|b| b.high)
                .fold(f64::NEG_INFINITY, f64::max);
            let pad = ((hi - lo) * 0.08).max(hi.abs() * 1e-5).max(1e-9);
            let color = p.sign(slice.last().unwrap().close - slice[0].close);
            let plot = Rect::new(inner.x, inner.y + 1, inner.width, inner.height - 1);
            let canvas = Canvas::default()
                .background_color(p.bg)
                .x_bounds([0.0, (slice.len() - 1).max(1) as f64])
                .y_bounds([lo - pad, hi + pad])
                .paint(|ctx| {
                    for (i, w) in slice.windows(2).enumerate() {
                        ctx.draw(&Stroke::new(
                            i as f64,
                            w[0].close,
                            (i + 1) as f64,
                            w[1].close,
                            color,
                        ));
                    }
                });
            f.render_widget(canvas, plot);
        }
    }
}

pub(super) fn ledger(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let rows = app.feed.as_ref().map_or(0, Snapshot::position_count);
    let h = (rows as u16 + 4).clamp(6, a.height / 2);
    positions(f, p, Rect { height: h, ..a }, app);
    trades(
        f,
        p,
        Rect::new(a.x, a.y + h - 1, a.width, a.height - h + 1),
        app,
    );
}

fn watchlist(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let rows = (a.height.saturating_sub(7)).max(3);
    let first = (app.selected_index() + 1).saturating_sub(rows as usize);
    let mut n = 0;
    if let Some(s) = &app.feed {
        for (symbol, q) in s.coins.iter().skip(first).take(rows as usize) {
            let selected = symbol == &app.key.symbol;
            let name = symbol.strip_suffix("USDT").unwrap_or(symbol);
            let prefix = if selected { "▸" } else { " " };
            if selected {
                f.buffer_mut().set_style(
                    Rect::new(a.x, a.y + n, a.width, 1),
                    Style::new().bg(p.strip).bold(),
                );
            }
            let price = if a.width >= 18 {
                px(q.price)
            } else {
                compact(q.price)
            };
            pair(
                f,
                p,
                a,
                n,
                &format!("{prefix} {name}"),
                &price,
                if quote_is_old(app, q) {
                    p.gold
                } else if selected {
                    p.white
                } else {
                    p.sign(q.change_pct)
                },
            );
            n += 1;
        }
    }
    if n == 0 {
        line(f, a, 0, "Waiting…".fg(p.sub));
        n = 1;
    }
    let y = if a.height >= 16 { n + 2 } else { n + 1 };
    line(
        f,
        a,
        y,
        format!("SIGNALS · {}", app.key.interval).fg(p.white).bold(),
    );
    let ind = &app.indicators;
    if !ind.initialized {
        line(f, a, y + 1, "Warming up".fg(p.sub));
        return;
    }
    pair(
        f,
        p,
        a,
        y + 1,
        "RSI 14",
        &format!("{:.1}", ind.rsi_14),
        p.text,
    );
    pair(
        f,
        p,
        a,
        y + 2,
        "ATR 14",
        &qty((ind.atr_14 * 10000.0).round() / 10000.0),
        p.text,
    );
    pair(
        f,
        p,
        a,
        y + 3,
        "SqzMom",
        &format!("{:+.2}", ind.squeeze_momentum),
        p.sign(ind.squeeze_momentum),
    );
    pair(
        f,
        p,
        a,
        y + 4,
        "BB/KC",
        if ind.squeeze_on { "ON" } else { "OFF" },
        if ind.squeeze_on { p.gold } else { p.sub },
    );
    if a.height > y + 7 {
        line(f, a, y + 6, "REGIME".fg(p.white).bold());
        line(
            f,
            a,
            y + 7,
            ind.regime.replace('_', " ").to_uppercase().fg(p.sub),
        );
    }
}

pub(super) fn meter(f: &mut Frame, p: Palette, a: Rect, row: u16, ratio: f64, color: Color) {
    let count = (f64::from(a.width) * ratio.clamp(0.0, 1.0)).round() as usize;
    line(
        f,
        a,
        row,
        Line::from(vec![
            "━".repeat(count).fg(color),
            "─"
                .repeat((a.width as usize).saturating_sub(count))
                .fg(p.rule),
        ]),
    );
}

pub(super) fn risk(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let Some(s) = &app.feed else {
        line(f, a, 0, "No snapshot".fg(p.sub));
        return;
    };
    let dd = s.drawdown_pct;
    let limit = s.max_drawdown_limit_pct;
    let exposure = if s.capital > 0.0 {
        Some(s.gross_exposure / s.capital)
    } else {
        None
    };
    pair(
        f,
        p,
        a,
        0,
        "DD",
        &format!("{dd:.2}%/{limit:.0}%"),
        if dd >= limit { p.red } else { p.text },
    );
    if limit > 0.0 {
        meter(f, p, a, 1, dd / limit, p.gold);
    }
    let exposure_label = exposure.map_or_else(|| "—".to_string(), |x| format!("{:.1}%", x * 100.0));
    pair(f, p, a, 2, "Gross", &exposure_label, p.text);
    meter(f, p, a, 3, exposure.unwrap_or(0.0), p.text);
    pair(
        f,
        p,
        a,
        4,
        "Day",
        &format!("{:+.2}%", s.daily_pnl_pct),
        p.sign(s.daily_pnl_pct),
    );
    pair(
        f,
        p,
        a,
        5,
        "Limit",
        &format!("-{:.1}%", s.max_daily_loss_limit_pct),
        p.sub,
    );
    if app.overlay == Some(Overlay::Risk) {
        pair(f, p, a, 7, "Equity", &num(s.capital, 2), p.text);
        pair(
            f,
            p,
            a,
            8,
            "Gross notional",
            &num(s.gross_exposure, 2),
            p.text,
        );
        pair(
            f,
            p,
            a,
            9,
            "Auto trading",
            if s.auto_trade_enabled { "ON" } else { "OFF" },
            p.text,
        );
        pair(
            f,
            p,
            a,
            10,
            "Kill switch",
            if s.kill_switch_active {
                "ACTIVE"
            } else {
                "INACTIVE"
            },
            if s.kill_switch_active { p.red } else { p.sub },
        );
        if s.kill_switch_active {
            line(f, a, 11, s.kill_switch_reason.as_str().fg(p.red));
        }
        return;
    }
    let y = if a.height >= 16 { 8 } else { 7 };
    line(f, a, y, "LEVELS".fg(p.white).bold());
    let i = &app.indicators;
    if !i.initialized {
        line(f, a, y + 1, "—".fg(p.sub));
        return;
    }
    let trend = match i.smc_trend {
        1 => "▲ UP",
        -1 => "▼ DOWN",
        _ => "FLAT",
    };
    pair(f, p, a, y + 1, "SMC", trend, p.sign(i.smc_trend.into()));
    pair(f, p, a, y + 2, "VAH", &px(i.vp_vah), p.sub);
    pair(f, p, a, y + 3, "POC", &px(i.vp_poc), p.white);
    pair(f, p, a, y + 4, "VAL", &px(i.vp_val), p.sub);
    if a.height >= 18 {
        line(f, a, y + 6, "SIMULATION".fg(p.white).bold());
        pair(
            f,
            p,
            a,
            y + 7,
            "Auto",
            if s.auto_trade_enabled { "ON" } else { "OFF" },
            p.text,
        );
        pair(
            f,
            p,
            a,
            y + 8,
            "Halt",
            if s.kill_switch_active { "YES" } else { "NO" },
            if s.kill_switch_active { p.red } else { p.sub },
        );
    }
}

fn fill_time(value: &str) -> &str {
    value
        .rsplit(['T', ' '])
        .next()
        .and_then(|v| v.get(..8))
        .unwrap_or("—")
}

fn origin(source: &str) -> &str {
    match source {
        "auto" => "AUTO",
        "manual" => "MANUAL",
        _ => "UNKNOWN",
    }
}

fn positions(f: &mut Frame, p: Palette, area: Rect, app: &App) {
    let expanded = app.overlay == Some(Overlay::Ledger);
    let count = app.feed.as_ref().map_or(0, Snapshot::position_count);
    let title = if expanded {
        format!("POSITIONS · {count}")
    } else if count > area.height.saturating_sub(3) as usize {
        format!("POSITIONS · {count} · p for all")
    } else {
        "POSITIONS".into()
    };
    let a = panel(f, p, area, &title);
    let wide = a.width >= 60;
    let stops = a.width >= 83;
    let mut label = format!("{:<10} {:<5} {:>9}", "SYMBOL", "SIDE", "QTY");
    if wide {
        label += &format!(" {:>10} {:>10}", "ENTRY", "MARK");
    }
    label += &format!(" {:>10}", "uPNL");
    if stops {
        label += "   SL / TP";
    }
    line(f, a, 0, label.fg(p.sub));
    let Some(feed) = &app.feed else {
        line(f, a, 1, "No account snapshot".fg(p.sub));
        return;
    };
    if count == 0 {
        line(f, a, 1, "Flat · no open positions".fg(p.sub));
        return;
    }
    let selected = app.scroll.min(count - 1);
    let limit = (a.height.saturating_sub(1 + u16::from(expanded))) as usize;
    let first = (selected + 1).saturating_sub(limit);
    let positions = feed
        .coins
        .iter()
        .flat_map(|(sym, q)| q.positions.iter().map(move |pos| (sym, q, pos)));
    for (index, (sym, q, pos)) in positions.enumerate().skip(first).take(limit) {
        let row = (index - first + 1) as u16;
        if expanded && index == selected {
            f.buffer_mut().set_style(
                Rect::new(a.x, a.y + row, a.width, 1),
                Style::new().bg(p.strip),
            );
            let protection = if stops {
                String::new()
            } else {
                format!(
                    "Stop {}  Target {}  ",
                    px(pos.stop_loss),
                    px(pos.take_profit)
                )
            };
            line(
                f,
                a,
                a.height.saturating_sub(1),
                format!(
                    "{protection}{}  {}  {} bars",
                    origin(&pos.source),
                    fill_time(&pos.entry_time),
                    pos.bars_held
                )
                .fg(p.gold),
            );
        }
        let mut prefix = format!("{sym:<10} {:<5} {:>9}", pos.side, qty(pos.size));
        if wide {
            prefix += &format!(" {:>10} {:>10}", px(pos.entry_price), px(q.price));
        }
        let mut spans = vec![
            prefix.fg(p.text),
            format!(" {:+10.2}", pos.unrealized_pnl).fg(p.sign(pos.unrealized_pnl)),
        ];
        if stops {
            spans.push(format!("   {} / {}", px(pos.stop_loss), px(pos.take_profit)).fg(p.sub));
        }
        line(f, a, row, Line::from(spans));
    }
}

fn trades(f: &mut Frame, p: Palette, area: Rect, app: &App) {
    let expanded = app.overlay == Some(Overlay::Ledger);
    let count = app.feed.as_ref().map_or(0, |s| s.trades.len());
    let title = if expanded {
        format!("CLOSED TRADES · {count} RECEIVED")
    } else {
        "CLOSED TRADES".into()
    };
    let a = panel(f, p, area, &title);
    let mut label = "TIME   SYMBOL   SIDE".to_owned();
    let show_qty = a.width >= 70;
    if expanded {
        label = format!("{:<5}  {:<10} {:<5}", "UTC", "SYMBOL", "SIDE");
        if show_qty {
            label += &format!(" {:>9}", "QTY");
        }
        label += &format!(" {:>10} {:>10}", "ENTRY", "EXIT");
        if a.width >= 78 {
            label += &format!(" {:>8}", "FEES");
        }
        if a.width >= 98 {
            label += "  REASON";
        }
    }
    pair(f, p, a, 0, &label, "NET P&L", p.sub);
    let Some(s) = &app.feed else { return };
    if count == 0 {
        line(f, a, 1, "No closed trades".fg(p.sub));
        return;
    }
    let selected = app.scroll.min(count - 1);
    let limit = (a.height.saturating_sub(1 + if expanded { 2 } else { 0 })) as usize;
    let first = (selected + 1).saturating_sub(limit);
    for (i, tr) in s.trades.iter().enumerate().skip(first).take(limit) {
        let row = (i - first + 1) as u16;
        let time = tr
            .time
            .rsplit(['T', ' '])
            .next()
            .and_then(|s| s.get(..5))
            .unwrap_or("—");
        let symbol = tr.symbol.strip_suffix("USDT").unwrap_or(&tr.symbol);
        let mut label = format!("{time}  {symbol:<8} {}", tr.side);
        if expanded {
            label = format!("{time}  {:<10} {:<5}", tr.symbol, tr.side);
            if show_qty {
                label += &format!(" {:>9}", qty(tr.size));
            }
            label += &format!(" {:>10} {:>10}", px(tr.entry_price), px(tr.exit_price));
            if a.width >= 78 {
                label += &format!(" {:>8.2}", tr.fees);
            }
            if a.width >= 98 {
                label += &format!("  {}", tr.reason);
            }
            if i == selected {
                f.buffer_mut().set_style(
                    Rect::new(a.x, a.y + row, a.width, 1),
                    Style::new().bg(p.strip),
                );
                let bars = if tr.source == "unknown" || tr.source.is_empty() {
                    String::new()
                } else {
                    format!("  {} bars", tr.bars_held)
                };
                line(
                    f,
                    a,
                    a.height.saturating_sub(2),
                    format!(
                        "{}  {} → {} UTC{bars}",
                        origin(&tr.source),
                        fill_time(&tr.entry_time),
                        fill_time(&tr.time)
                    )
                    .fg(p.text),
                );
                if a.width < 98 {
                    let size = if show_qty {
                        String::new()
                    } else {
                        format!("Qty {}    ", qty(tr.size))
                    };
                    line(
                        f,
                        a,
                        a.height.saturating_sub(1),
                        format!("{size}Fees {:.2}    {}", tr.fees, tr.reason).fg(p.gold),
                    );
                } else {
                    let reason = if tr.entry_reason.is_empty() {
                        "Unavailable"
                    } else {
                        &tr.entry_reason
                    };
                    line(
                        f,
                        a,
                        a.height.saturating_sub(1),
                        format!("Entry · {reason}").fg(p.gold),
                    );
                }
            }
        }
        pair(
            f,
            p,
            a,
            row,
            &label,
            &format!("{:+.2}", tr.pnl),
            p.sign(tr.pnl),
        );
    }
}
