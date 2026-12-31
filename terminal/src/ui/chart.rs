use super::*;
use ratatui::widgets::{
    Sparkline, SparklineBar,
    canvas::{Canvas, Line as Stroke},
};

const EMA_COLORS: [Color; 2] = [Color::Rgb(117, 201, 225), Color::Rgb(203, 168, 238)];

fn quote_header(f: &mut Frame, a: Rect, app: &App) {
    let key = &app.key;
    if let Some(q) = app.quote().filter(|q| q.price > 0.0) {
        let mut text = vec![
            px(q.price).fg(WHITE).bold(),
            format!(" {:+.2}%  ", q.change_pct).fg(sign(q.change_pct)),
        ];
        if quote_is_old(app, q) {
            text.push(format!("OLD · {} feed", key.market.native_interval()).fg(GOLD));
            line(f, a, 0, Line::from(text));
            return;
        }
        let color = match q.signal_direction.as_str() {
            "BUY" => GREEN,
            "SELL" => RED,
            _ => SUB,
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
                .fg(SUB),
            );
        }
        line(f, a, 0, Line::from(text));
    } else {
        line(f, a, 0, "No streaming quote".fg(SUB));
    }
}

pub(super) fn draw(f: &mut Frame, area: Rect, app: &App) {
    let key = &app.key;
    let title = format!(
        "{} · {} · {}",
        key.symbol,
        key.interval,
        if app.candles { "OHLC" } else { "PRICE" }
    );
    let a = panel(f, area, &title);
    if app.cursor == 0 {
        quote_header(f, a, app);
    }
    let Some(bar) = app.selected_bar() else {
        let msg = if app.loading_history {
            "Loading candles…"
        } else if app.feed_error.is_some() {
            "Waiting for the API · use --demo for offline data"
        } else {
            "No candles · r to retry"
        };
        line(f, a, a.height / 2, msg.fg(SUB));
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
    let mut caption = vec![format!("{label} {time}  ").fg(if old { GOLD } else { SUB })];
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
        caption.push(format!("{} · {scenario}{model}", horizon(key.interval, fc)).fg(GOLD));
    } else if app.cursor > 0 {
        let unit = if app.cursor == 1 { "bar" } else { "bars" };
        line(
            f,
            a,
            0,
            format!("Inspect {time}  ·  {} {unit} ago", app.cursor).fg(GOLD),
        );
        let mut prices = format!("O {}  H {}", px(bar.open), px(bar.high));
        let last = format!("L {}  C {}", px(bar.low), px(bar.close));
        if prices.len() + 2 + last.len() > a.width as usize {
            extra_prices = Some(last);
        } else {
            prices += "  ";
            prices += &last;
        }
        caption = vec![prices.fg(WHITE)];
    } else {
        caption.push(format!("Close {}  ·  {} bars", px(bar.close), app.bars.len()).fg(SUB));
    }
    line(f, a, 1, Line::from(caption));

    let volume_h = (a.height / 6).clamp(1, 4);
    let header_h = 2 + u16::from(app.ema);
    let chart_height = a.height - volume_h - header_h - 2;
    let axis_w = if bar.close < 1.0 { 9 } else { 8 };
    let w = a.width - axis_w - if fc.is_some() { 4 } else { 0 };
    let plot = Rect::new(a.x + axis_w, a.y + header_h, w, chart_height);
    let volume = Rect::new(plot.x, a.bottom() - volume_h, w, volume_h);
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
    if app.ema {
        averages = chart_emas(key, &app.bars[..end]).skip(start).collect();
        let values = averages[selected - start];
        let labels = EMA_PERIODS.iter().enumerate().map(|(j, period)| {
            let price = values[j].map_or_else(|| "—".to_owned(), px);
            format!("EMA {period} {price}   ").fg(EMA_COLORS[j])
        });
        line(f, a, 2, Line::from_iter(labels));
    }
    let chart = Plot::new(plot, bars, fc, &averages);
    chart.axes(f, a, key.interval);
    chart.price(f, app.candles, key);
    chart.volume(f, volume);
    if let Some(fc) = fc
        && volume.height >= 3
    {
        let x = chart.x(bars.len() - 1) + 2;
        let slots = Rect::new(x, volume.y, a.right().saturating_sub(x), volume.height);
        if slots.width >= 15 {
            for (idx, (name, series, color)) in [
                ("q90", &fc.q90, SUB),
                ("q50", &fc.q50, GOLD),
                ("q10", &fc.q10, SUB),
            ]
            .into_iter()
            .enumerate()
            {
                pair(
                    f,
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
        f.buffer_mut()
            .set_style(Rect::new(x, plot.y, 1, plot.height), Style::new().bg(STRIP));
        f.buffer_mut()[(x, chart.y(bar.close))]
            .set_char('◆')
            .set_fg(GOLD);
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
        legend.push(format!("{prices}  ").fg(WHITE));
    }
    legend.push(format!("VOL {v}").fg(TEXT));
    if app.cursor == 0 && app.indicators.initialized {
        let sq = if app.indicators.squeeze_on {
            "ON"
        } else {
            "OFF"
        };
        legend.push(format!("   Squeeze {sq}  ").fg(SUB));
        legend.push(
            format!("{:+.2}", app.indicators.squeeze_momentum)
                .fg(sign(app.indicators.squeeze_momentum)),
        );
        if let Some(ts) = app.indicator_time
            && app.bars.last().is_some_and(|last| ts < last.timestamp)
        {
            legend.push(format!(" · as of {}", stamp(ts, false)).fg(GOLD));
        }
    }
    line(f, a, a.height - volume_h - 1, Line::from(legend));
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

// All layers share a bar index axis. Projected points start one interval
// after the final observation, with space reserved for the quantile labels.
struct Plot<'a> {
    area: Rect,
    bars: &'a [Candle],
    forecast: Option<&'a Forecast>,
    averages: &'a [EmaPoint],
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
    ) -> Self {
        let ema_values = averages.iter().flatten().flatten().copied();
        let low = bars
            .iter()
            .map(|b| b.low)
            .chain(ema_values.clone())
            .chain(forecast.into_iter().flat_map(|fc| fc.q10.iter().copied()))
            .fold(f64::INFINITY, f64::min);
        let high = bars
            .iter()
            .map(|b| b.high)
            .chain(ema_values)
            .chain(forecast.into_iter().flat_map(|fc| fc.q90.iter().copied()))
            .fold(f64::NEG_INFINITY, f64::max);
        let pad = ((high - low) * 0.05).max(high.abs() * 0.00001).max(1e-10);
        let steps = (bars.len() - 1 + forecast.map_or(0, |fc| fc.timestamps.len())).max(1);
        Self {
            area,
            bars,
            forecast,
            averages,
            low: low - pad,
            high: high + pad,
            steps,
        }
    }

    fn x(&self, idx: usize) -> u16 {
        self.area.x + ((self.area.width - 1) as f64 * idx as f64 / self.steps as f64).round() as u16
    }

    fn y(&self, value: f64) -> u16 {
        let t = ((self.high - value) / (self.high - self.low)).clamp(0.0, 1.0);
        self.area.y + (f64::from(self.area.height - 1) * t).round() as u16
    }

    fn axes(&self, f: &mut Frame, outer: Rect, tf: Interval) {
        let a = self.area;
        let ticks = (a.height / 3).clamp(2, 5);
        let left = Rect::new(outer.x, a.y, a.x - outer.x - 1, a.height);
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
            right(f, left, row, &num(value, precision), SUB);
            for x in (a.x..a.right()).step_by(3) {
                f.buffer_mut()[(x, a.y + row)].set_char('·').set_fg(GRID);
            }
        }
        let last = self.bars.len() - 1;
        let history_width = self.x(last) - a.x + 1;
        let n = ((history_width / 9).clamp(1, 5) as usize).min(self.bars.len());
        let dates = tf.secs >= 86400 || tf.secs * last as i64 > 2 * 86400;
        for i in 0..n {
            let idx = if n == 1 { last } else { i * last / (n - 1) };
            let x = self.x(idx).saturating_sub(2).clamp(a.x, a.right() - 5);
            f.buffer_mut()
                .set_string(x, a.bottom(), stamp(self.bars[idx].timestamp, dates), SUB);
        }
        if let Some(fc) = self.forecast {
            let edge = self.x(last);
            for y in a.y..a.bottom() {
                f.buffer_mut()[(edge, y)].set_char('┊').set_fg(RULE);
            }
            let labels = Rect::new(a.right(), a.y, 4, a.height);
            let middle = self
                .y(*fc.q50.last().unwrap())
                .clamp(a.y + 1, a.bottom() - 2);
            let upper = self.y(*fc.q90.last().unwrap()).min(middle - 1);
            let lower = self.y(*fc.q10.last().unwrap()).max(middle + 1);
            for (y, label, color) in [
                (upper, " q90", SUB),
                (middle, " q50", GOLD),
                (lower, " q10", SUB),
            ] {
                line(f, labels, y - a.y, label.fg(color));
            }
            right(f, outer, a.bottom() - outer.y, &horizon(tf, fc), GOLD);
        }
    }

    fn price(&self, f: &mut Frame, candles: bool, key: &ChartKey) {
        let canvas = Canvas::default()
            .background_color(BLACK)
            .x_bounds([0.0, self.steps as f64])
            .y_bounds([self.low, self.high])
            .paint(|ctx| {
                if !self.averages.is_empty() {
                    for (i, points) in self.averages.windows(2).enumerate() {
                        for (j, color) in EMA_COLORS.iter().enumerate() {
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
                            WHITE,
                        ));
                    }
                }
                if let Some(fc) = self.forecast {
                    for (path, color) in [(&fc.q90, SUB), (&fc.q10, SUB), (&fc.q50, GOLD)] {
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
            // At low zoom, one column preserves the complete OHLC range of
            // every bar it covers instead of overwriting earlier wicks.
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
                let color = sign(bar.close - bar.open);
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
                .set_fg(WHITE);
        }
    }

    fn volume(&self, f: &mut Frame, area: Rect) {
        let mut buckets = vec![(0.0, 0.0); area.width as usize];
        for (i, bar) in self.bars.iter().enumerate() {
            let bucket = &mut buckets[(self.x(i) - area.x) as usize];
            bucket.0 += bar.volume;
            bucket.1 += bar.close - bar.open;
        }
        let max = buckets.iter().map(|b| b.0).fold(f64::EPSILON, f64::max);
        let data = buckets.iter().map(|(v, dir)| {
            SparklineBar::from((v / max * 10000.0) as u64).style(Style::new().fg(sign(*dir)))
        });
        f.render_widget(Sparkline::default().data(data).max(10000), area);
    }
}
