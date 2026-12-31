use clap::ValueEnum;
use crossterm::event::{KeyCode, KeyEvent, KeyEventKind, KeyModifiers};
use std::time::{Duration, Instant};

use crate::{
    api::{Request, Update},
    demo,
    model::*,
    prompt::Prompt,
};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, ValueEnum)]
pub enum View {
    #[default]
    Desk,
    Markets,
    Backtest,
    Alpaca,
}

pub const VIEWS: [View; 4] = [View::Desk, View::Markets, View::Backtest, View::Alpaca];

impl View {
    pub fn parse_days(self, input: &str) -> Result<u16, String> {
        let (min, max) = if self == Self::Backtest {
            (30, 2000)
        } else {
            (1, 365)
        };
        input
            .strip_suffix('d')
            .unwrap_or(input)
            .parse::<u16>()
            .ok()
            .filter(|d| (min..=max).contains(d))
            .ok_or_else(|| format!("Use a lookback of {min}–{max} days"))
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Overlay {
    Help,
    Risk,
    Ledger,
}

#[derive(Default)]
pub enum Load<T> {
    #[default]
    Idle,
    Loading,
    Ready(T),
    Error(String),
}

impl<T> Load<T> {
    fn receive(&mut self, result: anyhow::Result<T>) {
        if matches!(self, Self::Loading) {
            *self = match result {
                Ok(value) => Self::Ready(value),
                Err(err) => Self::Error(err.to_string()),
            };
        }
    }
}

pub struct App {
    pub demo: bool,
    pub view: View,
    pub key: ChartKey,
    pub feed: Option<Snapshot>,
    pub feed_error: Option<String>,
    pub last_snapshot: Option<Instant>,
    pub bars: Vec<Candle>,
    pub indicators: Indicators,
    pub indicator_time: Option<i64>,
    pub loading_history: bool,
    pub history_error: Option<String>,
    last_history: Instant,
    last_gap: Option<i64>,
    pub forecast: Load<Forecast>,
    pub forecast_visible: bool,
    pub model: String,
    pub lab: Backtest,
    pub report: Load<Report>,
    pub broker: Load<Broker>,
    pub broker_at: Option<Instant>,
    pub prompt: Prompt,
    pub overlay: Option<Overlay>,
    pub notice: String,
    pub expanded: bool,
    pub candles: bool,
    pub ema: bool,
    pub zoom: i8,
    pub cursor: usize, // offset back from the newest bar
    pub scroll: usize,
    pub quit: bool,
    pub requests: Vec<Request>,
}

impl App {
    pub fn new(key: ChartKey, view: View, demo: bool) -> Self {
        let mut lab = Backtest {
            chart: key.clone(),
            strategy: Strategy::Adaptive,
        };
        lab.chart.days = 90;
        let mut app = Self {
            demo,
            view,
            key,
            lab,
            feed: None,
            last_snapshot: None,
            feed_error: None,
            bars: Vec::new(),
            indicators: Indicators::default(),
            indicator_time: None,
            last_history: Instant::now(),
            last_gap: None,
            loading_history: false,
            history_error: None,
            forecast: Load::Idle,
            forecast_visible: demo,
            model: "chronos3".into(),
            report: Load::Idle,
            broker: Load::Idle,
            broker_at: None,
            prompt: Prompt::default(),
            overlay: None,
            notice: String::new(),
            expanded: false,
            candles: false,
            ema: false,
            zoom: 0,
            cursor: 0,
            scroll: 0,
            quit: false,
            requests: Vec::new(),
        };
        app.request(Request::Feed(app.key.market));
        app.switch_view(view);
        app
    }

    fn request(&mut self, request: Request) {
        if self.demo {
            self.apply(demo::answer(request));
        } else {
            self.requests.push(request);
        }
    }

    pub fn symbols(&self) -> impl Iterator<Item = &String> {
        self.feed.iter().flat_map(|snap| snap.coins.keys())
    }

    pub fn quote(&self) -> Option<&Quote> {
        self.feed.as_ref()?.coins.get(&self.key.symbol)
    }

    pub fn selected_index(&self) -> usize {
        self.symbols()
            .position(|s| s == &self.key.symbol)
            .unwrap_or_default()
    }

    pub fn selected_bar(&self) -> Option<&Candle> {
        self.bars.get(self.bars.len().checked_sub(self.cursor + 1)?)
    }

    pub fn forecast_for_chart(&self) -> Option<&Forecast> {
        let Load::Ready(forecast) = &self.forecast else {
            return None;
        };
        let last = self.bars.last()?;
        (self.forecast_visible
            && self.cursor == 0
            && last.timestamp.checked_add(self.key.interval.secs)
                == forecast.timestamps.first().copied())
        .then_some(forecast)
    }

    fn load_history(&mut self, refresh: bool) {
        self.loading_history = true;
        self.history_error = None;
        self.request(Request::History(self.key.clone(), refresh));
    }

    fn predict(&mut self, note: &str) {
        self.forecast_visible = true;
        self.cursor = 0;
        self.forecast = Load::Loading;
        self.request(Request::Forecast(
            self.key.clone(),
            self.model.clone(),
            note.into(),
        ));
    }

    fn inspect_account(&mut self) {
        if !matches!(self.broker, Load::Loading) {
            self.broker = Load::Loading;
            self.request(Request::Alpaca);
        }
    }

    fn switch_view(&mut self, view: View) {
        self.view = view;
        self.scroll = 0;
        match view {
            View::Desk if !self.loading_history && self.bars.is_empty() => {
                self.load_history(false);
                if self.demo && self.forecast_visible {
                    self.predict("");
                }
            }
            View::Desk if !self.demo => self.sync_desk(false),
            View::Alpaca => self.inspect_account(),
            _ => {}
        }
    }

    fn select(&mut self, key: ChartKey) -> Result<(), String> {
        key.validate()?;
        if self.key == key {
            return Ok(());
        }
        let market_changed = key.market != self.key.market;
        self.key = key;
        self.bars.clear();
        self.indicators = Indicators::default();
        self.indicator_time = None;
        self.history_error = None;
        self.loading_history = false;
        self.last_gap = None;
        self.cursor = 0;
        self.forecast = Load::Idle;
        self.forecast_visible &= self.demo;
        if !matches!(self.report, Load::Loading) {
            self.lab.chart = ChartKey {
                days: self.lab.chart.days,
                ..self.key.clone()
            };
            if self.key.market == Market::Stocks && self.lab.strategy == Strategy::Carry {
                self.lab.strategy = Strategy::Adaptive;
            }
            self.report = Load::Idle;
        }
        if market_changed {
            self.feed = None;
            self.last_snapshot = None;
            self.feed_error = None;
            self.request(Request::Feed(self.key.market));
        }
        if self.view == View::Desk {
            self.load_history(false);
            if self.forecast_visible {
                self.predict("");
            }
        }
        Ok(())
    }

    fn move_selection(&mut self, delta: isize) -> Result<(), String> {
        if self.view == View::Alpaca {
            let len = if let Load::Ready(b) = &self.broker {
                b.positions.len().max(b.open_orders.len())
            } else {
                0
            };
            self.scroll = self
                .scroll
                .saturating_add_signed(delta)
                .min(len.saturating_sub(1));
            return Ok(());
        }
        let n = self.symbols().count();
        if n > 0 {
            let idx = (self.selected_index() as isize + delta).rem_euclid(n as isize) as usize;
            let symbol = self.symbols().nth(idx).unwrap().clone();
            self.select(ChartKey {
                symbol,
                ..self.key.clone()
            })?;
        }
        Ok(())
    }

    pub fn apply(&mut self, update: Update) {
        match update {
            Update::Feed(feed) if feed.market_type == self.key.market => {
                let reconnect = self.feed_error.take().is_some();
                self.last_snapshot = Some(Instant::now());
                self.feed = Some(feed);
                if !self.demo && self.view == View::Desk {
                    self.sync_desk(reconnect);
                }
            }
            Update::Disconnected(reason) => self.feed_error = Some(reason),
            Update::History(result) if self.loading_history => {
                self.loading_history = false;
                self.last_history = Instant::now();
                match result {
                    Ok(history) => {
                        let selected = (self.cursor != 0)
                            .then(|| self.selected_bar().map(|b| b.timestamp))
                            .flatten();
                        self.bars = history.candles;
                        self.indicators = history.latest_indicators;
                        self.indicator_time = self.bars.last().map(|b| b.timestamp);
                        self.cursor = selected.map_or(0, |ts| {
                            let index = self.bars.partition_point(|bar| bar.timestamp < ts);
                            self.bars.len().saturating_sub(index + 1)
                        });
                    }
                    Err(err) => self.history_error = Some(err.to_string()),
                }
                if !self.demo && self.view == View::Desk {
                    // The first WS snapshot can arrive before cached history.
                    // Check that join for a gap in either arrival order.
                    self.sync_desk(false);
                }
            }
            Update::Forecast(result) => self.forecast.receive(result),
            Update::Backtest(result) => self.report.receive(result),
            Update::Alpaca(result) => {
                self.broker_at = Some(Instant::now());
                self.broker.receive(result);
            }
            _ => {}
        }
    }

    // Feed snapshots continue to arrive on other tabs. Catch up immediately
    // on returning to the Desk, even if the next broadcast is delayed.
    fn sync_desk(&mut self, reconnect: bool) {
        let previous = self.bars.last().map(|bar| bar.timestamp);
        self.merge_stream();
        if self.loading_history {
            return;
        }
        let elapsed = self.last_history.elapsed();
        let retry =
            self.history_error.is_some() && (reconnect || elapsed > Duration::from_secs(30));
        // Unlike stocks, crypto has no overnight session break. Request a
        // backfill once when a gap first appears in the newly appended bars.
        let gap = previous.and_then(|ts| {
            let start = self.bars.partition_point(|bar| bar.timestamp <= ts);
            let mut last = ts;
            self.bars[start..].iter().find_map(|bar| {
                let missing = self.key.has_gap(last, bar.timestamp).then_some(last);
                last = bar.timestamp;
                missing
            })
        });
        // A refresh can itself return cached history. Never re-request the
        // same missing interval in a loop when its provider is unavailable.
        let backfill = gap.is_some() && gap != self.last_gap;
        if backfill {
            self.last_gap = gap;
        }
        // Interval-specific indicators come from history even when the
        // current price has already advanced on the stream.
        let changed = self.key.interval != self.key.market.native_interval()
            && self
                .quote()
                .and_then(|q| q.candles.last())
                .zip(self.indicator_time)
                .is_some_and(|(tick, last)| {
                    tick.timestamp.saturating_sub(last) >= self.key.interval.secs
                });
        if backfill || retry || (changed && elapsed >= Duration::from_secs(60)) {
            self.load_history(backfill || changed);
        }
    }

    // A new snapshot can contain hundreds of already seen bars. Replace the
    // current candle by timestamp, never add its cumulative volume twice.
    fn merge_stream(&mut self) {
        let Some(quote) = self
            .feed
            .as_ref()
            .and_then(|s| s.coins.get(&self.key.symbol))
        else {
            return;
        };
        let native = self.key.market.native_interval().secs;
        let interval = self.key.interval.secs;
        if interval < native || quote.candles.is_empty() {
            return;
        }
        let before = self.bars.len();
        let start = self.bars.last().map_or(0, |b| b.timestamp);
        let first = quote.candles.partition_point(|bar| bar.timestamp < start);
        let recent = &quote.candles[first..];
        if interval == native {
            if recent.is_empty() {
                return;
            }
            let mut incoming = recent;
            if let Some(last) = self.bars.last()
                && last.timestamp == recent[0].timestamp
            {
                // Binance volume accumulates within a minute. A slower
                // snapshot must not roll back a more recent REST result.
                if self.key.market == Market::Crypto && recent[0].volume < last.volume {
                    incoming = &recent[1..];
                    if incoming.is_empty() {
                        return;
                    }
                } else {
                    self.bars.pop();
                }
            }
            self.bars.extend_from_slice(incoming);
            self.indicators = quote.indicators.clone();
            self.indicator_time = self.bars.last().map(|b| b.timestamp);
        } else if self.key.market == Market::Crypto {
            // Binance bars use UTC boundaries. Do not guess exchange-session
            // boundaries for stocks or synthesize OHLCV across missing bars.
            for bars in recent.chunk_by(|a, b| a.timestamp / interval == b.timestamp / interval) {
                let mut bar = bars[0];
                // Only the newest bucket may still be forming. A short
                // earlier bucket would replace a complete REST bar with a
                // partial one after a feed gap.
                let forming =
                    bars.last().map(|b| b.timestamp) == recent.last().map(|b| b.timestamp);
                if bar.timestamp % interval != 0
                    || (!forming && bars.len() as i64 != interval / native)
                    || !bars.windows(2).all(|pair| {
                        pair[0].timestamp.checked_add(native) == Some(pair[1].timestamp)
                    })
                {
                    continue;
                }
                for tick in &bars[1..] {
                    bar.high = bar.high.max(tick.high);
                    bar.low = bar.low.min(tick.low);
                    bar.close = tick.close;
                    bar.volume += tick.volume;
                }
                if let Some(prev) = self
                    .bars
                    .last()
                    .filter(|prev| prev.timestamp == bar.timestamp)
                {
                    // An older partial snapshot can arrive after an HTTP
                    // refresh. Its cumulative volume must not roll back a
                    // more complete candle for the same Binance interval.
                    if forming
                        && (bars.len() as i64) < interval / native
                        && bar.volume < prev.volume
                    {
                        continue;
                    }
                    self.bars.pop();
                }
                self.bars.push(bar);
            }
        }
        if self.cursor > 0 {
            self.cursor += self.bars.len().saturating_sub(before);
        }
        let limit = (i64::from(self.key.days) * 86400 / interval + 1).min(3000) as usize;
        let drop = self.bars.len().saturating_sub(limit);
        self.bars.drain(..drop);
        self.cursor = self.cursor.min(self.bars.len().saturating_sub(1));
    }

    fn start_backtest(&mut self, spec: Backtest) -> Result<(), String> {
        if matches!(self.report, Load::Loading) {
            return Err("Backtest already running".into());
        }
        if spec.strategy == Strategy::Carry && spec.chart.market == Market::Stocks {
            return Err("Carry trend requires crypto funding data".into());
        }
        self.switch_view(View::Backtest);
        self.select(ChartKey {
            days: self.key.days,
            ..spec.chart.clone()
        })?;
        self.lab = spec.clone();
        self.report = Load::Loading;
        self.request(Request::Backtest(spec));
        Ok(())
    }

    fn refresh(&mut self) {
        if self.view == View::Desk && self.feed_error.is_some() {
            self.request(Request::Feed(self.key.market));
        }
        match self.view {
            View::Alpaca => self.inspect_account(),
            View::Desk if !self.loading_history => self.load_history(true),
            View::Markets if !self.demo => self.request(Request::Feed(self.key.market)),
            _ => {}
        }
    }

    fn switch_market(&mut self, market: Market, symbol: Option<&str>) -> Result<(), String> {
        let symbol = market.symbol(symbol.unwrap_or(market.default_symbol()))?;
        self.select(ChartKey {
            market,
            symbol,
            ..self.key.clone()
        })?;
        Ok(())
    }

    fn active_interval(&self) -> Interval {
        if self.view == View::Backtest {
            self.lab.chart.interval
        } else {
            self.key.interval
        }
    }

    fn set_period(&mut self, interval: Interval, days: Option<&str>) -> Result<(), String> {
        let days = days.map(|s| self.view.parse_days(s)).transpose()?;
        if self.view == View::Backtest {
            if matches!(self.report, Load::Loading) {
                return Err("Backtest already running".into());
            }
            if let Some(days) = days
                && self.lab.chart.days != days
            {
                self.lab.chart.days = days;
                self.report = Load::Idle;
            }
            // The chart and the backtest share an interval, but the API
            // accepts a much longer lookback for research.
            self.select(ChartKey {
                interval,
                days: self.key.days,
                ..self.lab.chart.clone()
            })
        } else {
            self.select(ChartKey {
                interval,
                days: days.unwrap_or(self.key.days),
                ..self.key.clone()
            })
        }
    }

    fn forecast_command(&mut self, options: &[&str]) -> Result<(), String> {
        self.switch_view(View::Desk);
        if options == ["off"] {
            self.forecast_visible = false;
            return Ok(());
        }
        let (model, words) = match options {
            [model @ ("ensemble" | "chronos3" | "timesfm"), rest @ ..] => (model.to_string(), rest),
            _ => (self.model.clone(), options),
        };
        let note = words.join(" ");
        if note.chars().count() > 400 {
            return Err("Forecast note exceeds 400 characters".into());
        }
        if matches!(self.forecast, Load::Loading) {
            return Err("A forecast is already running".into());
        }
        self.model = model;
        self.predict(&note);
        Ok(())
    }

    pub fn execute(&mut self, input: &str) -> Result<(), String> {
        let input = input.to_ascii_lowercase();
        let words: Vec<_> = input.split_whitespace().collect();
        match words.as_slice() {
            [] => {}
            ["quit" | "q"] => self.quit = true,
            ["desk"] => self.switch_view(View::Desk),
            ["markets"] => self.switch_view(View::Markets),
            ["alpaca"] => self.switch_view(View::Alpaca),
            ["risk"] => self.overlay = Some(Overlay::Risk),
            ["ledger" | "positions" | "trades"] => {
                self.switch_view(View::Desk);
                self.overlay = Some(Overlay::Ledger);
            }
            ["?" | "help"] => self.overlay = Some(Overlay::Help),
            ["refresh"] => self.refresh(),
            [mode @ ("line" | "candles")] => {
                self.candles = *mode == "candles";
                self.switch_view(View::Desk);
            }
            ["ema"] | ["ema", "on" | "off"] => {
                self.ema = words.get(1).map_or(!self.ema, |mode| *mode == "on");
                self.switch_view(View::Desk);
            }
            [market @ ("stocks" | "crypto"), args @ ..] if args.len() <= 1 => {
                let market = if *market == "crypto" {
                    Market::Crypto
                } else {
                    Market::Stocks
                };
                self.switch_market(market, args.first().copied())?;
                self.switch_view(View::Desk);
            }
            ["tf", tf, args @ ..] if args.len() <= 1 => {
                self.set_period(tf.parse()?, args.first().copied())?;
            }
            ["days", d] => self.set_period(self.active_interval(), Some(d))?,
            ["fc" | "forecast", args @ ..] => self.forecast_command(args)?,
            ["backtest"] => self.switch_view(View::Backtest),
            ["backtest", symbol, days, args @ ..] if args.len() <= 1 => {
                let strategy = match args.first().copied() {
                    None => self.lab.strategy,
                    Some("adaptive") => Strategy::Adaptive,
                    Some("ml" | "ml_walkforward") => Strategy::WalkForward,
                    Some("carry" | "carry_trend") => Strategy::Carry,
                    _ => return Err("Use adaptive, carry or ml".into()),
                };
                let chart = ChartKey {
                    symbol: self.key.market.symbol(symbol)?,
                    days: View::Backtest.parse_days(days)?,
                    ..self.key.clone()
                };
                self.start_backtest(Backtest { chart, strategy })?;
            }
            [
                "buy" | "sell" | "short" | "close" | "kill" | "flatten" | "order",
                ..,
            ] => {
                return Err(
                    "Read-only terminal · trading and kill-switch commands are disabled".into(),
                );
            }
            ["symbol", s] | [s] => {
                let symbol = self.key.market.symbol(s)?;
                if words.len() == 1 && !self.symbols().any(|item| item == &symbol) {
                    return Err(
                        "Unknown command or ticker · use symbol TICKER for history, ? for help"
                            .into(),
                    );
                }
                self.select(ChartKey {
                    symbol,
                    ..self.key.clone()
                })?;
                self.switch_view(View::Desk);
            }
            _ => return Err("Unknown command · press ? for examples".into()),
        }
        Ok(())
    }

    pub fn handle(&mut self, key: KeyEvent) {
        if key.kind == KeyEventKind::Release {
            return;
        }
        if key.code == KeyCode::Char('c') && key.modifiers.contains(KeyModifiers::CONTROL) {
            self.quit = true;
            return;
        }
        if key.kind == KeyEventKind::Repeat
            && !self.prompt.active
            && !matches!(
                key.code,
                KeyCode::Up
                    | KeyCode::Down
                    | KeyCode::Left
                    | KeyCode::Right
                    | KeyCode::Char('j' | 'k' | '+' | '-')
            )
        {
            return;
        }
        self.notice.clear();
        if self.overlay == Some(Overlay::Ledger) {
            let len = self
                .feed
                .as_ref()
                .map_or(0, |s| s.position_count().max(s.trades.len()));
            let last = len.saturating_sub(1);
            match key.code {
                KeyCode::Up | KeyCode::Char('k') => {
                    self.scroll = self.scroll.min(last).saturating_sub(1)
                }
                KeyCode::Down | KeyCode::Char('j') => self.scroll = (self.scroll + 1).min(last),
                KeyCode::Home => self.scroll = 0,
                KeyCode::End => self.scroll = last,
                KeyCode::Char('q') => self.quit = true,
                _ => {
                    self.scroll = 0;
                    self.overlay = None;
                }
            }
            return;
        }
        if self.overlay.take().is_some() {
            return;
        }
        let result = if self.prompt.active {
            if key.code == KeyCode::Tab {
                let completion = self.prompt.suggestion(self.symbols()).map(str::to_owned);
                if let Some(word) = completion {
                    self.prompt.complete(&word);
                }
                return;
            }
            let Some(input) = self.prompt.handle(key) else {
                return;
            };
            self.execute(&input)
        } else {
            self.shortcut(key)
        };
        if let Err(message) = result {
            self.notice = message;
        }
    }

    fn shortcut(&mut self, key: KeyEvent) -> Result<(), String> {
        use KeyCode::*;
        let desk = self.view == View::Desk;
        let lab = self.view == View::Backtest;
        if key.modifiers.contains(KeyModifiers::CONTROL) {
            if key.code == Char('k') {
                self.prompt.open("");
            }
            return Ok(());
        }
        if lab
            && matches!(self.report, Load::Loading)
            && matches!(
                key.code,
                Up | Down | Char('j' | 'k' | 'm' | 't' | 'd' | 'a')
            )
        {
            return Err("Backtest running · switch tabs to explore other symbols".into());
        }
        match key.code {
            Char('q') => self.quit = true,
            Char(':' | '/') => self.prompt.open(""),
            Char('?') | F(12) => self.overlay = Some(Overlay::Help),
            Char('1') | F(1) => self.switch_view(View::Desk),
            Char('2') | F(2) => self.switch_view(View::Markets),
            Char('3') | F(3) => self.switch_view(View::Backtest),
            Char('4') | F(4) => self.switch_view(View::Alpaca),
            Tab | BackTab => {
                let i = VIEWS.iter().position(|v| v == &self.view).unwrap();
                let delta = if key.code == Tab { 1 } else { 3 };
                self.switch_view(VIEWS[(i + delta) % VIEWS.len()]);
            }
            Char('r') => self.refresh(),
            Enter if self.view == View::Markets => self.switch_view(View::Desk),
            Enter if self.view == View::Alpaca => self.inspect_account(),
            Up | Char('k') => self.move_selection(-1)?,
            Down | Char('j') => self.move_selection(1)?,
            Char('m') if self.view != View::Alpaca => {
                let market = if self.key.market == Market::Crypto {
                    Market::Stocks
                } else {
                    Market::Crypto
                };
                self.switch_market(market, None)?;
            }
            Char('t') if desk || lab => {
                let i = INTERVALS
                    .iter()
                    .position(|&v| v == self.active_interval())
                    .unwrap();
                self.set_period(INTERVALS[(i + 1) % INTERVALS.len()], None)?;
            }
            Char('d') if desk => {
                let days = [1, 7, 14, 30, 90, 180, 365]
                    .into_iter()
                    .find(|&d| d > self.key.days)
                    .unwrap_or(1);
                self.select(ChartKey {
                    days,
                    ..self.key.clone()
                })?;
            }
            Char('d' | 'a') if lab && !matches!(self.report, Load::Loading) => {
                if key.code == Char('a') {
                    self.lab.strategy = self.lab.strategy.next(self.lab.chart.market);
                } else {
                    self.lab.chart.days = [30, 90, 180, 365, 730, 1500]
                        .into_iter()
                        .find(|&d| d > self.lab.chart.days)
                        .unwrap_or(30);
                }
                self.report = Load::Idle;
            }
            Enter if lab => self.start_backtest(self.lab.clone())?,
            Char('f') if desk => {
                if self.forecast_visible && !matches!(self.forecast, Load::Error(_)) {
                    self.forecast_visible = false;
                } else if matches!(self.forecast, Load::Loading) {
                    self.forecast_visible = true;
                } else {
                    self.predict("");
                }
            }
            Char('c') if desk => self.candles = !self.candles,
            Char('e') if desk => self.ema = !self.ema,
            Char('p') if desk => self.overlay = Some(Overlay::Ledger),
            Char('z') if desk => self.expanded = !self.expanded,
            Char('+' | '=') if desk => self.zoom = (self.zoom + 1).min(3),
            Char('-') if desk => self.zoom = (self.zoom - 1).max(-5),
            Left | Right | PageUp | PageDown if desk => {
                let step = match key.code {
                    Left => 1,
                    Right => -1,
                    PageUp => 20,
                    _ => -20,
                };
                self.cursor = self
                    .cursor
                    .saturating_add_signed(step)
                    .min(self.bars.len().saturating_sub(1));
            }
            Home if desk => self.cursor = self.bars.len().saturating_sub(1),
            End if desk => self.cursor = 0,
            Esc if desk => {
                self.cursor = 0;
                self.zoom = 0;
                self.expanded = false;
            }
            Esc => self.switch_view(View::Desk),
            Char('b' | 's' | 'x' | 'K') => {
                return Err("Read-only · orders and kill switch disabled".into());
            }
            _ => {}
        }
        Ok(())
    }
}
