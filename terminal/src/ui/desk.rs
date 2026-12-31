use super::*;

pub(super) fn draw(f: &mut Frame, a: Rect, app: &App) {
    if app.expanded {
        chart::draw(f, a, app);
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
                Rect {
                    width: split + 1,
                    ..bottom
                },
                app,
            );
            trades(f, Rect::new(a.x + split, bottom.y, a.width - split, h), app);
        } else {
            positions(f, bottom, app);
        }
    }
    let mut center = top;
    if a.width >= 76 {
        let w = (a.width / 5).clamp(18, 26);
        let side = panel(f, Rect { width: w, ..top }, "WATCHLIST");
        watchlist(f, side, app);
        center.x += w - 1;
        center.width -= w - 1;
    }
    if a.width >= 80 {
        let w = (a.width / 6).clamp(18, 26);
        let side = panel(f, Rect::new(a.right() - w, a.y, w, top.height), "RISK");
        risk(f, side, app);
        center.width -= w - 1;
    }
    chart::draw(f, center, app);
}

pub(super) fn ledger(f: &mut Frame, a: Rect, app: &App) {
    let rows = app.feed.as_ref().map_or(0, Snapshot::position_count);
    let h = (rows as u16 + 4).clamp(6, a.height / 2);
    positions(f, Rect { height: h, ..a }, app);
    trades(
        f,
        Rect::new(a.x, a.y + h - 1, a.width, a.height - h + 1),
        app,
    );
}

fn watchlist(f: &mut Frame, a: Rect, app: &App) {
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
                    Style::new().bg(STRIP).bold(),
                );
            }
            let price = if a.width >= 18 {
                px(q.price)
            } else {
                compact(q.price)
            };
            pair(
                f,
                a,
                n,
                &format!("{prefix} {name}"),
                &price,
                if quote_is_old(app, q) {
                    GOLD
                } else if selected {
                    WHITE
                } else {
                    sign(q.change_pct)
                },
            );
            n += 1;
        }
    }
    if n == 0 {
        line(f, a, 0, "Waiting…".fg(SUB));
        n = 1;
    }
    let y = if a.height >= 16 { n + 2 } else { n + 1 };
    line(
        f,
        a,
        y,
        format!("SIGNALS · {}", app.key.interval).fg(WHITE).bold(),
    );
    let ind = &app.indicators;
    if !ind.initialized {
        line(f, a, y + 1, "Warming up".fg(SUB));
        return;
    }
    pair(f, a, y + 1, "RSI 14", &format!("{:.1}", ind.rsi_14), TEXT);
    pair(
        f,
        a,
        y + 2,
        "ATR 14",
        &qty((ind.atr_14 * 10000.0).round() / 10000.0),
        TEXT,
    );
    pair(
        f,
        a,
        y + 3,
        "SqzMom",
        &format!("{:+.2}", ind.squeeze_momentum),
        sign(ind.squeeze_momentum),
    );
    pair(
        f,
        a,
        y + 4,
        "BB/KC",
        if ind.squeeze_on { "ON" } else { "OFF" },
        if ind.squeeze_on { GOLD } else { SUB },
    );
    if a.height > y + 7 {
        line(f, a, y + 6, "REGIME".fg(WHITE).bold());
        line(
            f,
            a,
            y + 7,
            ind.regime.replace('_', " ").to_uppercase().fg(SUB),
        );
    }
}

fn meter(f: &mut Frame, a: Rect, row: u16, ratio: f64, color: Color) {
    let count = (f64::from(a.width) * ratio.clamp(0.0, 1.0)).round() as usize;
    line(
        f,
        a,
        row,
        Line::from(vec![
            "━".repeat(count).fg(color),
            "─".repeat(a.width as usize - count).fg(RULE),
        ]),
    );
}

pub(super) fn risk(f: &mut Frame, a: Rect, app: &App) {
    let Some(s) = &app.feed else {
        line(f, a, 0, "No snapshot".fg(SUB));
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
        a,
        0,
        "DD",
        &format!("{dd:.2}%/{limit:.0}%"),
        if dd >= limit { RED } else { TEXT },
    );
    if limit > 0.0 {
        meter(f, a, 1, dd / limit, GOLD);
    }
    let exposure_label = exposure.map_or_else(|| "—".to_string(), |x| format!("{:.1}%", x * 100.0));
    pair(f, a, 2, "Gross", &exposure_label, TEXT);
    meter(f, a, 3, exposure.unwrap_or(0.0), TEXT);
    pair(
        f,
        a,
        4,
        "Day",
        &format!("{:+.2}%", s.daily_pnl_pct),
        sign(s.daily_pnl_pct),
    );
    pair(
        f,
        a,
        5,
        "Limit",
        &format!("-{:.1}%", s.max_daily_loss_limit_pct),
        SUB,
    );
    if app.overlay == Some(Overlay::Risk) {
        pair(f, a, 7, "Equity", &num(s.capital, 2), TEXT);
        pair(f, a, 8, "Gross notional", &num(s.gross_exposure, 2), TEXT);
        pair(
            f,
            a,
            9,
            "Auto trading",
            if s.auto_trade_enabled { "ON" } else { "OFF" },
            TEXT,
        );
        pair(
            f,
            a,
            10,
            "Kill switch",
            if s.kill_switch_active {
                "ACTIVE"
            } else {
                "INACTIVE"
            },
            if s.kill_switch_active { RED } else { SUB },
        );
        if s.kill_switch_active {
            line(f, a, 11, s.kill_switch_reason.as_str().fg(RED));
        }
        return;
    }
    let y = if a.height >= 16 { 8 } else { 7 };
    line(f, a, y, "LEVELS".fg(WHITE).bold());
    let i = &app.indicators;
    if !i.initialized {
        line(f, a, y + 1, "—".fg(SUB));
        return;
    }
    let trend = match i.smc_trend {
        1 => "▲ UP",
        -1 => "▼ DOWN",
        _ => "FLAT",
    };
    pair(f, a, y + 1, "SMC", trend, sign(i.smc_trend.into()));
    pair(f, a, y + 2, "VAH", &px(i.vp_vah), SUB);
    pair(f, a, y + 3, "POC", &px(i.vp_poc), WHITE);
    pair(f, a, y + 4, "VAL", &px(i.vp_val), SUB);
    if a.height >= 18 {
        line(f, a, y + 6, "SIMULATION".fg(WHITE).bold());
        pair(
            f,
            a,
            y + 7,
            "Auto",
            if s.auto_trade_enabled { "ON" } else { "OFF" },
            TEXT,
        );
        pair(
            f,
            a,
            y + 8,
            "Halt",
            if s.kill_switch_active { "YES" } else { "NO" },
            if s.kill_switch_active { RED } else { SUB },
        );
    }
}

fn positions(f: &mut Frame, area: Rect, app: &App) {
    let expanded = app.overlay == Some(Overlay::Ledger);
    let count = app.feed.as_ref().map_or(0, Snapshot::position_count);
    let title = if expanded {
        format!("POSITIONS · {count}")
    } else if count > area.height.saturating_sub(3) as usize {
        format!("POSITIONS · {count} · p for all")
    } else {
        "POSITIONS".into()
    };
    let a = panel(f, area, &title);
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
    line(f, a, 0, label.fg(SUB));
    let Some(feed) = &app.feed else {
        line(f, a, 1, "No account snapshot".fg(SUB));
        return;
    };
    if count == 0 {
        line(f, a, 1, "Flat · no open positions".fg(SUB));
        return;
    }
    let selected = app.scroll.min(count - 1);
    let limit = (a.height - 1 - u16::from(expanded && !stops)) as usize;
    let first = (selected + 1).saturating_sub(limit);
    let positions = feed
        .coins
        .iter()
        .flat_map(|(sym, q)| q.positions.iter().map(move |p| (sym, q, p)));
    for (index, (sym, q, p)) in positions.enumerate().skip(first).take(limit) {
        let row = (index - first + 1) as u16;
        if expanded && index == selected {
            f.buffer_mut().set_style(
                Rect::new(a.x, a.y + row, a.width, 1),
                Style::new().bg(STRIP),
            );
            if !stops {
                line(
                    f,
                    a,
                    a.height - 1,
                    format!("Stop {}    Target {}", px(p.stop_loss), px(p.take_profit)).fg(GOLD),
                );
            }
        }
        let mut prefix = format!("{sym:<10} {:<5} {:>9}", p.side, qty(p.size));
        if wide {
            prefix += &format!(" {:>10} {:>10}", px(p.entry_price), px(q.price));
        }
        let mut spans = vec![
            prefix.fg(TEXT),
            format!(" {:+10.2}", p.unrealized_pnl).fg(sign(p.unrealized_pnl)),
        ];
        if stops {
            spans.push(format!("   {} / {}", px(p.stop_loss), px(p.take_profit)).fg(SUB));
        }
        line(f, a, row, Line::from(spans));
    }
}

fn trades(f: &mut Frame, area: Rect, app: &App) {
    let expanded = app.overlay == Some(Overlay::Ledger);
    let count = app.feed.as_ref().map_or(0, |s| s.trades.len());
    let title = if expanded {
        format!("CLOSED TRADES · {count} RECEIVED")
    } else {
        "CLOSED TRADES".into()
    };
    let a = panel(f, area, &title);
    let mut label = "TIME   SYMBOL   SIDE".to_owned();
    // At 64 columns keep both prices and P&L intact. The selected row's
    // quantity moves to the detail line with its fees and exit reason.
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
    pair(f, a, 0, &label, "NET P&L", SUB);
    let Some(s) = &app.feed else { return };
    if count == 0 {
        line(f, a, 1, "No closed trades".fg(SUB));
        return;
    }
    let selected = app.scroll.min(count - 1);
    let limit = (a.height - 1 - u16::from(expanded && a.width < 98)) as usize;
    let first = (selected + 1).saturating_sub(limit);
    for (i, tr) in s.trades.iter().enumerate().skip(first).take(limit) {
        let row = (i - first + 1) as u16;
        // New paper fills carry HH:MM:SS. Persisted records may be ISO dates.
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
                    Style::new().bg(STRIP),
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
                        a.height - 1,
                        format!("{size}Fees {:.2}    {}", tr.fees, tr.reason).fg(GOLD),
                    );
                }
            }
        }
        pair(f, a, row, &label, &format!("{:+.2}", tr.pnl), sign(tr.pnl));
    }
}
