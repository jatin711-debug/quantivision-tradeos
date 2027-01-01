use super::*;
use ratatui::{
    layout::Constraint,
    widgets::{Cell, Row, Sparkline, Table, Wrap},
};

fn message(f: &mut Frame, p: Palette, a: Rect, title: &str, text: &str, color: Color) {
    line(f, a, 1, title.fg(color).bold());
    if a.height > 4 {
        let body = a.inner(Margin::new(0, 3));
        f.render_widget(
            Paragraph::new(text).wrap(Wrap { trim: true }).fg(p.sub),
            body,
        );
    }
}

fn spark(f: &mut Frame, p: Palette, a: Rect, values: impl Iterator<Item = f64>) {
    let data: Vec<_> = values.collect();
    if a.is_empty() || data.is_empty() {
        return;
    }
    let low = data.iter().copied().fold(f64::INFINITY, f64::min);
    let high = data.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let n = data.len().min(a.width as usize);
    let points = (0..n).map(|i| {
        let v = data[i * (data.len() - 1) / (n - 1).max(1)];
        if high == low {
            500
        } else {
            ((v - low) / (high - low) * 950.0) as u64 + 50
        }
    });
    let color = p.sign(data.last().unwrap() - data[0]);
    f.render_widget(Sparkline::default().data(points).max(1000).style(color), a);
}

fn mini_spark(bars: &[Candle], width: usize) -> String {
    const BLOCKS: [char; 8] = ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'];
    if bars.is_empty() || width == 0 {
        return "—".into();
    }
    let slice = &bars[bars.len().saturating_sub(width)..];
    let lo = slice.iter().map(|b| b.close).fold(f64::INFINITY, f64::min);
    let hi = slice
        .iter()
        .map(|b| b.close)
        .fold(f64::NEG_INFINITY, f64::max);
    let span = hi - lo;
    slice
        .iter()
        .map(|b| {
            if span <= 1e-12 {
                BLOCKS[3]
            } else {
                let idx = (((b.close - lo) / span) * 7.0).round().clamp(0.0, 7.0) as usize;
                BLOCKS[idx]
            }
        })
        .collect()
}

pub(super) fn markets(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let Some(feed) = &app.feed else {
        let inner = panel(f, p, a, "MARKETS");
        message(
            f,
            p,
            inner,
            "No market snapshot",
            "Waiting for the dashboard feed. Use --demo to try the terminal offline.",
            p.gold,
        );
        return;
    };
    let h = (a.height * 2 / 3).max(9);
    let top = panel(
        f,
        p,
        Rect { height: h, ..a },
        &format!("MARKETS · SORT {}", app.market_sort.label()),
    );
    let mut headers = vec!["SYMBOL", "LAST", "CHANGE", "SIGNAL", "RSI", "REGIME"];
    let mut widths = if top.width < 68 {
        vec![12, 11, 8, 6, 5, 13]
    } else {
        vec![12, 12, 10, 8, 6, 15]
    };
    if top.width >= 82 {
        headers.push("TREND");
        widths.push(10);
    }
    if top.width >= 94 {
        headers.push("ATR");
        widths.push(10);
    }
    if top.width >= 110 {
        headers.push("BAR UTC");
        widths.push(13);
    }
    if top.width >= 124 {
        headers.push("POS");
        widths.push(6);
    }
    let ordered = app.sorted_market_symbols();
    let size = top.height.saturating_sub(1) as usize;
    let first = (app.selected_index() + 1).saturating_sub(size);
    let rows = ordered.iter().skip(first).take(size).filter_map(|name| {
        let q = feed.coins.get(name)?;
        let i = &q.indicators;
        let selected = *name == app.key.symbol;
        let mut cells = vec![
            Cell::from(format!("{} {name}", if selected { "▸" } else { " " })),
            Cell::from(px(q.price)),
            if q.price > 0.0 {
                Cell::from(format!("{:+.2}%", q.change_pct)).fg(p.sign(q.change_pct))
            } else {
                Cell::from("—")
            },
            if q.price <= 0.0 {
                Cell::from("—")
            } else if quote_is_old(app, q) {
                Cell::from("OLD").fg(p.gold)
            } else {
                let col = match q.signal_direction.as_str() {
                    "BUY" => p.green,
                    "SELL" => p.red,
                    _ => p.text,
                };
                Cell::from(q.signal_direction.as_str()).fg(col)
            },
            Cell::from(if i.initialized {
                format!("{:.1}", i.rsi_14)
            } else {
                "—".into()
            }),
            Cell::from(i.regime.replace('_', " ").to_uppercase()),
        ];
        if top.width >= 82 {
            let trend = mini_spark(&q.candles, 10);
            cells.push(Cell::from(trend).fg(p.sign(q.change_pct)));
        }
        if top.width >= 94 {
            cells.push(Cell::from(if i.initialized {
                px(i.atr_14)
            } else {
                "—".into()
            }));
        }
        if top.width >= 110 {
            cells.push(Cell::from(q.candles.last().map_or_else(
                || "—".into(),
                |b| format!("{} {}", stamp(b.timestamp, true), stamp(b.timestamp, false)),
            )));
        }
        if top.width >= 124 {
            cells.push(Cell::from(
                q.positions.first().map_or("—", |pos| pos.side.as_str()),
            ));
        }
        let row = Row::new(cells);
        Some(if selected {
            row.bg(p.strip).fg(p.white).bold()
        } else {
            row
        })
    });
    let table = Table::new(rows, widths.into_iter().map(Constraint::Length))
        .column_spacing(1)
        .header(Row::new(headers).fg(p.sub));
    f.render_widget(table, top);
    let bottom = panel(
        f,
        p,
        Rect::new(a.x, a.y + h - 1, a.width, a.height - h + 1),
        &format!(
            "{} · {} FEED · CHANGE SINCE FEED START",
            app.key.symbol,
            app.key.market.native_interval()
        ),
    );
    if let Some(q) = app.quote().filter(|q| !q.candles.is_empty()) {
        let n = q.candles.len().min(bottom.width as usize);
        spark(
            f,
            p,
            bottom,
            q.candles.iter().rev().take(n).rev().map(|b| b.close),
        );
    } else {
        line(
            f,
            bottom,
            0,
            "No streamed candles for this symbol".fg(p.sub),
        );
    }
}

pub(super) fn depth(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let d = &app.depth;
    if let Some(err) = &d.error
        && d.bids.is_empty()
        && d.asks.is_empty()
    {
        let body = panel(f, p, a, &format!("L2 DEPTH · {}", app.key.symbol));
        message(f, p, body, "L2 Orderbook Standby", err, p.gold);
        return;
    }
    let wide = a.width >= 84;
    let (book_rect, tape_rect) = if wide {
        let left_w = a.width * 3 / 5;
        (
            Rect::new(a.x, a.y, left_w + 1, a.height),
            Rect::new(a.x + left_w, a.y, a.width - left_w, a.height),
        )
    } else {
        let top_h = (a.height * 3 / 5).max(8);
        (
            Rect::new(a.x, a.y, a.width, top_h + 1),
            Rect::new(a.x, a.y + top_h, a.width, a.height.saturating_sub(top_h)),
        )
    };

    // Left/Top: L2 Orderbook Ladder
    let book = panel(
        f,
        p,
        book_rect,
        &format!(
            "ORDERBOOK L2 · {} · SPREAD {:.2} bps",
            app.key.symbol,
            d.spread_bps()
        ),
    );
    if d.bids.is_empty() && d.asks.is_empty() {
        message(
            f,
            p,
            book,
            "Connecting to Binance L2 stream…",
            "Streaming 20-level orderbook (@depth20@100ms) and live @aggTrade tape directly in Rust.",
            p.sub,
        );
    } else if book.height >= 5 {
        // OFI Imbalance meter on row 0
        let ofi_ratio = ((d.ofi + 1.0) * 0.5).clamp(0.0, 1.0);
        let ofi_label = format!("OFI {:+.2}", d.ofi);
        let bar_w = book.width.saturating_sub(ofi_label.len() as u16 + 12) as usize;
        let bid_cells = (bar_w as f64 * ofi_ratio).round() as usize;
        let ask_cells = bar_w.saturating_sub(bid_cells);
        line(
            f,
            book,
            0,
            Line::from(vec![
                "BID ".fg(p.green).bold(),
                "█".repeat(bid_cells).fg(p.green),
                "█".repeat(ask_cells).fg(p.red),
                " ASK  ".fg(p.red).bold(),
                ofi_label.fg(p.sign(d.ofi)).bold(),
            ]),
        );
        line(
            f,
            book,
            1,
            format!("{:<14} {:>10} {:>10}  DEPTH", "PRICE", "SIZE", "CUMUL").fg(p.sub),
        );

        let avail = book.height.saturating_sub(3) as usize;
        let levels = (avail / 2).clamp(1, 15);
        let asks: Vec<&BookLevel> = d.asks.iter().take(levels).collect();
        let bids: Vec<&BookLevel> = d.bids.iter().take(levels).collect();
        let max_cum = asks
            .iter()
            .map(|l| l.qty)
            .sum::<f64>()
            .max(bids.iter().map(|l| l.qty).sum::<f64>())
            .max(1e-9);
        let bar_max = book.width.saturating_sub(38).max(4) as usize;

        // Compute cumulative asks from best ask outward, then display highest ask at top down to best ask
        let mut ask_rows: Vec<(f64, f64, f64)> = Vec::with_capacity(asks.len());
        let mut cum = 0.0;
        for lvl in &asks {
            cum += lvl.qty;
            ask_rows.push((lvl.price, lvl.qty, cum));
        }
        ask_rows.reverse();

        let mut row = 2u16;
        for (price, size, c) in ask_rows {
            let fill = ((c / max_cum) * bar_max as f64).round() as usize;
            line(
                f,
                book,
                row,
                Line::from(vec![
                    format!("{:<14}", px(price)).fg(p.red),
                    format!(" {:>10} {:>10}  ", qty(size), qty(c)).fg(p.text),
                    "▓".repeat(fill).fg(p.red),
                ]),
            );
            row += 1;
        }
        // Spread separator
        let mid = 0.5 * (d.best_bid() + d.best_ask());
        line(
            f,
            book,
            row,
            format!(
                "─── MID {}  ·  SPREAD {} ({:.2} bps) ───",
                px(mid),
                px((d.best_ask() - d.best_bid()).max(0.0)),
                d.spread_bps()
            )
            .fg(p.gold)
            .bold(),
        );
        row += 1;

        let mut cum_b = 0.0;
        for lvl in &bids {
            if row >= book.height {
                break;
            }
            cum_b += lvl.qty;
            let fill = ((cum_b / max_cum) * bar_max as f64).round() as usize;
            line(
                f,
                book,
                row,
                Line::from(vec![
                    format!("{:<14}", px(lvl.price)).fg(p.green),
                    format!(" {:>10} {:>10}  ", qty(lvl.qty), qty(cum_b)).fg(p.text),
                    "▓".repeat(fill).fg(p.green),
                ]),
            );
            row += 1;
        }
    }

    // Right/Bottom: Live Trade Tape
    let tape = panel(f, p, tape_rect, "LIVE TRADE TAPE");
    if tape.height < 2 {
        return;
    }
    line(
        f,
        tape,
        0,
        format!("{:<8} {:<4} {:>12} {:>9}", "UTC", "SIDE", "PRICE", "QTY").fg(p.sub),
    );
    if d.tape.is_empty() {
        line(f, tape, 1, "Waiting for trades…".fg(p.sub));
        return;
    }
    let avg_qty = d.tape.iter().map(|t| t.qty).sum::<f64>() / d.tape.len().max(1) as f64;
    for (idx, tr) in d
        .tape
        .iter()
        .take(tape.height.saturating_sub(1) as usize)
        .enumerate()
    {
        let (side, col) = if tr.buyer_is_maker {
            ("SELL", p.red)
        } else {
            ("BUY ", p.green)
        };
        let whale = if tr.qty > avg_qty * 2.5 { " ★" } else { "" };
        line(
            f,
            tape,
            idx as u16 + 1,
            Line::from(vec![
                format!("{} ", stamp_hms(tr.ts_ms)).fg(p.sub),
                format!("{side} ").fg(col).bold(),
                format!("{:>12} ", px(tr.price)).fg(p.white),
                format!("{:>9}", qty(tr.qty)).fg(p.text),
                whale.fg(p.gold).bold(),
            ]),
        );
    }
}

/// The ratio, and how likely it is to be more than luck.
fn sharpe(report: &Report) -> String {
    match report.sharpe_confidence_pct {
        Some(pct) => format!("{:.3} ({pct:.0}% > 0)", report.sharpe_ratio),
        None => format!("{:.3}", report.sharpe_ratio),
    }
}

pub(super) fn backtest(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let spec = &app.lab;
    let setup = panel(f, p, Rect { height: 5, ..a }, "BACKTEST SETUP");
    let scope = if spec.strategy.is_portfolio() {
        format!(
            "PORTFOLIO ({} SYMS)",
            spec.chart.market.default_portfolio().len()
        )
    } else {
        spec.chart.symbol.clone()
    };
    let params = format!(
        "{scope} · {} · {}d requested · {} bar limit",
        spec.chart.interval,
        spec.chart.days,
        spec.bars()
    );
    line(f, setup, 0, params.fg(p.white));
    line(
        f,
        setup,
        1,
        format!(
            "Strategy {}  ·  Initial equity $100,000",
            spec.strategy.name()
        )
        .fg(p.text),
    );
    line(
        f,
        setup,
        2,
        if app.demo {
            "DEMO · example only, no engine call".fg(p.gold)
        } else {
            "Engine data only · P toggles multi-asset portfolio backtest".fg(p.sub)
        },
    );
    let title = if app.demo {
        "EXAMPLE REPORT"
    } else {
        "RESULTS"
    };
    let body = panel(f, p, Rect::new(a.x, a.y + 4, a.width, a.height - 4), title);
    let report = match &app.report {
        Load::Idle => {
            message(
                f,
                p,
                body,
                if app.demo {
                    "Press Enter for sample results"
                } else {
                    "Press Enter to run a backtest"
                },
                "Use a to cycle strategies, P for multi-asset portfolio, t for interval and d for lookback.\nOr type /backtest btc 90d adaptive or /portfolio 90d ml and press Enter.",
                p.white,
            );
            return;
        }
        Load::Loading => {
            message(
                f,
                p,
                body,
                "Running on the dashboard…",
                "You can switch tabs while the engine runs.",
                p.gold,
            );
            return;
        }
        Load::Error(err) => {
            message(f, p, body, "Backtest failed", err, p.red);
            return;
        }
        Load::Ready(report) => report,
    };
    let width = (body.width / 2).saturating_sub(2).max(10);
    let left = Rect { width, ..body };
    let right_col = Rect {
        x: body.right().saturating_sub(width),
        width,
        ..body
    };
    pair(
        f,
        p,
        left,
        0,
        "Return",
        &format!("{:+.2}%", report.total_return_pct),
        p.sign(report.total_return_pct),
    );
    pair(
        f,
        p,
        left,
        1,
        "Max drawdown",
        &format!("{:.2}%", report.max_drawdown_pct),
        p.text,
    );
    pair(f, p, left, 2, "Sharpe", &sharpe(report), p.text);
    pair(
        f,
        p,
        right_col,
        0,
        "Trades",
        &report.total_trades.to_string(),
        p.text,
    );
    pair(
        f,
        p,
        right_col,
        1,
        "Win rate",
        &format!("{:.2}%", report.win_rate_pct),
        p.text,
    );
    if let Some(auc) = report.oos_avg_auc {
        pair(f, p, right_col, 2, "Mean AUC", &format!("{auc:.3}"), p.text);
        line(
            f,
            body,
            4,
            "OUT-OF-SAMPLE     RETURN     SHARPE    TRADES".fg(p.sub),
        );
        for (idx, fold) in report.folds.iter().enumerate() {
            line(
                f,
                body,
                idx as u16 + 5,
                format!(
                    "Fold {:<8}  {:+8.2}%  {:>8.3}   {:>7}",
                    idx + 1,
                    fold.oos_return_pct,
                    fold.oos_sharpe,
                    fold.oos_trades
                )
                .fg(p.text),
            );
        }
    } else if let Some(ic) = report.oos_avg_rank_ic {
        pair(
            f,
            p,
            right_col,
            2,
            "Rank IC",
            &format!("{ic:+.4}"),
            p.accent,
        );
        if let (Some(m), Some(t)) = (report.maker_fills, report.taker_fills) {
            pair(
                f,
                p,
                left,
                3,
                "Maker / Taker",
                &format!("{m} / {t}"),
                p.text,
            );
        }
        line(
            f,
            body,
            5,
            "OUT-OF-SAMPLE FOLDS   RETURN     SHARPE    RANK IC".fg(p.sub),
        );
        for (idx, fold) in report.folds.iter().take(4).enumerate() {
            line(
                f,
                body,
                idx as u16 + 6,
                format!(
                    "Fold {:<12}  {:+8.2}%  {:>8.3}   {:>+8.4}",
                    idx + 1,
                    fold.oos_return_pct,
                    fold.oos_sharpe,
                    fold.oos_rank_ic.unwrap_or(0.0)
                )
                .fg(p.text),
            );
        }
        if !report.pnl_by_symbol.is_empty() && body.height >= 12 {
            draw_attribution(f, p, body, 11, &report.pnl_by_symbol);
        }
    } else {
        if let Some(n) = report.bars_processed {
            pair(f, p, right_col, 2, "Bars processed", &n.to_string(), p.text);
        }
        if let Some(eq) = report.final_equity {
            pair(f, p, left, 3, "Final equity", &num(eq, 2), p.text);
        }
        if let Some(fees) = report.total_commissions {
            pair(f, p, right_col, 3, "Fees", &num(fees, 2), p.text);
        }
        if !report.pnl_by_symbol.is_empty() && body.height >= 10 {
            let attr_rows = (report.pnl_by_symbol.len() as u16 + 2).min(body.height / 2);
            draw_attribution(f, p, body, 5, &report.pnl_by_symbol);
            let eq_y = 5 + attr_rows;
            if !report.equity_curve.is_empty() && body.height > eq_y + 2 {
                line(
                    f,
                    body,
                    eq_y,
                    format!("EQUITY  ·  {} points", report.equity_curve.len()).fg(p.sub),
                );
                let graph = Rect::new(
                    body.x,
                    body.y + eq_y + 1,
                    body.width,
                    body.height.saturating_sub(eq_y + 1),
                );
                spark(f, p, graph, report.equity_curve.iter().map(|pt| pt.equity));
            }
        } else if !report.equity_curve.is_empty() && body.height >= 7 {
            line(
                f,
                body,
                5,
                format!("EQUITY  ·  last {} observations", report.equity_curve.len()).fg(p.sub),
            );
            let graph = Rect::new(
                body.x,
                body.y + 6,
                body.width,
                body.height.saturating_sub(6),
            );
            spark(f, p, graph, report.equity_curve.iter().map(|pt| pt.equity));
        }
    }
}

fn draw_attribution(
    f: &mut Frame,
    p: Palette,
    body: Rect,
    start_row: u16,
    pnl_by_symbol: &std::collections::BTreeMap<String, f64>,
) {
    line(
        f,
        body,
        start_row,
        "PNL ATTRIBUTION BY SYMBOL".fg(p.white).bold(),
    );
    let max_abs = pnl_by_symbol
        .values()
        .map(|v| v.abs())
        .fold(1.0f64, f64::max);
    let bar_w = body.width.saturating_sub(26).max(6) as usize;
    let mut entries: Vec<(&String, &f64)> = pnl_by_symbol.iter().collect();
    entries.sort_by(|a, b| b.1.partial_cmp(a.1).unwrap_or(std::cmp::Ordering::Equal));
    for (i, (sym, &pnl)) in entries.into_iter().enumerate() {
        let row = start_row + 1 + i as u16;
        if row >= body.height {
            break;
        }
        let fill = ((pnl.abs() / max_abs) * bar_w as f64).round() as usize;
        let col = p.sign(pnl);
        line(
            f,
            body,
            row,
            Line::from(vec![
                format!("{sym:<10} ").fg(p.text),
                format!("{:+10.2}  ", pnl).fg(col),
                "█".repeat(fill).fg(col),
            ]),
        );
    }
}

pub(super) fn alpaca(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let broker = match &app.broker {
        Load::Ready(b) => b,
        Load::Error(err) => {
            let body = panel(f, p, a, "ALPACA");
            message(f, p, body, "Account unavailable", err, p.red);
            return;
        }
        _ => {
            let body = panel(f, p, a, "ALPACA");
            message(
                f,
                p,
                body,
                "Loading account…",
                "Requesting a read-only account snapshot from the dashboard.",
                p.sub,
            );
            return;
        }
    };
    let Some(account) = broker.account.as_ref().filter(|_| broker.connected) else {
        let body = panel(f, p, a, "ALPACA");
        let reason = if !broker.error.is_empty() {
            &broker.error
        } else {
            &broker.reason
        };
        message(f, p, body, "Broker disconnected", reason, p.gold);
        return;
    };
    let top = panel(f, p, Rect { height: 5, ..a }, "ACCOUNT");
    let half = (top.width / 2).saturating_sub(2).max(10);
    let left = Rect { width: half, ..top };
    let right_col = Rect {
        x: top.right().saturating_sub(half),
        width: half,
        ..top
    };
    pair(f, p, left, 0, "Equity", &num(account.equity, 2), p.white);
    pair(f, p, left, 1, "Cash", &num(account.cash, 2), p.text);
    pair(
        f,
        p,
        right_col,
        0,
        "Day P&L",
        &format!("{:+.2}", account.day_pnl),
        p.sign(account.day_pnl),
    );
    pair(
        f,
        p,
        right_col,
        1,
        "Buying power",
        &num(account.buying_power, 2),
        p.text,
    );
    line(
        f,
        top,
        2,
        if account.trading_blocked {
            "Broker reports trading blocked".fg(p.red)
        } else {
            "Account snapshot · r to refresh".fg(p.sub)
        },
    );
    let split = (a.height.saturating_sub(4)) / 2;
    let positions = panel(
        f,
        p,
        Rect::new(a.x, a.y + 4, a.width, split + 1),
        &format!("POSITIONS · {}", broker.positions.len()),
    );
    let orders = panel(
        f,
        p,
        Rect::new(
            a.x,
            a.y + 4 + split,
            a.width,
            a.height.saturating_sub(4 + split),
        ),
        &format!("OPEN ORDERS · {}", broker.open_orders.len()),
    );
    let offset = |len: usize, h: u16| {
        app.scroll
            .min(len.saturating_sub(h.saturating_sub(1) as usize))
    };
    let widths = if positions.width < 71 {
        [9, 5, 9, 10, 10, 12]
    } else {
        [11, 8, 11, 12, 12, 12]
    }
    .map(Constraint::Length);
    let rows = broker
        .positions
        .iter()
        .skip(offset(broker.positions.len(), positions.height))
        .map(|pos| {
            Row::new(vec![
                Cell::from(pos.symbol.as_str()),
                Cell::from(pos.side.as_str()),
                Cell::from(qty(pos.qty)),
                Cell::from(px(pos.avg_entry_price)),
                Cell::from(px(pos.current_price)),
                Cell::from(format!("{:+.2}", pos.unrealized_pl)).fg(p.sign(pos.unrealized_pl)),
            ])
        });
    let table = Table::new(rows, widths)
        .header(Row::new(["SYMBOL", "SIDE", "QTY", "ENTRY", "MARK", "uPNL"]).fg(p.sub));
    f.render_widget(table, positions);
    let rows = broker
        .open_orders
        .iter()
        .skip(offset(broker.open_orders.len(), orders.height))
        .map(|o| {
            Row::new([
                o.symbol.clone(),
                o.side.clone(),
                qty(o.qty),
                o.order_type.clone(),
                o.limit_price.map_or_else(|| "—".into(), px),
                o.status.clone(),
            ])
        });
    let table = Table::new(rows, widths)
        .header(Row::new(["SYMBOL", "SIDE", "QTY", "TYPE", "LIMIT", "STATUS"]).fg(p.sub));
    f.render_widget(table, orders);
}

pub(super) fn gpu(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let boot = match &app.boot {
        Load::Ready(b) => b,
        Load::Error(err) => {
            let body = panel(f, p, a, "GPU & ENGINE TELEMETRY");
            message(f, p, body, "Telemetry unavailable", err, p.red);
            return;
        }
        _ => {
            let body = panel(f, p, a, "GPU & ENGINE TELEMETRY");
            message(
                f,
                p,
                body,
                "Loading hardware & model telemetry…",
                "Querying /api/boot/status for CUDA VRAM and Chronos-3 / TimesFM 3.0 residency.",
                p.sub,
            );
            return;
        }
    };

    let top_h = 7u16.min(a.height.saturating_sub(5)).max(5);
    let top = panel(f, p, Rect { height: top_h, ..a }, "HARDWARE & VRAM");
    let gpu_label = if boot.hardware.gpu_name.is_empty() {
        boot.hardware.device.to_ascii_uppercase()
    } else {
        boot.hardware.gpu_name.clone()
    };
    pair(
        f,
        p,
        top,
        0,
        "Accelerator",
        &gpu_label,
        if boot.hardware.device == "cuda" {
            p.green
        } else {
            p.gold
        },
    );
    let vram_pct = if boot.gpu.vram_total_mb > 0.0 {
        boot.gpu.vram_allocated_mb / boot.gpu.vram_total_mb
    } else {
        0.0
    };
    pair(
        f,
        p,
        top,
        1,
        "VRAM Allocated",
        &format!(
            "{} / {} MB ({:.1}%)",
            num(boot.gpu.vram_allocated_mb, 0),
            num(boot.gpu.vram_total_mb, 0),
            vram_pct * 100.0
        ),
        if vram_pct > 0.90 { p.red } else { p.white },
    );
    desk::meter(
        f,
        p,
        top,
        2,
        vram_pct,
        if vram_pct > 0.85 { p.gold } else { p.green },
    );
    pair(
        f,
        p,
        top,
        3,
        "Residency Policy",
        if boot.hardware.low_vram_mode {
            "Swap on demand (low_vram_mode=True)"
        } else {
            "Dual-Model Resident (low_vram_mode=False)"
        },
        p.accent,
    );
    if top.height >= 5 {
        pair(
            f,
            p,
            top,
            4,
            "Max Context",
            &format!("{} bars", boot.hardware.recommended_max_context),
            p.text,
        );
    }

    let bottom_y = a.y + top_h - 1;
    let bottom_h = a.height.saturating_sub(top_h - 1);
    let split = a.width / 2;
    let left_panel = panel(
        f,
        p,
        Rect::new(a.x, bottom_y, split + 1, bottom_h),
        "FOUNDATION MODELS",
    );
    let right_panel = panel(
        f,
        p,
        Rect::new(a.x + split, bottom_y, a.width - split, bottom_h),
        "FEEDS & RUNTIME",
    );

    let (c3_status, c3_col) = if boot.gpu.chronos3_loaded {
        ("RESIDENT ON GPU", p.green)
    } else if boot.hardware.chronos_installed {
        ("INSTALLED · STANDBY", p.gold)
    } else {
        ("NOT INSTALLED", p.sub)
    };
    pair(f, p, left_panel, 0, "Chronos-3", c3_status, c3_col);
    line(
        f,
        left_panel,
        1,
        format!(
            "  {}",
            if boot.gpu.chronos3_id.is_empty() {
                "amazon/chronos-3-base"
            } else {
                &boot.gpu.chronos3_id
            }
        )
        .fg(p.sub),
    );
    let (tf_status, tf_col) = if boot.gpu.timesfm3_loaded {
        ("RESIDENT ON GPU", p.green)
    } else if boot.hardware.timesfm_installed {
        ("INSTALLED · STANDBY", p.gold)
    } else {
        ("NOT INSTALLED", p.sub)
    };
    pair(f, p, left_panel, 3, "TimesFM 3.0", tf_status, tf_col);
    line(
        f,
        left_panel,
        4,
        format!(
            "  {}",
            if boot.gpu.timesfm3_id.is_empty() {
                "google/timesfm-3.0-pytorch"
            } else {
                &boot.gpu.timesfm3_id
            }
        )
        .fg(p.sub),
    );
    if left_panel.height >= 7 {
        line(
            f,
            left_panel,
            6,
            "Run /fc ensemble or press f on Desk".fg(p.gold),
        );
    }

    pair(
        f,
        p,
        right_panel,
        0,
        "Boot Progress",
        &format!("{}%", boot.overall_progress),
        if boot.ready { p.green } else { p.gold },
    );
    desk::meter(
        f,
        p,
        right_panel,
        1,
        f64::from(boot.overall_progress) / 100.0,
        if boot.ready { p.green } else { p.gold },
    );
    pair(
        f,
        p,
        right_panel,
        2,
        "Crypto Feeds",
        &format!("{}/{}", boot.feeds.crypto_loaded, boot.feeds.crypto_total),
        p.text,
    );
    pair(
        f,
        p,
        right_panel,
        3,
        "Equities Feeds",
        &format!("{}/{}", boot.feeds.stocks_loaded, boot.feeds.stocks_total),
        p.text,
    );
    pair(
        f,
        p,
        right_panel,
        4,
        "Stage",
        if boot.gpu.stage.is_empty() {
            "ready"
        } else {
            &boot.gpu.stage
        },
        p.accent,
    );
    if right_panel.height >= 7 && !boot.gpu.message.is_empty() {
        line(f, right_panel, 6, boot.gpu.message.as_str().fg(p.sub));
    }
}
