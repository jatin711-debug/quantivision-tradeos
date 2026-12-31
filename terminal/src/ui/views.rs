use super::*;
use ratatui::{
    layout::Constraint,
    widgets::{Cell, Row, Sparkline, Table, Wrap},
};

fn message(f: &mut Frame, a: Rect, title: &str, text: &str, color: Color) {
    line(f, a, 1, title.fg(color).bold());
    let body = a.inner(Margin::new(0, 3));
    f.render_widget(Paragraph::new(text).wrap(Wrap { trim: true }).fg(SUB), body);
}

fn spark(f: &mut Frame, a: Rect, values: impl Iterator<Item = f64>) {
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
    let color = sign(data.last().unwrap() - data[0]);
    f.render_widget(Sparkline::default().data(points).max(1000).style(color), a);
}

pub(super) fn markets(f: &mut Frame, a: Rect, app: &App) {
    let Some(feed) = &app.feed else {
        let inner = panel(f, a, "MARKETS");
        message(
            f,
            inner,
            "No market snapshot",
            "Waiting for the dashboard feed. Use --demo to try the terminal offline.",
            GOLD,
        );
        return;
    };
    let h = (a.height * 2 / 3).max(9);
    let top = panel(f, Rect { height: h, ..a }, "MARKETS");
    let mut headers = vec!["SYMBOL", "LAST", "CHANGE", "SIGNAL", "RSI", "REGIME"];
    let mut widths = if top.width < 68 {
        vec![12, 11, 8, 6, 5, 13]
    } else {
        vec![12, 12, 10, 8, 6, 15]
    };
    if top.width >= 80 {
        headers.push("ATR");
        widths.push(11);
    }
    if top.width >= 97 {
        headers.push("BAR UTC");
        widths.push(13);
    }
    if top.width >= 110 {
        headers.push("POSITION");
        widths.push(10);
    }
    let size = top.height.saturating_sub(1) as usize;
    let first = (app.selected_index() + 1).saturating_sub(size);
    let rows = feed.coins.iter().skip(first).take(size).map(|(name, q)| {
        let i = &q.indicators;
        let selected = *name == app.key.symbol;
        let mut cells = vec![
            Cell::from(format!("{} {name}", if selected { "▸" } else { " " })),
            Cell::from(px(q.price)),
            if q.price > 0.0 {
                Cell::from(format!("{:+.2}%", q.change_pct)).fg(sign(q.change_pct))
            } else {
                Cell::from("—")
            },
            if q.price <= 0.0 {
                Cell::from("—")
            } else if quote_is_old(app, q) {
                Cell::from("OLD").fg(GOLD)
            } else {
                Cell::from(q.signal_direction.as_str())
            },
            Cell::from(if i.initialized {
                format!("{:.1}", i.rsi_14)
            } else {
                "—".into()
            }),
            Cell::from(i.regime.replace('_', " ").to_uppercase()),
        ];
        if top.width >= 80 {
            cells.push(Cell::from(if i.initialized {
                px(i.atr_14)
            } else {
                "—".into()
            }));
        }
        if top.width >= 97 {
            cells.push(Cell::from(q.candles.last().map_or_else(
                || "—".into(),
                |b| format!("{} {}", stamp(b.timestamp, true), stamp(b.timestamp, false)),
            )));
        }
        if top.width >= 110 {
            cells.push(Cell::from(
                q.positions.first().map_or("—", |p| p.side.as_str()),
            ));
        }
        let row = Row::new(cells);
        if selected {
            row.bg(STRIP).fg(WHITE).bold()
        } else {
            row
        }
    });
    let table = Table::new(rows, widths.into_iter().map(Constraint::Length))
        .column_spacing(1)
        .header(Row::new(headers).fg(SUB));
    f.render_widget(table, top);
    let bottom = panel(
        f,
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
            bottom,
            q.candles.iter().rev().take(n).rev().map(|b| b.close),
        );
    } else {
        line(f, bottom, 0, "No streamed candles for this symbol".fg(SUB));
    }
}

pub(super) fn backtest(f: &mut Frame, a: Rect, app: &App) {
    let spec = &app.lab;
    let setup = panel(f, Rect { height: 5, ..a }, "BACKTEST SETUP");
    let params = format!(
        "{} · {} · {}d requested · {} bar limit",
        spec.chart.symbol,
        spec.chart.interval,
        spec.chart.days,
        spec.bars()
    );
    line(f, setup, 0, params.fg(WHITE));
    line(
        f,
        setup,
        1,
        format!(
            "Strategy {}  ·  Initial equity $100,000",
            spec.strategy.name()
        )
        .fg(TEXT),
    );
    line(
        f,
        setup,
        2,
        if app.demo {
            "DEMO · example only, no engine call".fg(GOLD)
        } else {
            "Engine data only · actual coverage depends on the feed".fg(SUB)
        },
    );
    let title = if app.demo {
        "EXAMPLE REPORT"
    } else {
        "RESULTS"
    };
    let body = panel(f, Rect::new(a.x, a.y + 4, a.width, a.height - 4), title);
    let report = match &app.report {
        Load::Idle => {
            message(
                f,
                body,
                if app.demo {
                    "Press Enter for sample results"
                } else {
                    "Press Enter to run a backtest"
                },
                "Use a to cycle strategies, t for interval and d for lookback.\nOr type /backtest btc 90d adaptive and press Enter.",
                WHITE,
            );
            return;
        }
        Load::Loading => {
            message(
                f,
                body,
                "Running on the dashboard…",
                "You can switch tabs while the engine runs.",
                GOLD,
            );
            return;
        }
        Load::Error(err) => {
            message(f, body, "Backtest failed", err, RED);
            return;
        }
        Load::Ready(report) => report,
    };
    let width = body.width / 2 - 2;
    let left = Rect { width, ..body };
    let right = Rect {
        x: body.right() - width,
        width,
        ..body
    };
    pair(
        f,
        left,
        0,
        "Return",
        &format!("{:+.2}%", report.total_return_pct),
        sign(report.total_return_pct),
    );
    pair(
        f,
        left,
        1,
        "Max drawdown",
        &format!("{:.2}%", report.max_drawdown_pct),
        TEXT,
    );
    pair(
        f,
        left,
        2,
        "Sharpe",
        &format!("{:.3}", report.sharpe_ratio),
        TEXT,
    );
    pair(
        f,
        right,
        0,
        "Trades",
        &report.total_trades.to_string(),
        TEXT,
    );
    pair(
        f,
        right,
        1,
        "Win rate",
        &format!("{:.2}%", report.win_rate_pct),
        TEXT,
    );
    if let Some(auc) = report.oos_avg_auc {
        pair(f, right, 2, "Mean AUC", &format!("{auc:.3}"), TEXT);
        line(
            f,
            body,
            4,
            "OUT-OF-SAMPLE     RETURN     SHARPE    TRADES".fg(SUB),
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
                .fg(TEXT),
            );
        }
    } else {
        if let Some(n) = report.bars_processed {
            pair(f, right, 2, "Bars processed", &n.to_string(), TEXT);
        }
        if let Some(eq) = report.final_equity {
            pair(f, left, 3, "Final equity", &num(eq, 2), TEXT);
        }
        if let Some(fees) = report.total_commissions {
            pair(f, right, 3, "Fees", &num(fees, 2), TEXT);
        }
        if !report.equity_curve.is_empty() && body.height >= 7 {
            line(
                f,
                body,
                5,
                format!("EQUITY  ·  last {} observations", report.equity_curve.len()).fg(SUB),
            );
            let graph = Rect::new(body.x, body.y + 6, body.width, body.height - 6);
            spark(f, graph, report.equity_curve.iter().map(|p| p.equity));
        }
    }
}

pub(super) fn alpaca(f: &mut Frame, a: Rect, app: &App) {
    let broker = match &app.broker {
        Load::Ready(b) => b,
        Load::Error(err) => {
            let body = panel(f, a, "ALPACA");
            message(f, body, "Account unavailable", err, RED);
            return;
        }
        _ => {
            let body = panel(f, a, "ALPACA");
            message(
                f,
                body,
                "Loading account…",
                "Requesting a read-only account snapshot from the dashboard.",
                SUB,
            );
            return;
        }
    };
    let Some(account) = broker.account.as_ref().filter(|_| broker.connected) else {
        let body = panel(f, a, "ALPACA");
        let reason = if !broker.error.is_empty() {
            &broker.error
        } else {
            &broker.reason
        };
        message(f, body, "Broker disconnected", reason, GOLD);
        return;
    };
    let top = panel(f, Rect { height: 5, ..a }, "ACCOUNT");
    let half = top.width / 2 - 2;
    let left = Rect { width: half, ..top };
    let right = Rect {
        x: top.right() - half,
        width: half,
        ..top
    };
    pair(f, left, 0, "Equity", &num(account.equity, 2), WHITE);
    pair(f, left, 1, "Cash", &num(account.cash, 2), TEXT);
    pair(
        f,
        right,
        0,
        "Day P&L",
        &format!("{:+.2}", account.day_pnl),
        sign(account.day_pnl),
    );
    pair(
        f,
        right,
        1,
        "Buying power",
        &num(account.buying_power, 2),
        TEXT,
    );
    line(
        f,
        top,
        2,
        if account.trading_blocked {
            "Broker reports trading blocked".fg(RED)
        } else {
            "Account snapshot · r to refresh".fg(SUB)
        },
    );
    let split = (a.height - 4) / 2;
    let positions = panel(
        f,
        Rect::new(a.x, a.y + 4, a.width, split + 1),
        &format!("POSITIONS · {}", broker.positions.len()),
    );
    let orders = panel(
        f,
        Rect::new(a.x, a.y + 4 + split, a.width, a.height - 4 - split),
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
        .map(|p| {
            Row::new(vec![
                Cell::from(p.symbol.as_str()),
                Cell::from(p.side.as_str()),
                Cell::from(qty(p.qty)),
                Cell::from(px(p.avg_entry_price)),
                Cell::from(px(p.current_price)),
                Cell::from(format!("{:+.2}", p.unrealized_pl)).fg(sign(p.unrealized_pl)),
            ])
        });
    let table = Table::new(rows, widths)
        .header(Row::new(["SYMBOL", "SIDE", "QTY", "ENTRY", "MARK", "uPNL"]).fg(SUB));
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
        .header(Row::new(["SYMBOL", "SIDE", "QTY", "TYPE", "LIMIT", "STATUS"]).fg(SUB));
    f.render_widget(table, orders);
}
