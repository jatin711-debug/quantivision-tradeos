//! Core market, indicator, orderbook, portfolio, GPU telemetry, and alert types.
use std::{collections::BTreeMap, fmt, str::FromStr};

use clap::ValueEnum;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, ValueEnum, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Market {
    #[default]
    Crypto,
    Stocks,
}

impl Market {
    pub fn name(self) -> &'static str {
        match self {
            Self::Crypto => "crypto",
            Self::Stocks => "stocks",
        }
    }

    pub fn asset(self) -> &'static str {
        match self {
            Self::Crypto => "crypto",
            Self::Stocks => "equities",
        }
    }

    pub fn native_interval(self) -> Interval {
        match self {
            Self::Crypto => INTERVALS[0],
            Self::Stocks => INTERVALS[1],
        }
    }

    pub fn default_symbol(self) -> &'static str {
        match self {
            Self::Crypto => "BTCUSDT",
            Self::Stocks => "AAPL",
        }
    }

    pub fn default_portfolio(self) -> Vec<String> {
        match self {
            Self::Crypto => [
                "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "AVAXUSDT", "LINKUSDT",
                "ADAUSDT",
            ]
            .into_iter()
            .map(String::from)
            .collect(),
            Self::Stocks => [
                "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AMD", "JPM", "V", "SPY", "QQQ",
            ]
            .into_iter()
            .map(String::from)
            .collect(),
        }
    }

    pub fn symbol(self, input: &str) -> Result<String, String> {
        let mut text = input.trim().to_ascii_uppercase();
        if text.is_empty()
            || text.len() > 24
            || !text.starts_with(|c: char| c.is_ascii_alphanumeric())
            || !text
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || c == b'.' || c == b'-')
        {
            return Err("Expected a ticker such as BTC or AAPL".into());
        }
        if self == Self::Crypto && !text.ends_with("USDT") {
            text.push_str("USDT");
        }
        Ok(text)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Interval {
    pub name: &'static str,
    pub secs: i64,
}

pub const INTERVALS: [Interval; 6] = [
    Interval {
        name: "1m",
        secs: 60,
    },
    Interval {
        name: "5m",
        secs: 300,
    },
    Interval {
        name: "15m",
        secs: 900,
    },
    Interval {
        name: "1h",
        secs: 3600,
    },
    Interval {
        name: "4h",
        secs: 14400,
    },
    Interval {
        name: "1d",
        secs: 86400,
    },
];

impl FromStr for Interval {
    type Err = String;

    fn from_str(input: &str) -> Result<Self, Self::Err> {
        INTERVALS
            .into_iter()
            .find(|i| i.name.eq_ignore_ascii_case(input))
            .ok_or_else(|| "Use 1m, 5m, 15m, 1h, 4h or 1d".into())
    }
}

impl fmt::Display for Interval {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.name)
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ChartKey {
    pub market: Market,
    pub symbol: String,
    pub interval: Interval,
    pub days: u16,
}

impl ChartKey {
    pub fn validate(&self) -> Result<(), String> {
        if !(1..=365).contains(&self.days) {
            return Err("Chart lookback must be 1–365 days".into());
        }
        Ok(())
    }

    pub fn has_gap(&self, previous: i64, current: i64) -> bool {
        self.market == Market::Crypto && current.saturating_sub(previous) > self.interval.secs
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize)]
pub struct Candle {
    pub timestamp: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume: f64,
}

pub const EMA_PERIODS: [usize; 2] = [9, 21];
pub type EmaPoint = [Option<f64>; EMA_PERIODS.len()];

// Seed each EMA with a simple mean. Replay the loaded bars, including those
// left of the viewport, so panning and quote update frequency have no effect.
pub fn chart_emas(key: &ChartKey, bars: &[Candle]) -> impl Iterator<Item = EmaPoint> {
    let mut values = [0.0; EMA_PERIODS.len()];
    let mut count = 0;
    bars.iter().enumerate().map(move |(i, bar)| {
        if i > 0 && key.has_gap(bars[i - 1].timestamp, bar.timestamp) {
            count = 0;
        }
        count += 1;
        std::array::from_fn(|j| {
            let period = EMA_PERIODS[j];
            let weight = if count <= period {
                1.0 / count as f64
            } else {
                2.0 / (period + 1) as f64
            };
            values[j] += weight * (bar.close - values[j]);
            (count >= period).then_some(values[j])
        })
    })
}

/// Causal Auto-Fibonacci retracement levels computed from the visible swing range.
#[derive(Clone, Copy, Debug)]
pub struct FibLevel {
    pub ratio: f64,
    pub label: &'static str,
    pub price: f64,
    pub is_golden: bool,
}

pub const FIB_RATIOS: [(f64, &str, bool); 8] = [
    (0.0, "0.000", false),
    (0.236, "0.236", false),
    (0.382, "0.382", false),
    (0.500, "0.500", false),
    (0.618, "0.618", true),
    (0.650, "0.650", true),
    (0.786, "0.786", false),
    (1.0, "1.000", false),
];

pub fn chart_fib_levels(bars: &[Candle]) -> Vec<FibLevel> {
    if bars.len() < 4 {
        return Vec::new();
    }
    let (mut hi_idx, mut hi_val) = (0usize, f64::NEG_INFINITY);
    let (mut lo_idx, mut lo_val) = (0usize, f64::INFINITY);
    for (i, b) in bars.iter().enumerate() {
        if b.high > hi_val {
            hi_val = b.high;
            hi_idx = i;
        }
        if b.low < lo_val {
            lo_val = b.low;
            lo_idx = i;
        }
    }
    let span = hi_val - lo_val;
    if span <= 1e-9 {
        return Vec::new();
    }
    // Uptrend swing (low precedes high): 0 = swing high, 1 = swing low (pullback levels).
    // Downtrend swing (high precedes low): 0 = swing low, 1 = swing high (bounce levels).
    let uptrend = lo_idx <= hi_idx;
    FIB_RATIOS
        .into_iter()
        .map(|(ratio, label, is_golden)| {
            let price = if uptrend {
                hi_val - span * ratio
            } else {
                lo_val + span * ratio
            };
            FibLevel {
                ratio,
                label,
                price,
                is_golden,
            }
        })
        .collect()
}

/// Cumulative session VWAP across the given bars.
pub fn chart_vwap(bars: &[Candle]) -> Vec<f64> {
    let mut pv = 0.0;
    let mut vol = 0.0;
    bars.iter()
        .map(|b| {
            let tp = (b.high + b.low + b.close) / 3.0;
            let v = b.volume.max(1e-9);
            pv += tp * v;
            vol += v;
            pv / vol
        })
        .collect()
}

/// Rolling Bollinger Bands (period 20, 2.0 sigma): returns (upper, mid, lower).
pub fn chart_bollinger(bars: &[Candle], period: usize) -> Vec<Option<(f64, f64, f64)>> {
    bars.iter()
        .enumerate()
        .map(|(i, _)| {
            if i + 1 < period {
                return None;
            }
            let slice = &bars[i + 1 - period..=i];
            let mean = slice.iter().map(|b| b.close).sum::<f64>() / period as f64;
            let var = slice.iter().map(|b| (b.close - mean).powi(2)).sum::<f64>() / period as f64;
            let sd = var.sqrt();
            Some((mean + 2.0 * sd, mean, mean - 2.0 * sd))
        })
        .collect()
}

/// Wilder-style RSI(14) series across bars.
pub fn chart_rsi(bars: &[Candle], period: usize) -> Vec<Option<f64>> {
    let mut out = Vec::with_capacity(bars.len());
    let mut avg_gain = 0.0;
    let mut avg_loss = 0.0;
    for i in 0..bars.len() {
        if i == 0 {
            out.push(None);
            continue;
        }
        let delta = bars[i].close - bars[i - 1].close;
        let gain = delta.max(0.0);
        let loss = (-delta).max(0.0);
        if i < period {
            avg_gain += gain;
            avg_loss += loss;
            out.push(None);
        } else if i == period {
            avg_gain = (avg_gain + gain) / period as f64;
            avg_loss = (avg_loss + loss) / period as f64;
            let rsi = if avg_loss <= 1e-12 {
                100.0
            } else {
                100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
            };
            out.push(Some(rsi));
        } else {
            let p = period as f64;
            avg_gain = (avg_gain * (p - 1.0) + gain) / p;
            avg_loss = (avg_loss * (p - 1.0) + loss) / p;
            let rsi = if avg_loss <= 1e-12 {
                100.0
            } else {
                100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
            };
            out.push(Some(rsi));
        }
    }
    out
}

/// MACD(12, 26, 9) histogram series.
pub fn chart_macd_hist(bars: &[Candle]) -> Vec<Option<f64>> {
    let mut ema12 = 0.0;
    let mut ema26 = 0.0;
    let mut sig = 0.0;
    let mut out = Vec::with_capacity(bars.len());
    for (i, b) in bars.iter().enumerate() {
        if i == 0 {
            ema12 = b.close;
            ema26 = b.close;
        } else {
            ema12 += (2.0 / 13.0) * (b.close - ema12);
            ema26 += (2.0 / 27.0) * (b.close - ema26);
        }
        let macd = ema12 - ema26;
        if i < 26 {
            sig = macd;
            out.push(None);
        } else {
            sig += (2.0 / 10.0) * (macd - sig);
            out.push(Some(macd - sig));
        }
    }
    out
}

/// Squeeze Momentum proxy series (close - midline of 20-bar Donchian & SMA).
pub fn chart_squeeze_series(bars: &[Candle]) -> Vec<Option<f64>> {
    let period = 20usize;
    bars.iter()
        .enumerate()
        .map(|(i, b)| {
            if i + 1 < period {
                return None;
            }
            let win = &bars[i + 1 - period..=i];
            let hi = win.iter().map(|c| c.high).fold(f64::NEG_INFINITY, f64::max);
            let lo = win.iter().map(|c| c.low).fold(f64::INFINITY, f64::min);
            let sma = win.iter().map(|c| c.close).sum::<f64>() / period as f64;
            let mid = 0.5 * (0.5 * (hi + lo) + sma);
            let norm = (hi - lo).max(b.close * 1e-4);
            Some((b.close - mid) / norm * 10.0)
        })
        .collect()
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ThemeKind {
    #[default]
    Noir,
    Slate,
    Amber,
}

impl ThemeKind {
    pub fn name(self) -> &'static str {
        match self {
            Self::Noir => "noir",
            Self::Slate => "slate",
            Self::Amber => "amber",
        }
    }

    pub fn next(self) -> Self {
        match self {
            Self::Noir => Self::Slate,
            Self::Slate => Self::Amber,
            Self::Amber => Self::Noir,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Oscillator {
    #[default]
    Volume,
    Rsi,
    Macd,
    Squeeze,
}

impl Oscillator {
    pub fn name(self) -> &'static str {
        match self {
            Self::Volume => "VOL",
            Self::Rsi => "RSI",
            Self::Macd => "MACD",
            Self::Squeeze => "SQZ",
        }
    }

    pub fn next(self) -> Self {
        match self {
            Self::Volume => Self::Rsi,
            Self::Rsi => Self::Macd,
            Self::Macd => Self::Squeeze,
            Self::Squeeze => Self::Volume,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum MarketSort {
    #[default]
    Symbol,
    ChangeDesc,
    PriceDesc,
    RsiDesc,
    Signal,
}

impl MarketSort {
    pub fn label(self) -> &'static str {
        match self {
            Self::Symbol => "SYM",
            Self::ChangeDesc => "CHG%",
            Self::PriceDesc => "PRICE",
            Self::RsiDesc => "RSI",
            Self::Signal => "SIG",
        }
    }

    pub fn next(self) -> Self {
        match self {
            Self::Symbol => Self::ChangeDesc,
            Self::ChangeDesc => Self::PriceDesc,
            Self::PriceDesc => Self::RsiDesc,
            Self::RsiDesc => Self::Signal,
            Self::Signal => Self::Symbol,
        }
    }
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Indicators {
    pub initialized: bool,
    pub regime: String,
    pub rsi_14: f64,
    pub atr_14: f64,
    pub squeeze_on: bool,
    pub squeeze_momentum: f64,
    pub smc_trend: i8,
    pub vp_poc: f64,
    pub vp_vah: f64,
    pub vp_val: f64,
}

#[derive(Debug, Deserialize)]
pub struct History {
    pub symbol: String,
    pub timeframe: String,
    pub candles: Vec<Candle>,
    pub latest_indicators: Indicators,
}

#[derive(Debug, Default, Deserialize)]
pub struct Quote {
    #[serde(default)]
    pub candles_delta: bool,
    #[serde(default)]
    pub automation: Option<DecisionState>,
    pub price: f64,
    pub change_pct: f64,
    pub candles: Vec<Candle>,
    pub indicators: Indicators,
    pub signal_direction: String,
    pub signal_confidence: f64,
    pub positions: Vec<Position>,
}

impl Quote {
    // The server can append a second preload when another client selects an
    // existing ticker. Keep the last update at each timestamp, in time order.
    pub fn normalize_candles(&mut self) {
        if self
            .candles
            .windows(2)
            .all(|w| w[0].timestamp < w[1].timestamp)
        {
            return;
        }
        self.candles.sort_by_key(|bar| bar.timestamp);
        self.candles.dedup_by(|later, earlier| {
            if later.timestamp != earlier.timestamp {
                return false;
            }
            *earlier = *later;
            true
        });
    }
}

#[derive(Debug, Deserialize)]
pub struct Position {
    pub side: String,
    pub size: f64,
    pub entry_price: f64,
    pub unrealized_pnl: f64,
    pub stop_loss: f64,
    pub take_profit: f64,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub bars_held: u32,
    #[serde(default)]
    pub entry_time: String,
}

#[derive(Debug, Default, Deserialize)]
pub struct Trade {
    pub symbol: String,
    pub side: String,
    pub time: String,
    pub pnl: f64,
    pub size: f64,
    pub entry_price: f64,
    pub exit_price: f64,
    pub fees: f64,
    pub reason: String,
    #[serde(default)]
    pub source: String,
    #[serde(default)]
    pub entry_time: String,
    #[serde(default)]
    pub entry_reason: String,
    #[serde(default)]
    pub bars_held: u32,
}

#[derive(Debug, Deserialize)]
pub struct Automation {
    pub strategy: String,
    pub timeframe: String,
    pub native_timeframe: String,
    pub max_holding_bars: u32,
    pub risk_pct: f64,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct DecisionState {
    pub status: String,
    pub reason: String,
    pub last_evaluation: Option<i64>,
    pub next_evaluation: Option<i64>,
    pub regime: String,
    pub checks: BTreeMap<String, bool>,
    pub bars: u32,
    pub warmup: u32,
    pub cooldown: u32,
    pub stale: bool,
}

#[derive(Debug, Deserialize)]
pub struct DecisionEvent {
    pub symbol: String,
    pub at: i64,
    pub status: String,
    pub reason: String,
}

#[derive(Debug, Default, Deserialize)]
pub struct Snapshot {
    pub market_type: Market,
    pub capital: f64,
    pub total_pnl: f64,
    pub gross_exposure: f64,
    pub drawdown_pct: f64,
    pub max_drawdown_limit_pct: f64,
    pub daily_pnl_pct: f64,
    pub max_daily_loss_limit_pct: f64,
    pub kill_switch_active: bool,
    pub kill_switch_reason: String,
    pub auto_trade_enabled: bool,
    pub coins: BTreeMap<String, Quote>,
    #[serde(default)]
    pub trades: Vec<Trade>,
    #[serde(default)]
    pub decisions: Vec<DecisionEvent>,
    #[serde(default)]
    pub automation: Option<Automation>,
    #[serde(default)]
    pub server_time: i64,
    #[serde(default)]
    pub delta: bool,
    #[serde(default)]
    pub keep_trades: bool,
    #[serde(default)]
    pub keep_decisions: bool,
    #[serde(default)]
    pub removed_symbols: Vec<String>,
}

impl Snapshot {
    /// Consume the previous snapshot to reuse each existing history buffer.
    /// A confirmed close can replace a partial at the same timestamp.
    pub fn merge_delta(&mut self, mut previous: Snapshot) {
        for symbol in self.removed_symbols.drain(..) {
            previous.coins.remove(&symbol);
        }
        for (symbol, mut quote) in std::mem::take(&mut self.coins) {
            if quote.candles_delta
                && let Some(old) = previous.coins.get_mut(&symbol)
            {
                let mut bars = std::mem::take(&mut old.candles);
                if let Some(first) = quote.candles.first() {
                    bars.truncate(bars.partition_point(|bar| bar.timestamp < first.timestamp));
                    bars.append(&mut quote.candles);
                    bars.drain(..bars.len().saturating_sub(1500));
                }
                quote.candles = bars;
                quote.candles_delta = false;
            }
            previous.coins.insert(symbol, quote);
        }
        self.coins = previous.coins;
        if self.keep_trades {
            self.trades = previous.trades;
        }
        if self.keep_decisions {
            self.decisions = previous.decisions;
        }
        self.delta = false;
    }

    pub fn position_count(&self) -> usize {
        self.coins.values().map(|q| q.positions.len()).sum()
    }
}

#[derive(Debug, Deserialize)]
pub struct Forecast {
    pub symbol: String,
    pub timeframe: String,
    pub model_used: String,
    pub is_fallback: bool,
    pub fallback_reason: String,
    pub timestamps: Vec<i64>,
    pub q10: Vec<f64>,
    pub q50: Vec<f64>,
    pub q90: Vec<f64>,
    pub text_steering_applied: bool,
    #[serde(default)]
    pub latency_ms: f64,
    #[serde(default)]
    pub expected_return_pct: f64,
    #[serde(default)]
    pub suggested_sl: f64,
    #[serde(default)]
    pub suggested_tp: f64,
}

impl Forecast {
    pub fn validate(&self, key: &ChartKey) -> Result<(), String> {
        let n = self.timestamps.len();
        if self.symbol != key.symbol
            || self.timeframe != key.interval.name
            || !(1..=64).contains(&n)
            || [self.q10.len(), self.q50.len(), self.q90.len()] != [n; 3]
            || self
                .timestamps
                .windows(2)
                .any(|ts| ts[0].checked_add(key.interval.secs) != Some(ts[1]))
            || (0..n).any(|i| !(self.q10[i] <= self.q50[i] && self.q50[i] <= self.q90[i]))
        {
            return Err("Forecast does not match the selected chart or has invalid bands".into());
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Strategy {
    #[default]
    Adaptive,
    Carry,
    WalkForward,
    PortfolioFactor,
    PortfolioMl,
}

impl Strategy {
    pub fn name(self) -> &'static str {
        match self {
            Self::Adaptive => "adaptive",
            Self::Carry => "carry_trend",
            Self::WalkForward => "ml_walkforward",
            Self::PortfolioFactor => "portfolio",
            Self::PortfolioMl => "portfolio_ml",
        }
    }

    pub fn is_portfolio(self) -> bool {
        matches!(self, Self::PortfolioFactor | Self::PortfolioMl)
    }

    pub fn next(self, market: Market) -> Self {
        match self {
            Self::Adaptive if market == Market::Crypto => Self::Carry,
            Self::Adaptive | Self::Carry => Self::WalkForward,
            Self::WalkForward => Self::PortfolioFactor,
            Self::PortfolioFactor => Self::PortfolioMl,
            Self::PortfolioMl => Self::Adaptive,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Backtest {
    pub chart: ChartKey,
    pub strategy: Strategy,
}

impl Backtest {
    pub fn bars(&self) -> i64 {
        (i64::from(self.chart.days) * 86400 / self.chart.interval.secs).clamp(200, 5000)
    }
}

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Report {
    pub symbol: String,
    pub timeframe: String,
    #[serde(alias = "oos_total_return_pct")]
    pub total_return_pct: f64,
    #[serde(alias = "oos_avg_sharpe")]
    pub sharpe_ratio: f64,
    /// Chance that the true Sharpe ratio is above zero. Older servers do not send it.
    #[serde(alias = "oos_sharpe_confidence_pct")]
    pub sharpe_confidence_pct: Option<f64>,
    #[serde(alias = "oos_max_drawdown_pct")]
    pub max_drawdown_pct: f64,
    #[serde(alias = "oos_total_trades")]
    pub total_trades: u64,
    #[serde(alias = "oos_win_rate_pct")]
    pub win_rate_pct: f64,
    pub bars_processed: Option<u64>,
    pub final_equity: Option<f64>,
    pub total_commissions: Option<f64>,
    pub oos_avg_auc: Option<f64>,
    pub oos_avg_rank_ic: Option<f64>,
    pub maker_fills: Option<u64>,
    pub taker_fills: Option<u64>,
    pub symbols: Vec<String>,
    pub pnl_by_symbol: BTreeMap<String, f64>,
    pub equity_curve: Vec<Equity>,
    pub folds: Vec<Fold>,
}

#[derive(Debug, Deserialize)]
pub struct Equity {
    pub equity: f64,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Fold {
    pub oos_return_pct: f64,
    pub oos_sharpe: f64,
    pub oos_trades: u64,
    pub oos_rank_ic: Option<f64>,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Broker {
    pub connected: bool,
    pub mode: String,
    pub reason: String,
    pub error: String,
    pub account: Option<Account>,
    pub positions: Vec<BrokerPosition>,
    pub open_orders: Vec<OpenOrder>,
}

#[derive(Debug, Deserialize)]
pub struct Account {
    pub equity: f64,
    pub cash: f64,
    pub buying_power: f64,
    pub day_pnl: f64,
    pub trading_blocked: bool,
}

#[derive(Debug, Deserialize)]
pub struct BrokerPosition {
    pub symbol: String,
    pub side: String,
    pub qty: f64,
    pub avg_entry_price: f64,
    pub current_price: f64,
    pub unrealized_pl: f64,
}

#[derive(Debug, Deserialize)]
pub struct OpenOrder {
    pub symbol: String,
    pub side: String,
    pub qty: f64,
    pub order_type: String,
    pub limit_price: Option<f64>,
    pub status: String,
}

/// Live L2 Orderbook & Trade Tape (streamed directly in Rust from Binance WS or demo)
#[derive(Clone, Copy, Debug, Default)]
pub struct BookLevel {
    pub price: f64,
    pub qty: f64,
}

#[derive(Clone, Debug)]
pub struct TapeTrade {
    pub price: f64,
    pub qty: f64,
    pub buyer_is_maker: bool, // true -> market sell aggressor; false -> market buy aggressor
    pub ts_ms: i64,
}

#[derive(Clone, Debug, Default)]
pub struct DepthState {
    pub symbol: String,
    pub bids: Vec<BookLevel>,
    pub asks: Vec<BookLevel>,
    pub tape: Vec<TapeTrade>,
    pub ofi: f64, // [-1.0, 1.0] top-5 bid/ask imbalance
    pub connected: bool,
    pub error: Option<String>,
}

impl DepthState {
    pub fn best_bid(&self) -> f64 {
        self.bids.first().map_or(0.0, |l| l.price)
    }

    pub fn best_ask(&self) -> f64 {
        self.asks.first().map_or(0.0, |l| l.price)
    }

    pub fn spread_bps(&self) -> f64 {
        let bid = self.best_bid();
        let ask = self.best_ask();
        if bid <= 0.0 || ask <= 0.0 {
            return 0.0;
        }
        let mid = 0.5 * (bid + ask);
        (ask - bid) / mid * 10_000.0
    }

    pub fn recompute_ofi(&mut self) {
        let bid_vol: f64 = self.bids.iter().take(5).map(|l| l.qty).sum();
        let ask_vol: f64 = self.asks.iter().take(5).map(|l| l.qty).sum();
        let total = bid_vol + ask_vol;
        self.ofi = if total > 1e-12 {
            (bid_vol - ask_vol) / total
        } else {
            0.0
        };
    }
}

/// GPU & Boot Status Telemetry (`GET /api/boot/status`)
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct FeedBoot {
    pub crypto_loaded: u32,
    pub crypto_total: u32,
    pub stocks_loaded: u32,
    pub stocks_total: u32,
    pub ready: bool,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct GpuBoot {
    pub stage: String,
    pub progress: u32,
    pub message: String,
    pub chronos3_loaded: bool,
    pub chronos3_id: String,
    pub timesfm3_loaded: bool,
    pub timesfm3_id: String,
    pub vram_allocated_mb: f64,
    pub vram_total_mb: f64,
    pub error: String,
    pub ready: bool,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct HardwareInfo {
    pub device: String,
    pub gpu_name: String,
    pub vram_gb: f64,
    pub low_vram_mode: bool,
    pub torch_installed: bool,
    pub chronos_installed: bool,
    pub timesfm_installed: bool,
    pub recommended_chronos_size: String,
    pub recommended_timesfm_version: String,
    pub recommended_max_context: u32,
}

#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct BootStatus {
    pub ready: bool,
    pub overall_progress: u32,
    pub feeds: FeedBoot,
    pub gpu: GpuBoot,
    pub hardware: HardwareInfo,
}

/// User-configured Price / RSI Alerts
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum AlertMetric {
    Price,
    Rsi,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum AlertOp {
    Above,
    Below,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct AlertRule {
    pub symbol: String,
    pub metric: AlertMetric,
    pub op: AlertOp,
    pub threshold: f64,
    pub triggered: bool,
}

impl AlertRule {
    pub fn label(&self) -> String {
        let m = match self.metric {
            AlertMetric::Price => "PX",
            AlertMetric::Rsi => "RSI",
        };
        let o = match self.op {
            AlertOp::Above => ">",
            AlertOp::Below => "<",
        };
        format!("{} {} {} {:.2}", self.symbol, m, o, self.threshold)
    }

    pub fn evaluate(&self, price: f64, rsi: f64) -> bool {
        let val = match self.metric {
            AlertMetric::Price => price,
            AlertMetric::Rsi => rsi,
        };
        if val <= 0.0 {
            return false;
        }
        match self.op {
            AlertOp::Above => val >= self.threshold,
            AlertOp::Below => val <= self.threshold,
        }
    }
}

/// Pending Trade / Risk Action requiring 2-step confirmation (opt-in `--trade` mode only)
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum TradeAction {
    Automation {
        market: Market,
        change: PaperChange,
    },
    Open {
        market: Market,
        symbol: String,
        side: &'static str,
        /// Dollar size on the Alpaca paper account. None trades the local
        /// simulator, which sizes by risk.
        alpaca_usd: Option<u32>,
    },
    Close {
        market: Market,
        symbol: String,
        alpaca_paper: bool,
    },
    KillSwitch {
        market: Market,
        trigger: bool,
    },
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum PaperChange {
    Entries(bool),
    Filter(String),
    Interval(String),
    RiskBps(u16),
}

impl std::fmt::Display for PaperChange {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Entries(true) => write!(f, "Enable automatic entries"),
            Self::Entries(false) => write!(f, "Pause automatic entries"),
            Self::Filter(mode) => write!(f, "Set strategy filter to {mode}"),
            Self::Interval(tf) => write!(f, "Set signal timeframe to {tf}"),
            Self::RiskBps(bps) => write!(f, "Set risk per trade to {:.2}%", f64::from(*bps) / 100.),
        }
    }
}

/// Persisted lightweight user preferences (stored as JSON, zero extra dependencies)
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct UserConfig {
    pub theme: ThemeKind,
    pub candles: bool,
    pub ema: bool,
    pub fib: bool,
    pub vwap: bool,
    pub bb: bool,
    pub vp: bool,
    pub alerts: Vec<AlertRule>,
}
