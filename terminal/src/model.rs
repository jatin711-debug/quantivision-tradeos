//! The subset of the dashboard wire format used by the terminal.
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
}

#[derive(Debug, Deserialize)]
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
    pub trades: Vec<Trade>,
}

impl Snapshot {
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
}

impl Strategy {
    pub fn name(self) -> &'static str {
        match self {
            Self::Adaptive => "adaptive",
            Self::Carry => "carry_trend",
            Self::WalkForward => "ml_walkforward",
        }
    }

    pub fn next(self, market: Market) -> Self {
        match self {
            Self::Adaptive if market == Market::Crypto => Self::Carry,
            Self::Adaptive | Self::Carry => Self::WalkForward,
            Self::WalkForward => Self::Adaptive,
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
pub struct Report {
    pub symbol: String,
    pub timeframe: String,
    #[serde(alias = "oos_total_return_pct")]
    pub total_return_pct: f64,
    #[serde(alias = "oos_avg_sharpe")]
    pub sharpe_ratio: f64,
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
    #[serde(default)]
    pub equity_curve: Vec<Equity>,
    #[serde(default)]
    pub folds: Vec<Fold>,
}

#[derive(Debug, Deserialize)]
pub struct Equity {
    pub equity: f64,
}

#[derive(Debug, Deserialize)]
pub struct Fold {
    pub oos_return_pct: f64,
    pub oos_sharpe: f64,
    pub oos_trades: u64,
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
