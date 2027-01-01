use std::{
    path::PathBuf,
    time::{Duration, Instant},
};

use clap::ValueEnum;
use crossterm::event::{
    KeyCode, KeyEvent, KeyEventKind, KeyModifiers, MouseButton, MouseEvent, MouseEventKind,
};
use ratatui::layout::Rect;

use crate::{
    api::{Request, Update},
    demo,
    model::*,
    prompt::Prompt,
};

const DEFAULT_ORDER_USD: u32 = 2_000;
const ORDER_USD_RANGE: std::ops::RangeInclusive<u32> = 10..=50_000;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, ValueEnum)]
pub enum View {
    #[default]
    Desk,
    Markets,
    Depth,
    Backtest,
    Alpaca,
    Gpu,
    #[value(alias = "auto")]
    Automation,
}

pub const VIEWS: [View; 7] = [
    View::Desk,
    View::Markets,
    View::Depth,
    View::Backtest,
    View::Alpaca,
    View::Gpu,
    View::Automation,
];

/// Rendering and mouse hit-testing share the exact same tab labels.
pub fn navigation(width: u16) -> (&'static str, [&'static str; 7], bool) {
    let brand = if width < 108 {
        " QV "
    } else {
        " QUANTIVISION "
    };
    let names = if width < 84 {
        ["Dsk", "Mkt", "L2", "Lab", "Alp", "GPU", "Auto"]
    } else {
        [
            "Desk", "Markets", "Depth", "Backtest", "Alpaca", "GPU", "Auto",
        ]
    };
    (brand, names, width >= 120)
}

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

#[derive(Clone, PartialEq, Eq)]
pub enum Overlay {
    Help,
    Risk,
    Ledger,
    Alerts,
    ConfirmTrade(TradeAction),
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
    persist_preferences: bool,
    pub trade_enabled: bool,
    pub alpaca_paper: bool,
    /// Dollar size of the next Alpaca paper order
    pub order_usd: u32,
    pub theme: ThemeKind,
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
    pub depth: DepthState,
    pub boot: Load<BootStatus>,
    pub boot_at: Option<Instant>,
    pub prompt: Prompt,
    pub overlay: Option<Overlay>,
    pub notice: String,
    pub expanded: bool,
    pub grid_mode: bool,
    pub candles: bool,
    pub ema: bool,
    pub fib: bool,
    pub vwap: bool,
    pub bb: bool,
    pub vp: bool,
    pub pos_lines: bool,
    pub oscillator: Oscillator,
    pub market_sort: MarketSort,
    pub alerts: Vec<AlertRule>,
    pub bell_pending: bool,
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
            persist_preferences: false,
            trade_enabled: false,
            alpaca_paper: false,
            order_usd: DEFAULT_ORDER_USD,
            theme: ThemeKind::Noir,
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
            depth: DepthState::default(),
            boot: Load::Idle,
            boot_at: None,
            prompt: Prompt::default(),
            overlay: None,
            notice: String::new(),
            expanded: false,
            grid_mode: false,
            candles: false,
            ema: false,
            fib: false,
            vwap: false,
            bb: false,
            vp: false,
            pos_lines: true,
            oscillator: Oscillator::Volume,
            market_sort: MarketSort::Symbol,
            alerts: Vec::new(),
            bell_pending: false,
            zoom: 0,
            cursor: 0,
            scroll: 0,
            quit: false,
            requests: Vec::new(),
        };
        app.request(Request::Feed(app.key.market));
        if demo {
            app.inspect_boot();
        }
        app.switch_view(view);
        app
    }

    pub fn with_trade(mut self, enabled: bool) -> Self {
        self.trade_enabled = enabled;
        self
    }

    pub fn with_theme(mut self, theme: ThemeKind) -> Self {
        self.theme = theme;
        self
    }

    pub fn take_bell(&mut self) -> bool {
        std::mem::take(&mut self.bell_pending)
    }

    pub fn config_path() -> Option<PathBuf> {
        if let Some(appdata) = std::env::var_os("APPDATA") {
            return Some(
                PathBuf::from(appdata)
                    .join("quantivision")
                    .join("config.json"),
            );
        }
        if let Some(xdg) = std::env::var_os("XDG_CONFIG_HOME") {
            return Some(PathBuf::from(xdg).join("quantivision").join("config.json"));
        }
        std::env::var_os("HOME").map(|h| {
            PathBuf::from(h)
                .join(".config")
                .join("quantivision")
                .join("config.json")
        })
    }

    pub fn load_user_config(&mut self) {
        // Only the interactive client opens a preferences session. Tests,
        // demos and snapshots must never overwrite a user's saved alerts.
        self.persist_preferences = !self.demo && !cfg!(test);
        let Some(path) = Self::config_path() else {
            return;
        };
        let Ok(raw) = std::fs::read_to_string(path) else {
            return;
        };
        let Ok(cfg) = serde_json::from_str::<UserConfig>(&raw) else {
            return;
        };
        self.theme = cfg.theme;
        self.candles = cfg.candles;
        self.ema = cfg.ema;
        self.fib = cfg.fib;
        self.vwap = cfg.vwap;
        self.bb = cfg.bb;
        self.vp = cfg.vp;
        self.alerts = cfg.alerts;
    }

    pub fn save_user_config(&self) {
        if !self.persist_preferences {
            return;
        }
        let Some(path) = Self::config_path() else {
            return;
        };
        if let Some(parent) = path.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let cfg = UserConfig {
            theme: self.theme,
            candles: self.candles,
            ema: self.ema,
            fib: self.fib,
            vwap: self.vwap,
            bb: self.bb,
            vp: self.vp,
            alerts: self.alerts.clone(),
        };
        if let Ok(json) = serde_json::to_string_pretty(&cfg) {
            let _ = std::fs::write(path, json);
        }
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

    pub fn sorted_market_symbols(&self) -> Vec<String> {
        let Some(feed) = &self.feed else {
            return Vec::new();
        };
        let mut items: Vec<(&String, &Quote)> = feed.coins.iter().collect();
        match self.market_sort {
            MarketSort::Symbol => {}
            MarketSort::ChangeDesc => {
                items.sort_by(|a, b| {
                    b.1.change_pct
                        .partial_cmp(&a.1.change_pct)
                        .unwrap_or(std::cmp::Ordering::Equal)
                        .then_with(|| a.0.cmp(b.0))
                });
            }
            MarketSort::PriceDesc => {
                items.sort_by(|a, b| {
                    b.1.price
                        .partial_cmp(&a.1.price)
                        .unwrap_or(std::cmp::Ordering::Equal)
                        .then_with(|| a.0.cmp(b.0))
                });
            }
            MarketSort::RsiDesc => {
                items.sort_by(|a, b| {
                    b.1.indicators
                        .rsi_14
                        .partial_cmp(&a.1.indicators.rsi_14)
                        .unwrap_or(std::cmp::Ordering::Equal)
                        .then_with(|| a.0.cmp(b.0))
                });
            }
            MarketSort::Signal => {
                let rank = |dir: &str| match dir {
                    "BUY" => 0,
                    "SELL" => 1,
                    _ => 2,
                };
                items.sort_by(|a, b| {
                    rank(&a.1.signal_direction)
                        .cmp(&rank(&b.1.signal_direction))
                        .then_with(|| {
                            b.1.signal_confidence
                                .partial_cmp(&a.1.signal_confidence)
                                .unwrap_or(std::cmp::Ordering::Equal)
                        })
                        .then_with(|| a.0.cmp(b.0))
                });
            }
        }
        items.into_iter().map(|(s, _)| s.clone()).collect()
    }

    pub fn quote(&self) -> Option<&Quote> {
        self.feed.as_ref()?.coins.get(&self.key.symbol)
    }

    pub fn selected_index(&self) -> usize {
        if self.view == View::Markets {
            return self
                .sorted_market_symbols()
                .iter()
                .position(|s| s == &self.key.symbol)
                .unwrap_or_default();
        }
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

    pub fn inspect_boot(&mut self) {
        if !matches!(self.boot, Load::Loading) {
            self.boot = Load::Loading;
            self.request(Request::BootStatus);
        }
    }

    fn subscribe_depth(&mut self) {
        let symbol = self.key.symbol.clone();
        if self.key.market == Market::Crypto || self.demo {
            if self.depth.symbol != symbol || (!self.depth.connected && self.depth.bids.is_empty())
            {
                self.depth = DepthState {
                    symbol: symbol.clone(),
                    ..DepthState::default()
                };
                self.request(Request::Depth(symbol));
            }
        } else {
            self.depth = DepthState {
                symbol,
                error: Some(
                    "Direct Binance L2 orderbook is available for crypto pairs (press m)".into(),
                ),
                ..DepthState::default()
            };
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
            View::Depth => self.subscribe_depth(),
            View::Alpaca => self.inspect_account(),
            View::Gpu => self.inspect_boot(),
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
        match self.view {
            View::Desk => {
                self.load_history(false);
                if self.forecast_visible {
                    self.predict("");
                }
            }
            View::Depth => self.subscribe_depth(),
            _ => {}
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
        let symbols = if self.view == View::Markets {
            self.sorted_market_symbols()
        } else {
            self.symbols().cloned().collect()
        };
        let n = symbols.len();
        if n > 0 {
            let current = symbols
                .iter()
                .position(|s| s == &self.key.symbol)
                .unwrap_or_default();
            let idx = (current as isize + delta).rem_euclid(n as isize) as usize;
            let symbol = symbols[idx].clone();
            self.select(ChartKey {
                symbol,
                ..self.key.clone()
            })?;
        }
        Ok(())
    }

    fn evaluate_alerts(&mut self) {
        let Some(feed) = &self.feed else { return };
        let mut fired = None;
        for rule in &mut self.alerts {
            if rule.triggered {
                continue;
            }
            if let Some(q) = feed.coins.get(&rule.symbol)
                && rule.evaluate(q.price, q.indicators.rsi_14)
            {
                rule.triggered = true;
                fired = Some(format!("ALERT · {} (px {:.2})", rule.label(), q.price));
            }
        }
        if let Some(msg) = fired {
            self.notice = msg;
            self.bell_pending = true;
        }
    }

    pub fn apply(&mut self, update: Update) {
        match update {
            Update::Feed(mut feed) if feed.market_type == self.key.market => {
                let quote_changed = !feed.delta || feed.coins.contains_key(&self.key.symbol);
                if feed.delta {
                    let Some(previous) = self.feed.take() else {
                        self.feed_error = Some("Missing initial feed snapshot".into());
                        self.refresh();
                        return;
                    };
                    feed.merge_delta(previous);
                }
                let reconnect = self.feed_error.take().is_some();
                self.last_snapshot = Some(Instant::now());
                self.feed = Some(feed);
                self.evaluate_alerts();
                if !self.demo
                    && self.view == View::Desk
                    && (quote_changed || reconnect || self.history_error.is_some())
                {
                    self.sync_desk(reconnect);
                }
            }
            Update::Disconnected(reason) => self.feed_error = Some(reason),
            Update::Depth(depth) if depth.symbol == self.key.symbol => {
                self.depth = depth;
            }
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
            Update::Boot(result) => {
                self.boot_at = Some(Instant::now());
                self.boot.receive(result);
            }
            Update::TradeResult(result) => match result {
                Ok(msg) => {
                    self.notice = msg;
                    if !self.demo && self.view == View::Alpaca {
                        self.inspect_account();
                    }
                }
                Err(err) => self.notice = format!("Execution error · {err}"),
            },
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
            View::Gpu => self.inspect_boot(),
            View::Depth => {
                self.depth.connected = false;
                self.depth.bids.clear();
                self.subscribe_depth();
            }
            View::Desk if !self.loading_history => self.load_history(true),
            View::Markets | View::Automation if !self.demo => {
                self.request(Request::Feed(self.key.market))
            }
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

    fn alert_command(&mut self, args: &[&str]) -> Result<(), String> {
        match args {
            [] | ["list"] => {
                self.overlay = Some(Overlay::Alerts);
                Ok(())
            }
            ["clear"] => {
                self.alerts.clear();
                self.save_user_config();
                self.notice = "Cleared all price & RSI alerts".into();
                Ok(())
            }
            ["reset"] => {
                for rule in &mut self.alerts {
                    rule.triggered = false;
                }
                self.save_user_config();
                self.notice = "Re-armed all alerts".into();
                Ok(())
            }
            _ => {
                // Supported shapes:
                //   > 52000                  (current symbol price)
                //   rsi < 30                 (current symbol RSI)
                //   btc > 52000              (symbol price)
                //   btc rsi < 30             (symbol RSI)
                let (symbol, metric, op_str, val_str) = match args {
                    [op @ (">" | "<"), val] => {
                        (self.key.symbol.clone(), AlertMetric::Price, *op, *val)
                    }
                    ["rsi", op @ (">" | "<"), val] => {
                        (self.key.symbol.clone(), AlertMetric::Rsi, *op, *val)
                    }
                    [sym, op @ (">" | "<"), val] => {
                        (self.key.market.symbol(sym)?, AlertMetric::Price, *op, *val)
                    }
                    [sym, m @ ("price" | "px" | "rsi"), op @ (">" | "<"), val] => (
                        self.key.market.symbol(sym)?,
                        if *m == "rsi" {
                            AlertMetric::Rsi
                        } else {
                            AlertMetric::Price
                        },
                        *op,
                        *val,
                    ),
                    _ => {
                        return Err(
                            "Usage: alert [SYM] [rsi] >|< VALUE   (e.g. alert btc > 52000, alert rsi < 30)"
                                .into(),
                        );
                    }
                };
                let threshold = val_str
                    .parse::<f64>()
                    .ok()
                    .filter(|v| v.is_finite() && *v > 0.0)
                    .ok_or_else(|| "Threshold must be a positive number".to_string())?;
                if metric == AlertMetric::Rsi && threshold > 100.0 {
                    return Err("RSI alert threshold must be between 1 and 100".into());
                }
                let op = if op_str == ">" {
                    AlertOp::Above
                } else {
                    AlertOp::Below
                };
                let rule = AlertRule {
                    symbol,
                    metric,
                    op,
                    threshold,
                    triggered: false,
                };
                self.notice = format!("Alert armed · {}", rule.label());
                self.alerts.push(rule);
                self.save_user_config();
                Ok(())
            }
        }
    }

    /// A new position on the selected execution target.
    fn open_action(&self, symbol: String, side: &'static str) -> TradeAction {
        TradeAction::Open {
            market: self.key.market,
            symbol,
            side,
            alpaca_usd: self.alpaca_paper.then_some(self.order_usd),
        }
    }

    fn queue_trade_confirmation(&mut self, action: TradeAction) -> Result<(), String> {
        if !self.trade_enabled {
            return Err(
                "Read-only terminal · pass --trade to enable orders and kill switch".into(),
            );
        }
        self.overlay = Some(Overlay::ConfirmTrade(action));
        Ok(())
    }

    fn paper_command(&mut self, args: &[&str]) -> Result<(), String> {
        if args.is_empty() {
            self.switch_view(View::Automation);
            return Ok(());
        }
        if !self.trade_enabled || self.demo {
            return Err("Read-only · connect with --trade to edit local paper automation".into());
        }
        let feed = self
            .feed
            .as_ref()
            .filter(|s| {
                s.automation.is_some()
                    && self.feed_error.is_none()
                    && self
                        .last_snapshot
                        .is_some_and(|t| t.elapsed().as_secs() <= 4)
            })
            .ok_or("Waiting for confirmed automation settings")?;
        let change = match args {
            ["on" | "resume"] if feed.kill_switch_active => {
                return Err("Local kill switch active".into());
            }
            ["on" | "resume"] => PaperChange::Entries(true),
            ["off" | "pause"] => PaperChange::Entries(false),
            ["tf", "1m"] if self.key.market == Market::Stocks => {
                return Err("Use 5m or 15m for stocks".into());
            }
            ["tf", tf @ ("1m" | "5m" | "15m")] => PaperChange::Interval(tf.to_string()),
            [
                "filter",
                mode @ ("adaptive" | "range" | "trend" | "breakout"),
            ] => PaperChange::Filter(mode.to_string()),
            ["risk", value] => {
                let bps = value
                    .trim_end_matches('%')
                    .parse::<f64>()
                    .unwrap_or_default()
                    * 100.;
                if !(1.0..=100.0).contains(&bps.round()) || (bps - bps.round()).abs() > 1e-8 {
                    return Err("Use 0.01–1.00 percent, e.g. /auto risk 0.25".into());
                }
                PaperChange::RiskBps(bps.round() as u16)
            }
            _ => {
                return Err(
                    "Use auto on|off, auto tf 5m, auto filter trend or auto risk 0.25".into(),
                );
            }
        };
        if !matches!(change, PaperChange::Entries(_)) && feed.auto_trade_enabled {
            return Err("Pause local entries with /auto off before changing settings".into());
        }
        self.queue_trade_confirmation(TradeAction::Automation {
            market: self.key.market,
            change,
        })
    }

    pub fn execute(&mut self, input: &str) -> Result<(), String> {
        let input = input.to_ascii_lowercase();
        let words: Vec<_> = input.split_whitespace().collect();
        match words.as_slice() {
            [] => {}
            ["quit" | "q"] => self.quit = true,
            ["desk"] => self.switch_view(View::Desk),
            ["markets"] => self.switch_view(View::Markets),
            ["depth" | "book" | "l2"] => self.switch_view(View::Depth),
            ["alpaca"] => self.switch_view(View::Alpaca),
            ["gpu" | "telemetry" | "boot"] => self.switch_view(View::Gpu),
            ["auto" | "automation", args @ ..] => self.paper_command(args)?,
            ["risk"] => self.overlay = Some(Overlay::Risk),
            ["alerts"] => self.overlay = Some(Overlay::Alerts),
            ["alert", args @ ..] => self.alert_command(args)?,
            ["ledger" | "positions" | "trades"] => {
                self.switch_view(View::Desk);
                self.overlay = Some(Overlay::Ledger);
            }
            ["?" | "help"] => self.overlay = Some(Overlay::Help),
            ["refresh"] => self.refresh(),
            [mode @ ("line" | "candles")] => {
                self.candles = *mode == "candles";
                self.save_user_config();
                self.switch_view(View::Desk);
            }
            ["ema"] | ["ema", "on" | "off"] => {
                self.ema = words.get(1).map_or(!self.ema, |mode| *mode == "on");
                self.save_user_config();
                self.switch_view(View::Desk);
            }
            ["fib"] | ["fib", "on" | "off"] => {
                self.fib = words.get(1).map_or(!self.fib, |mode| *mode == "on");
                self.save_user_config();
                self.notice = format!(
                    "Auto-Fibonacci & Golden Pocket {}",
                    if self.fib { "ON" } else { "OFF" }
                );
                self.switch_view(View::Desk);
            }
            ["vwap"] | ["vwap", "on" | "off"] => {
                self.vwap = words.get(1).map_or(!self.vwap, |mode| *mode == "on");
                self.save_user_config();
                self.switch_view(View::Desk);
            }
            ["bb"] | ["bb", "on" | "off"] => {
                self.bb = words.get(1).map_or(!self.bb, |mode| *mode == "on");
                self.save_user_config();
                self.switch_view(View::Desk);
            }
            ["vp"] | ["vp", "on" | "off"] => {
                self.vp = words.get(1).map_or(!self.vp, |mode| *mode == "on");
                self.save_user_config();
                self.switch_view(View::Desk);
            }
            ["overlay", target] => {
                match *target {
                    "all" | "on" => {
                        self.ema = true;
                        self.fib = true;
                        self.vwap = true;
                        self.bb = true;
                        self.vp = true;
                        self.pos_lines = true;
                    }
                    "off" | "none" => {
                        self.ema = false;
                        self.fib = false;
                        self.vwap = false;
                        self.bb = false;
                        self.vp = false;
                        self.pos_lines = false;
                    }
                    "fib" => self.fib = !self.fib,
                    "vwap" => self.vwap = !self.vwap,
                    "bb" => self.bb = !self.bb,
                    "vp" => self.vp = !self.vp,
                    "ema" => self.ema = !self.ema,
                    "pos" => self.pos_lines = !self.pos_lines,
                    _ => return Err("Use overlay fib|vwap|bb|vp|ema|pos|all|off".into()),
                }
                self.save_user_config();
                self.switch_view(View::Desk);
            }
            ["osc"] => {
                self.oscillator = self.oscillator.next();
                self.notice = format!("Oscillator · {}", self.oscillator.name());
                self.switch_view(View::Desk);
            }
            ["osc", kind] => {
                self.oscillator = match *kind {
                    "vol" | "volume" => Oscillator::Volume,
                    "rsi" => Oscillator::Rsi,
                    "macd" => Oscillator::Macd,
                    "sqz" | "squeeze" => Oscillator::Squeeze,
                    _ => return Err("Use osc vol|rsi|macd|sqz".into()),
                };
                self.notice = format!("Oscillator · {}", self.oscillator.name());
                self.switch_view(View::Desk);
            }
            ["grid"] | ["grid", "on" | "off"] => {
                self.grid_mode = words.get(1).map_or(!self.grid_mode, |mode| *mode == "on");
                if self.grid_mode {
                    self.expanded = false;
                }
                self.switch_view(View::Desk);
            }
            ["theme"] => {
                self.theme = self.theme.next();
                self.save_user_config();
                self.notice = format!("Theme · {}", self.theme.name().to_ascii_uppercase());
            }
            ["theme", name] => {
                self.theme = match *name {
                    "noir" | "black" => ThemeKind::Noir,
                    "slate" | "dark" => ThemeKind::Slate,
                    "amber" | "bloomberg" => ThemeKind::Amber,
                    _ => return Err("Use theme noir|slate|amber".into()),
                };
                self.save_user_config();
                self.notice = format!("Theme · {}", self.theme.name().to_ascii_uppercase());
            }
            ["sort"] => {
                self.market_sort = self.market_sort.next();
                self.notice = format!("Markets sort · {}", self.market_sort.label());
                self.switch_view(View::Markets);
            }
            ["sort", by] => {
                self.market_sort = match *by {
                    "sym" | "symbol" => MarketSort::Symbol,
                    "chg" | "change" => MarketSort::ChangeDesc,
                    "px" | "price" => MarketSort::PriceDesc,
                    "rsi" => MarketSort::RsiDesc,
                    "sig" | "signal" => MarketSort::Signal,
                    _ => return Err("Use sort sym|chg|price|rsi|sig".into()),
                };
                self.notice = format!("Markets sort · {}", self.market_sort.label());
                self.switch_view(View::Markets);
            }
            ["exec", mode] => {
                if !self.trade_enabled {
                    return Err(
                        "Read-only terminal · pass --trade to change execution target".into(),
                    );
                }
                self.alpaca_paper = match *mode {
                    "local" | "sim" => false,
                    "alpaca" | "paper" => true,
                    _ => return Err("Use exec local|alpaca".into()),
                };
                self.notice = format!(
                    "Execution target · {}",
                    if self.alpaca_paper {
                        "Alpaca Paper"
                    } else {
                        "Local Sim"
                    }
                );
            }
            ["size", amount] => {
                if !self.trade_enabled {
                    return Err("Read-only terminal · pass --trade to set an order size".into());
                }
                self.order_usd = amount
                    .trim_start_matches('$')
                    .parse()
                    .ok()
                    .filter(|usd| ORDER_USD_RANGE.contains(usd))
                    .ok_or("Use size USD, a whole amount from 10 to 50000")?;
                self.notice = format!("Alpaca paper order size · ${}", self.order_usd);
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
            ["portfolio", args @ ..] if args.len() <= 2 => {
                let mut days = self.lab.chart.days;
                let mut strategy = Strategy::PortfolioFactor;
                for arg in args {
                    if *arg == "ml" {
                        strategy = Strategy::PortfolioMl;
                    } else if *arg == "factor" {
                        strategy = Strategy::PortfolioFactor;
                    } else {
                        days = View::Backtest.parse_days(arg)?;
                    }
                }
                let chart = ChartKey {
                    days,
                    ..self.key.clone()
                };
                self.start_backtest(Backtest { chart, strategy })?;
            }
            ["backtest"] => self.switch_view(View::Backtest),
            ["backtest", symbol, days, args @ ..] if args.len() <= 1 => {
                let strategy = match args.first().copied() {
                    None => self.lab.strategy,
                    Some("adaptive") => Strategy::Adaptive,
                    Some("ml" | "ml_walkforward") => Strategy::WalkForward,
                    Some("carry" | "carry_trend") => Strategy::Carry,
                    Some("portfolio") => Strategy::PortfolioFactor,
                    Some("portfolio_ml") => Strategy::PortfolioMl,
                    _ => return Err("Use adaptive, carry, ml, portfolio or portfolio_ml".into()),
                };
                let chart = ChartKey {
                    symbol: self.key.market.symbol(symbol)?,
                    days: View::Backtest.parse_days(days)?,
                    ..self.key.clone()
                };
                self.start_backtest(Backtest { chart, strategy })?;
            }
            [
                cmd @ ("buy" | "sell" | "short" | "close" | "kill" | "flatten" | "order"
                | "reset-kill"),
                rest @ ..,
            ] => {
                if !self.trade_enabled {
                    return Err(
                        "Read-only terminal · trading and kill-switch commands are disabled".into(),
                    );
                }
                let sym = if let Some(s) = rest.first() {
                    self.key.market.symbol(s)?
                } else {
                    self.key.symbol.clone()
                };
                let action = match *cmd {
                    "buy" => self.open_action(sym, "LONG"),
                    "sell" | "short" => self.open_action(sym, "SHORT"),
                    "close" | "flatten" => TradeAction::Close {
                        market: self.key.market,
                        symbol: sym,
                        alpaca_paper: self.alpaca_paper,
                    },
                    "kill" => TradeAction::KillSwitch {
                        market: self.key.market,
                        trigger: true,
                    },
                    "reset-kill" => TradeAction::KillSwitch {
                        market: self.key.market,
                        trigger: false,
                    },
                    _ => {
                        return Err(
                            "Use buy [SYM], short [SYM], close [SYM], kill, or reset-kill".into(),
                        );
                    }
                };
                self.queue_trade_confirmation(action)?;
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

    pub fn handle_mouse(&mut self, mouse: MouseEvent, area: Rect) {
        if self.prompt.active || self.overlay.is_some() || area.width < 64 || area.height < 18 {
            return;
        }
        match mouse.kind {
            MouseEventKind::ScrollUp => match self.view {
                View::Desk => self.zoom = (self.zoom + 1).min(3),
                View::Markets | View::Alpaca | View::Depth | View::Automation => {
                    let _ = self.move_selection(-1);
                }
                _ => {}
            },
            MouseEventKind::ScrollDown => match self.view {
                View::Desk => self.zoom = (self.zoom - 1).max(-5),
                View::Markets | View::Alpaca | View::Depth | View::Automation => {
                    let _ = self.move_selection(1);
                }
                _ => {}
            },
            MouseEventKind::Down(MouseButton::Left) => {
                let x = mouse.column;
                let y = mouse.row;
                // Row 0: Header tabs click detection (must match ui::header layout)
                if y == area.y {
                    let (brand, names, bracketed) = navigation(area.width);
                    let mut cursor = area.x + brand.len() as u16;
                    for (i, name) in names.iter().enumerate() {
                        let w = if bracketed {
                            (name.len() + 6) as u16
                        } else {
                            (name.len() + 4) as u16
                        };
                        if x >= cursor && x < cursor + w {
                            self.switch_view(VIEWS[i]);
                            return;
                        }
                        cursor += w;
                    }
                    return;
                }
                // Content area click handling
                let content = Rect::new(
                    area.x,
                    area.y + 2,
                    area.width,
                    area.height.saturating_sub(4),
                );
                if y < content.y || y >= content.bottom() {
                    return;
                }
                if self.view == View::Desk
                    && !self.expanded
                    && !self.grid_mode
                    && content.width >= 76
                {
                    let side_w = (content.width / 5).clamp(18, 26);
                    if x > content.x && x < content.x + side_w - 1 && y > content.y {
                        let row = (y - content.y - 1) as usize;
                        let rows = (content.height.saturating_sub(9)).max(3) as usize;
                        if row < rows {
                            let first = (self.selected_index() + 1).saturating_sub(rows);
                            let clicked = self.symbols().nth(first + row).cloned();
                            if let Some(sym) = clicked {
                                let _ = self.select(ChartKey {
                                    symbol: sym,
                                    ..self.key.clone()
                                });
                            }
                        }
                    }
                } else if self.view == View::Markets {
                    let top_h = (content.height * 2 / 3).max(9);
                    if y >= content.y + 2 && y < content.y + top_h - 1 {
                        let row = (y - content.y - 2) as usize;
                        let size = top_h.saturating_sub(3) as usize;
                        let symbols = self.sorted_market_symbols();
                        let first = (self.selected_index() + 1).saturating_sub(size);
                        if let Some(sym) = symbols.get(first + row).cloned() {
                            if sym == self.key.symbol {
                                self.switch_view(View::Desk);
                            } else {
                                let _ = self.select(ChartKey {
                                    symbol: sym,
                                    ..self.key.clone()
                                });
                            }
                        }
                    }
                }
            }
            _ => {}
        }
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
        if let Some(Overlay::ConfirmTrade(action)) = self.overlay.clone() {
            match key.code {
                KeyCode::Char('y' | 'Y') | KeyCode::Enter => {
                    self.overlay = None;
                    self.notice = "Submitting execution request…".into();
                    self.request(Request::Trade(action));
                }
                KeyCode::Char('n' | 'N') | KeyCode::Esc => {
                    self.overlay = None;
                    self.notice = "Execution cancelled".into();
                }
                KeyCode::Char('q') => self.quit = true,
                _ => {}
            }
            return;
        }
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
                Up | Down | Char('j' | 'k' | 'm' | 't' | 'd' | 'a' | 'P')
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
            Char('3') | F(3) => self.switch_view(View::Depth),
            Char('4') | F(4) => self.switch_view(View::Backtest),
            Char('5') | F(5) => self.switch_view(View::Alpaca),
            Char('6') | F(6) => self.switch_view(View::Gpu),
            Char('7') | F(7) => self.switch_view(View::Automation),
            Char(' ') if self.view == View::Automation => {
                let enabled = self.feed.as_ref().is_some_and(|s| s.auto_trade_enabled);
                self.paper_command(&[if enabled { "off" } else { "on" }])?;
            }
            PageDown | PageUp if self.view == View::Automation => {
                let last = self
                    .feed
                    .as_ref()
                    .map_or(0, |s| s.decisions.len().saturating_sub(1));
                self.scroll = self
                    .scroll
                    .saturating_add_signed(if key.code == PageDown { 1 } else { -1 })
                    .min(last);
            }
            Tab | BackTab => {
                let i = VIEWS.iter().position(|v| v == &self.view).unwrap();
                let delta = if key.code == Tab { 1 } else { VIEWS.len() - 1 };
                self.switch_view(VIEWS[(i + delta) % VIEWS.len()]);
            }
            Char('r') => self.refresh(),
            Char('w') => {
                self.theme = self.theme.next();
                self.save_user_config();
                self.notice = format!("Theme · {}", self.theme.name().to_ascii_uppercase());
            }
            Char('A') => self.overlay = Some(Overlay::Alerts),
            Enter if matches!(self.view, View::Markets | View::Automation) => {
                self.switch_view(View::Desk)
            }
            Enter if self.view == View::Alpaca => self.inspect_account(),
            Enter if self.view == View::Gpu => self.inspect_boot(),
            Up | Char('k') => self.move_selection(-1)?,
            Down | Char('j') => self.move_selection(1)?,
            Char('m') if !matches!(self.view, View::Alpaca | View::Gpu) => {
                let market = if self.key.market == Market::Crypto {
                    Market::Stocks
                } else {
                    Market::Crypto
                };
                self.switch_market(market, None)?;
            }
            Char('o') if self.view == View::Markets => {
                self.market_sort = self.market_sort.next();
                self.notice = format!("Markets sort · {}", self.market_sort.label());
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
            Char('d' | 'a' | 'P') if lab && !matches!(self.report, Load::Loading) => {
                if key.code == Char('a') {
                    self.lab.strategy = self.lab.strategy.next(self.lab.chart.market);
                } else if key.code == Char('P') {
                    self.lab.strategy = match self.lab.strategy {
                        Strategy::PortfolioFactor => Strategy::PortfolioMl,
                        Strategy::PortfolioMl => Strategy::Adaptive,
                        _ => Strategy::PortfolioFactor,
                    };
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
            Char('c') if desk => {
                self.candles = !self.candles;
                self.save_user_config();
            }
            Char('e') if desk => {
                self.ema = !self.ema;
                self.save_user_config();
            }
            Char('i') if desk => {
                self.fib = !self.fib;
                self.save_user_config();
                self.notice = format!(
                    "Auto-Fibonacci & Golden Pocket {}",
                    if self.fib { "ON" } else { "OFF" }
                );
            }
            Char('v') if desk => {
                // Cycle institutional overlays: Off -> VWAP -> VWAP+BB -> VWAP+BB+VP -> Off
                match (self.vwap, self.bb, self.vp) {
                    (false, false, false) => {
                        self.vwap = true;
                        self.notice = "Overlays · VWAP".into();
                    }
                    (true, false, false) => {
                        self.bb = true;
                        self.notice = "Overlays · VWAP + Bollinger".into();
                    }
                    (true, true, false) => {
                        self.vp = true;
                        self.notice = "Overlays · VWAP + Bollinger + Volume Profile".into();
                    }
                    _ => {
                        self.vwap = false;
                        self.bb = false;
                        self.vp = false;
                        self.notice = "Overlays · OFF".into();
                    }
                }
                self.save_user_config();
            }
            Char('o') if desk => {
                self.oscillator = self.oscillator.next();
                self.notice = format!("Oscillator · {}", self.oscillator.name());
            }
            Char('g') if desk => {
                self.grid_mode = !self.grid_mode;
                if self.grid_mode {
                    self.expanded = false;
                }
            }
            Char('p') if desk => self.overlay = Some(Overlay::Ledger),
            Char('z') if desk => {
                self.expanded = !self.expanded;
                if self.expanded {
                    self.grid_mode = false;
                }
            }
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
                self.grid_mode = false;
            }
            Esc => self.switch_view(View::Desk),
            Char('E') if self.trade_enabled => {
                self.alpaca_paper = !self.alpaca_paper;
                self.notice = format!(
                    "Execution target · {}",
                    if self.alpaca_paper {
                        "Alpaca Paper"
                    } else {
                        "Local Sim"
                    }
                );
            }
            Char('b') => {
                let action = self.open_action(self.key.symbol.clone(), "LONG");
                self.queue_trade_confirmation(action)?;
            }
            Char('s') => {
                let action = self.open_action(self.key.symbol.clone(), "SHORT");
                self.queue_trade_confirmation(action)?;
            }
            Char('x') => {
                self.queue_trade_confirmation(TradeAction::Close {
                    market: self.key.market,
                    symbol: self.key.symbol.clone(),
                    alpaca_paper: self.alpaca_paper,
                })?;
            }
            Char('K') => {
                let halted = self.feed.as_ref().is_some_and(|f| f.kill_switch_active);
                self.queue_trade_confirmation(TradeAction::KillSwitch {
                    market: self.key.market,
                    trigger: !halted,
                })?;
            }
            _ => {}
        }
        Ok(())
    }
}
