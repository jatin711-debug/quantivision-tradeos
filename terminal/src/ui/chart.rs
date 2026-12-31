use super::*;
use ratatui::widgets::{
    Sparkline, SparklineBar,
    canvas::{Canvas, Line as Stroke},
};

fn quote_header(f: &mut Frame, p: Palette, a: Rect, app: &App) {
    let key = &app.key;
    if let Some(q) = app.quote().filter(|q| q.price > 0.0) {
        let mut text = vec![
            px(q.price).fg(p.white).bold(),
            format!(" {:+.2}%  ", q.change_pct).fg(p.sign(q.change_pct)),
        ];
        if quote_is_old(app, q) {
            text.push(format!("OLD · {} feed", key.market.native_interval()).fg(p.gold));
            line(f, a, 0, Line::from(text));
            return;
        }
        let color = match q.signal_direction.as_str() {
            "BUY" => p.green,
            "SELL" => p.red,
            _ => p.sub,
        };
        text.push(
            format!(
                "{} {:.0}% ({})",
                q.signal_direction,
                q.signal_confidence * 100.,
                key.market.native_interval()
            )
            .fg(color),
        );
        if a.width >= 57 {
            text.push(
                format!(
                    "  {}",
                    q.indicators.regime.replace('_', " ").to_ascii_uppercase()
                )
                .fg(p.sub),
            );
        }
        line(f, a, 0, Line::from(text));
    } else {
        line(f, a, 0, "No streaming quote".fg(p.sub));
    }
}

pub(super) fn draw(f: &mut Frame, p: Palette, area: Rect, app: &App) {
    let key = &app.key;
    let mut flags = Vec::new();
    if app.fib {
        flags.push("FIB");
    }
    if app.vwap {
        flags.push("VWAP");
    }
    if app.bb {
        flags.push("BB");
    }
    if app.vp {
        flags.push("VP");
    }
    let suffix = if flags.is_empty() {
        String::new()
    } else {
        format!(" · {}", flags.join("+"))
    };
    let title = format!(
        "{} · {} · {}{suffix}",
        key.symbol,
        key.interval,
        if app.candles { "OHLC" } else { "PRICE" }
    );
    let a = panel(f, p, area, &title);
    if a.height < 6 || a.width < 16 {
        return;
    }
    if app.cursor == 0 {
        quote_header(f, p, a, app);
    }
    let Some(bar) = app.selected_bar() else {
        let msg = if app.loading_history {
            "Loading candles…"
        } else if app.feed_error.is_some() {
            "Waiting for the API · use --demo for offline data"
        } else {
            "No candles · r to retry"
        };
        line(f, a, a.height / 2, msg.fg(p.sub));
        return;
    };

    let fc = app.forecast_for_chart();
    let time = format!(
        "{} {} UTC",
        stamp(bar.timestamp, true),
        stamp(bar.timestamp, false)
    );
    let old = !app.demo
        && app.cursor == 0
        && OffsetDateTime::now_utc()
            .unix_timestamp()
            .saturating_sub(bar.timestamp)
            > key.interval.secs * 2;
    let label = if old { "Old bar" } else { "Bar" };
    let mut caption = vec![format!("{label} {time}  ").fg(if old { p.gold } else { p.sub })];
    let mut extra_prices = None;
    if let Some(fc) = fc {
        let model = if fc.is_fallback {
            "EWMA fallback"
        } else {
            &fc.model_used
        };
        let scenario = if fc.text_steering_applied {
            "scenario · "
        } else {
            ""
        };
        caption.push(format!("{} · {scenario}{model}", horizon(key.interval, fc)).fg(p.gold));
        if fc.latency_ms > 0.0 && a.width >= 68 {
            caption.push(
                format!(
                    " ({:+.2}% · {:.0}ms)",
                    fc.expected_return_pct, fc.latency_ms
                )
                .fg(p.sub),
            );
        }
        if fc.suggested_sl > 0.0 && fc.suggested_tp > 0.0 && a.width >= 96 {
            caption.push(
                format!("  SL {} / TP {}", px(fc.suggested_sl), px(fc.suggested_tp)).fg(p.sub),
            );
        }
    } else if app.cursor > 0 {
        let unit = if app.cursor == 1 { "bar" } else { "bars" };
        line(
            f,
            a,
            0,
            format!("Inspect {time}  ·  {} {unit} ago", app.cursor).fg(p.gold),
        );
        let mut prices = format!("O {}  H {}", px(bar.open), px(bar.high));
        let last = format!("L {}  C {}", px(bar.low), px(bar.close));
        if prices.len() + 2 + last.len() > a.width as usize {
            extra_prices = Some(last);
        } else {
            prices += "  ";
            prices += &last;
        }
        caption = vec![prices.fg(p.white)];
    } else {
        caption.push(format!("Close {}  ·  {} bars", px(bar.close), app.bars.len()).fg(p.sub));
    }
    line(f, a, 1, Line::from(caption));

    let has_overlay_row = app.ema || app.vwap || app.bb || app.fib || app.vp;
    let volume_h = (a.height / 6).clamp(1, 4);
    let header_h = 2 + u16::from(has_overlay_row);
    let chart_height = a.height.saturating_sub(volume_h + header_h + 2).max(2);
    let axis_w = if bar.close < 1.0 { 9 } else { 8 };
    let right_pad = if fc.is_some() { 4 } else { 0 };
    let w = a.width.saturating_sub(axis_w + right_pad).max(4);
    let plot = Rect::new(a.x + axis_w, a.y + header_h, w, chart_height);
    let subpane = Rect::new(plot.x, a.bottom().saturating_sub(volume_h), w, volume_h);
    let scale = 2.0f64.powi(i32::from(-app.zoom));
    let default = if app.candles { 0.58 } else { 1.0 };
    let count = ((w as f64 * scale * default).round() as usize)
        .clamp(6, 3000)
        .min(app.bars.len());
    let selected = app.bars.len() - 1 - app.cursor;
    let end = (selected + count / 2 + 1).clamp(count, app.bars.len());
    let start = end - count;
    let bars = &app.bars[start..end];

    let mut averages = Vec::new();
    let mut vwap_series = Vec::new();
    let mut bb_series = Vec::new();
    let mut fib_levels = Vec::new();
    let mut overlay_spans: Vec<Span<'static>> = Vec::new();

    if app.ema {
        averages = chart_emas(key, &app.bars[..end]).skip(start).collect();
        let values = averages[selected - start];
        let ema_colors = [p.accent, p.accent2];
        for (j, period) in EMA_PERIODS.iter().enumerate() {
            let price = values[j].map_or_else(|| "—".to_owned(), px);
            overlay_spans.push(format!("EMA {period} {price}   ").fg(ema_colors[j]));
        }
    }
    if app.vwap {
        vwap_series = chart_vwap(bars);
        if let Some(&v) = vwap_series.get(selected - start) {
            overlay_spans.push(format!("VWAP {}  ", px(v)).fg(p.gold));
        }
    }
    if app.bb {
        let full_bb = chart_bollinger(&app.bars[..end], 20);
        bb_series = full_bb.into_iter().skip(start).collect();
        if let Some(Some((u, _, l))) = bb_series.get(selected - start) {
            overlay_spans.push(format!("BB {}/{}  ", px(*u), px(*l)).fg(p.accent2));
        }
    }
    if app.fib {
        fib_levels = chart_fib_levels(bars);
        if let (Some(g618), Some(g650)) = (
            fib_levels.iter().find(|f| (f.ratio - 0.618).abs() < 1e-4),
            fib_levels.iter().find(|f| (f.ratio - 0.650).abs() < 1e-4),
        ) {
            overlay_spans
                .push(format!("FIB GP {}–{}  ", px(g618.price), px(g650.price)).fg(p.gold));
        }
    }
    if app.vp && app.indicators.initialized && app.indicators.vp_poc > 0.0 {
        overlay_spans.push(format!("POC {}  ", px(app.indicators.vp_poc)).fg(p.white));
    }
    if has_overlay_row {
        line(f, a, 2, Line::from(overlay_spans));
    }

    let chart = Plot::new(plot, bars, fc, &averages, &vwap_series, &bb_series);
    chart.axes(f, p, a, key.interval);
    chart.price(f, p, app.candles, key);
    if !fib_levels.is_empty() {
        chart.draw_fibs(f, p, &fib_levels);
    }
    if app.vp && app.indicators.initialized {
        chart.draw_level(f, p.sub, app.indicators.vp_vah, "VAH");
        chart.draw_level(f, p.white, app.indicators.vp_poc, "POC");
        chart.draw_level(f, p.sub, app.indicators.vp_val, "VAL");
    }
    if app.pos_lines
        && let Some(pos) = app.quote().and_then(|q| q.positions.first())
    {
        chart.draw_level(f, p.accent, pos.entry_price, "ENTRY");
        if pos.stop_loss > 0.0 {
            chart.draw_level(f, p.red, pos.stop_loss, "SL");
        }
        if pos.take_profit > 0.0 {
            chart.draw_level(f, p.green, pos.take_profit, "TP");
        }
    }

    // Lower oscillator sub-pane
    let osc_readout = match app.oscillator {
        Oscillator::Volume => {
            chart.volume(f, p, subpane);
            None
        }
        Oscillator::Rsi => {
            let full = chart_rsi(&app.bars[..end], 14);
            let slice = &full[start..];
            chart.draw_rsi(f, p, subpane, slice);
            slice
                .get(selected - start)
                .copied()
                .flatten()
                .map(|v| format!("RSI(14) {v:.1}"))
        }
        Oscillator::Macd => {
            let full = chart_macd_hist(&app.bars[..end]);
            let slice = &full[start..];
            chart.draw_hist(f, p, subpane, slice);
            slice
                .get(selected - start)
                .copied()
                .flatten()
                .map(|v| format!("MACD {v:+.3}"))
        }
        Oscillator::Squeeze => {
            let full = chart_squeeze_series(&app.bars[..end]);
            let slice = &full[start..];
            chart.draw_hist(f, p, subpane, slice);
            slice
                .get(selected - start)
                .copied()
                .flatten()
                .map(|v| format!("SQZ {v:+.2}"))
        }
    };

    if let Some(fc) = fc
        && subpane.height >= 3
    {
        let x = chart.x(bars.len() - 1) + 2;
        let slots = Rect::new(x, subpane.y, a.right().saturating_sub(x), subpane.height);
        if slots.width >= 15 {
            for (idx, (name, series, color)) in [
                ("q90", &fc.q90, p.sub),
                ("q50", &fc.q50, p.gold),
                ("q10", &fc.q10, p.sub),
            ]
            .into_iter()
            .enumerate()
            {
                pair(
                    f,
                    p,
                    slots,
                    idx as u16,
                    name,
                    &px(*series.last().unwrap()),
                    color,
                );
            }
        }
    }
    if app.cursor > 0 {
        let idx = selected - start;
        let x = chart.x(idx);
        f.buffer_mut().set_style(
            Rect::new(x, plot.y, 1, plot.height),
            Style::new().bg(p.strip),
        );
        f.buffer_mut()[(x, chart.y(bar.close))]
            .set_char('◆')
            .set_fg(p.gold);
    }
    let v = if bar.volume >= 1_000_000.0 {
        format!("{:.2}M", bar.volume / 1e6)
    } else if bar.volume >= 1000.0 {
        format!("{:.1}K", bar.volume / 1e3)
    } else {
        format!("{:.1}", bar.volume)
    };
    let mut legend = vec![];
    if let Some(prices) = extra_prices {
        legend.push(format!("{prices}  ").fg(p.white));
    }
    if let Some(osc_text) = osc_readout {
        legend.push(format!("{osc_text}  ").fg(p.accent).bold());
    } else {
        legend.push(format!("VOL {v}").fg(p.text));
    }
    if app.cursor == 0 && app.indicators.initialized {
        let sq = if app.indicators.squeeze_on {
            "ON"
        } else {
            "OFF"
        };
        legend.push(format!("   Squeeze {sq}  ").fg(p.sub));
        legend.push(
            format!("{:+.2}", app.indicators.squeeze_momentum)
                .fg(p.sign(app.indicators.squeeze_momentum)),
        );
        if let Some(ts) = app.indicator_time
            && app.bars.last().is_some_and(|last| ts < last.timestamp)
        {
            legend.push(format!(" · as of {}", stamp(ts, false)).fg(p.gold));
        }
    }
    line(
        f,
        a,
        a.height.saturating_sub(volume_h + 1),
        Line::from(legend),
    );
}

fn horizon(interval: Interval, fc: &Forecast) -> String {
    let mins = interval.secs / 60 * fc.timestamps.len() as i64;
    if interval.secs >= 86400 {
        format!("+{}d", mins / 1440)
    } else if mins % 60 == 0 {
        format!("+{}h", mins / 60)
    } else {
        format!("+{mins}m")
    }
}

struct Plot<'a> {
    area: Rect,
    bars: &'a [Candle],
    forecast: Option<&'a Forecast>,
    averages: &'a [EmaPoint],
    vwap: &'a [f64],
    bb: &'a [Option<(f64, f64, f64)>],
    low: f64,
    high: f64,
    steps: usize,
}

impl<'a> Plot<'a> {
    fn new(
        area: Rect,
        bars: &'a [Candle],
        forecast: Option<&'a Forecast>,
        averages: &'a [EmaPoint],
        vwap: &'a [f64],
        bb: &'a [Option<(f64, f64, f64)>],
    ) -> Self {
        let ema_values = averages.iter().flatten().flatten().copied();
        let bb_lows = bb.iter().flatten().map(|&(_, _, l)| l);
        let bb_highs = bb.iter().flatten().map(|&(u, _, _)| u);
        let low = bars
            .iter()
            .map(|b| b.low)
            .chain(ema_values.clone())
            .chain(vwap.iter().copied())
            .chain(bb_lows)
            .chain(forecast.into_iter().flat_map(|fc| fc.q10.iter().copied()))
            .fold(f64::INFINITY, f64::min);
        let high = bars
            .iter()
            .map(|b| b.high)
            .chain(ema_values)
            .chain(vwap.iter().copied())
            .chain(bb_highs)
            .chain(forecast.into_iter().flat_map(|fc| fc.q90.iter().copied()))
            .fold(f64::NEG_INFINITY, f64::max);
        let pad = ((high - low) * 0.05).max(high.abs() * 0.00001).max(1e-10);
        let steps = (bars.len() - 1 + forecast.map_or(0, |fc| fc.timestamps.len())).max(1);
        Self {
            area,
            bars,
            forecast,
            averages,
            vwap,
            bb,
            low: low - pad,
            high: high + pad,
            steps,
        }
    }

    fn x(&self, idx: usize) -> u16 {
        self.area.x
            + ((self.area.width.saturating_sub(1)) as f64 * idx as f64 / self.steps as f64).round()
                as u16
    }

    fn y(&self, value: f64) -> u16 {
        let t = ((self.high - value) / (self.high - self.low)).clamp(0.0, 1.0);
        self.area.y + (f64::from(self.area.height.saturating_sub(1)) * t).round() as u16
    }

    fn draw_level(&self, f: &mut Frame, color: Color, price: f64, tag: &str) {
        if price < self.low || price > self.high || self.area.width < 8 {
            return;
        }
        let y = self.y(price);
        let tag_str = format!(" {tag} ");
        let tag_w = tag_str.len() as u16;
        let line_end = self.area.right().saturating_sub(tag_w);
        for x in (self.area.x..line_end).step_by(2) {
            f.buffer_mut()[(x, y)].set_char('┄').set_fg(color);
        }
        f.buffer_mut().set_stringn(
            line_end,
            y,
            &tag_str,
            tag_w as usize,
            Style::new().fg(color).bold(),
        );
    }

    fn draw_fibs(&self, f: &mut Frame, p: Palette, levels: &[FibLevel]) {
        if self.area.width < 12 {
            return;
        }
        let mut labeled_rows: Vec<u16> = Vec::new();
        // Draw Golden Pocket (0.618 / 0.650) first so it always takes visual priority.
        let mut ordered: Vec<&FibLevel> = levels.iter().collect();
        ordered.sort_by_key(|l| !l.is_golden);
        for lvl in ordered {
            if lvl.price < self.low || lvl.price > self.high {
                continue;
            }
            let y = self.y(lvl.price);
            if labeled_rows.contains(&y) {
                continue;
            }
            labeled_rows.push(y);
            let color = if lvl.is_golden { p.gold } else { p.rule };
            let ch = if lvl.is_golden { '━' } else { '┄' };
            let tag = if lvl.is_golden {
                format!(" {} GP ", lvl.label)
            } else {
                format!(" {} ", lvl.label)
            };
            let tag_w = (tag.len() as u16).min(self.area.width);
            let end_x = self.area.right().saturating_sub(tag_w);
            let step = if lvl.is_golden { 1 } else { 2 };
            for x in (self.area.x..end_x).step_by(step) {
                let cell = &mut f.buffer_mut()[(x, y)];
                if cell.symbol() == " " || cell.symbol() == "·" {
                    cell.set_char(ch).set_fg(color);
                }
            }
            f.buffer_mut().set_stringn(
                end_x,
                y,
                &tag,
                tag_w as usize,
                Style::new().fg(if lvl.is_golden { p.gold } else { p.sub }),
            );
        }
    }

    fn axes(&self, f: &mut Frame, p: Palette, outer: Rect, tf: Interval) {
        let a = self.area;
        if a.height < 2 || a.width < 5 {
            return;
        }
        let ticks = (a.height / 3).clamp(2, 5);
        let left = Rect::new(outer.x, a.y, a.x.saturating_sub(outer.x + 1), a.height);
        for i in 0..ticks {
            let row = (a.height - 1) * i / (ticks - 1);
            let value =
                self.high - (self.high - self.low) * f64::from(row) / f64::from(a.height - 1);
            let precision = if value >= 1000.0 {
                0
            } else if value >= 1.0 {
                2
            } else {
                6
            };
            right(f, left, row, &num(value, precision), p.sub);
            for x in (a.x..a.right()).step_by(3) {
                f.buffer_mut()[(x, a.y + row)].set_char('·').set_fg(p.grid);
            }
        }
        let last = self.bars.len() - 1;
        let history_width = self.x(last).saturating_sub(a.x) + 1;
        let n = ((history_width / 9).clamp(1, 5) as usize).min(self.bars.len());
        let dates = tf.secs >= 86400 || tf.secs * last as i64 > 2 * 86400;
        for i in 0..n {
            let idx = if n == 1 { last } else { i * last / (n - 1) };
            let x = self
                .x(idx)
                .saturating_sub(2)
                .clamp(a.x, a.right().saturating_sub(5).max(a.x));
            if a.bottom() < outer.bottom() {
                f.buffer_mut().set_string(
                    x,
                    a.bottom(),
                    stamp(self.bars[idx].timestamp, dates),
                    p.sub,
                );
            }
        }
        if let Some(fc) = self.forecast {
            let edge = self.x(last);
            for y in a.y..a.bottom() {
                f.buffer_mut()[(edge, y)].set_char('┊').set_fg(p.rule);
            }
            let labels = Rect::new(
                a.right(),
                a.y,
                outer.right().saturating_sub(a.right()).min(4),
                a.height,
            );
            if a.height >= 3 {
                let middle = self
                    .y(*fc.q50.last().unwrap())
                    .clamp(a.y + 1, a.bottom() - 2);
                let upper = self.y(*fc.q90.last().unwrap()).min(middle - 1);
                let lower = self.y(*fc.q10.last().unwrap()).max(middle + 1);
                for (y, label, color) in [
                    (upper, " q90", p.sub),
                    (middle, " q50", p.gold),
                    (lower, " q10", p.sub),
                ] {
                    line(f, labels, y - a.y, label.fg(color));
                }
            }
            if a.bottom() < outer.bottom() {
                right(f, outer, a.bottom() - outer.y, &horizon(tf, fc), p.gold);
            }
        }
    }

    fn price(&self, f: &mut Frame, p: Palette, candles: bool, key: &ChartKey) {
        let ema_colors = [p.accent, p.accent2];
        let canvas = Canvas::default()
            .background_color(p.bg)
            .x_bounds([0.0, self.steps as f64])
            .y_bounds([self.low, self.high])
            .paint(|ctx| {
                if !self.bb.is_empty() {
                    for (i, w) in self.bb.windows(2).enumerate() {
                        if let (Some((u0, _, l0)), Some((u1, _, l1))) = (w[0], w[1]) {
                            ctx.draw(&Stroke::new(i as f64, u0, (i + 1) as f64, u1, p.rule));
                            ctx.draw(&Stroke::new(i as f64, l0, (i + 1) as f64, l1, p.rule));
                        }
                    }
                    ctx.layer();
                }
                if !self.vwap.is_empty() {
                    for (i, w) in self.vwap.windows(2).enumerate() {
                        ctx.draw(&Stroke::new(i as f64, w[0], (i + 1) as f64, w[1], p.gold));
                    }
                    ctx.layer();
                }
                if !self.averages.is_empty() {
                    for (i, points) in self.averages.windows(2).enumerate() {
                        for (j, color) in ema_colors.iter().enumerate() {
                            if let (Some(a), Some(b)) = (points[0][j], points[1][j]) {
                                ctx.draw(&Stroke::new(i as f64, a, (i + 1) as f64, b, *color));
                            }
                        }
                    }
                    ctx.layer();
                }
                if !candles {
                    for (i, b) in self.bars.windows(2).enumerate() {
                        if key.has_gap(b[0].timestamp, b[1].timestamp) {
                            continue;
                        }
                        ctx.draw(&Stroke::new(
                            i as f64,
                            b[0].close,
                            (i + 1) as f64,
                            b[1].close,
                            p.white,
                        ));
                    }
                }
                if let Some(fc) = self.forecast {
                    for (path, color) in [(&fc.q90, p.sub), (&fc.q10, p.sub), (&fc.q50, p.gold)] {
                        let mut price = self.bars.last().unwrap().close;
                        for (i, next) in path.iter().enumerate() {
                            let x = (self.bars.len() + i) as f64;
                            ctx.draw(&Stroke::new(x - 1.0, price, x, *next, color));
                            price = *next;
                        }
                    }
                }
            });
        f.render_widget(canvas, self.area);
        if candles {
            let mut first = 0;
            while first < self.bars.len() {
                let x = self.x(first);
                let mut bar = self.bars[first];
                first += 1;
                while first < self.bars.len() && self.x(first) == x {
                    let next = self.bars[first];
                    bar.high = bar.high.max(next.high);
                    bar.low = bar.low.min(next.low);
                    bar.close = next.close;
                    first += 1;
                }
                let color = p.sign(bar.close - bar.open);
                let body = self.y(bar.open.max(bar.close))..=self.y(bar.open.min(bar.close));
                for y in self.y(bar.high)..=self.y(bar.low) {
                    let thick = if self.bars.len() * 2 > self.area.width as usize {
                        '┃'
                    } else {
                        '█'
                    };
                    f.buffer_mut()[(x, y)]
                        .set_char(if body.contains(&y) { thick } else { '│' })
                        .set_fg(color);
                }
            }
        } else {
            let i = self.bars.len() - 1;
            f.buffer_mut()[(self.x(i), self.y(self.bars[i].close))]
                .set_char('●')
                .set_fg(p.white);
        }
    }

    fn volume(&self, f: &mut Frame, p: Palette, area: Rect) {
        if area.is_empty() {
            return;
        }
        let mut buckets = vec![(0.0, 0.0); area.width as usize];
        for (i, bar) in self.bars.iter().enumerate() {
            let idx = (self.x(i).saturating_sub(area.x) as usize).min(buckets.len() - 1);
            buckets[idx].0 += bar.volume;
            buckets[idx].1 += bar.close - bar.open;
        }
        let max = buckets.iter().map(|b| b.0).fold(f64::EPSILON, f64::max);
        let data = buckets.iter().map(|(v, dir)| {
            SparklineBar::from((v / max * 10000.0) as u64).style(Style::new().fg(p.sign(*dir)))
        });
        f.render_widget(Sparkline::default().data(data).max(10000), area);
    }

    fn draw_rsi(&self, f: &mut Frame, p: Palette, area: Rect, values: &[Option<f64>]) {
        if area.is_empty() {
            return;
        }
        let canvas = Canvas::default()
            .background_color(p.bg)
            .x_bounds([0.0, self.steps as f64])
            .y_bounds([0.0, 100.0])
            .paint(|ctx| {
                ctx.draw(&Stroke::new(0.0, 70.0, self.steps as f64, 70.0, p.red));
                ctx.draw(&Stroke::new(0.0, 30.0, self.steps as f64, 30.0, p.green));
                ctx.layer();
                for (i, w) in values.windows(2).enumerate() {
                    if let (Some(a), Some(b)) = (w[0], w[1]) {
                        ctx.draw(&Stroke::new(i as f64, a, (i + 1) as f64, b, p.accent));
                    }
                }
            });
        f.render_widget(canvas, area);
    }

    fn draw_hist(&self, f: &mut Frame, p: Palette, area: Rect, values: &[Option<f64>]) {
        if area.is_empty() {
            return;
        }
        let mut buckets = vec![0.0f64; area.width as usize];
        for (i, val) in values.iter().enumerate() {
            if let Some(v) = val {
                let idx = (self.x(i).saturating_sub(area.x) as usize).min(buckets.len() - 1);
                buckets[idx] = *v;
            }
        }
        let max_abs = buckets.iter().map(|v| v.abs()).fold(f64::EPSILON, f64::max);
        let data = buckets.iter().map(|&v| {
            let scaled = (v.abs() / max_abs * 10000.0) as u64;
            SparklineBar::from(scaled).style(Style::new().fg(p.sign(v)))
        });
        f.render_widget(Sparkline::default().data(data).max(10000), area);
    }
}
