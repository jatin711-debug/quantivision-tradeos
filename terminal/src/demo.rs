//! Fixed, offline examples for trying the client without a database or broker.
use crate::{
    api::{Request, Update},
    model::*,
};

const AS_OF: i64 = 1_780_329_600;
type Sample = (&'static str, f64, f64);
const CRYPTO: &[Sample] = &[
    ("BTCUSDT", 50221.57, -1.32),
    ("ETHUSDT", 1623.42, 0.84),
    ("SOLUSDT", 60.21, -0.72),
];
const STOCKS: &[Sample] = &[
    ("AAPL", 205.84, 1.41),
    ("MSFT", 484.72, -0.67),
    ("NVDA", 141.92, 2.34),
    ("SPY", 599.50, 0.40),
    ("TSLA", 303.12, -1.33),
];

fn samples(market: Market) -> &'static [Sample] {
    if market == Market::Crypto {
        CRYPTO
    } else {
        STOCKS
    }
}

fn price(key: &ChartKey) -> anyhow::Result<f64> {
    samples(key.market)
        .iter()
        .find(|s| s.0 == key.symbol)
        .map(|s| s.1)
        .ok_or_else(|| anyhow::anyhow!("Choose a ticker from the demo watchlist"))
}

fn history(key: &ChartKey) -> anyhow::Result<History> {
    let px = price(key)?;
    let end = AS_OF / key.interval.secs * key.interval.secs;
    let n = (i64::from(key.days) * 86400 / key.interval.secs).min(1500);
    let phase = px.fract() * 13.0 + (key.interval.secs as f64).ln();
    let wave = |i: f64| {
        let t = i + phase;
        (t * 0.13).sin()
            + 0.53 * (t * 0.28).cos()
            + 0.21 * (t * 0.83).sin()
            + 0.086 * (t * 9.43).sin()
            + 0.72 * (t * 0.045).cos()
    };
    let value = |i: f64| px * (1.0 + 0.006 * (wave(i) - wave(0.0)));
    let candles = (0..n)
        .rev()
        .map(|age| {
            let t = age as f64;
            let open = value(t + 1.0);
            let close = value(t);
            Candle {
                timestamp: end - age * key.interval.secs,
                open,
                close,
                high: open.max(close) + px * (0.0006 + 0.0004 * t.sin()),
                low: open.min(close) - px * (0.0006 + 0.0004 * t.cos()),
                volume: 40.0 + 150.0 * (t * 0.17).sin().powi(8) + 45.0 * (t * 5.1).cos().abs(),
            }
        })
        .collect();
    let rising = value(0.0) > value(14.0);
    Ok(History {
        symbol: key.symbol.clone(),
        timeframe: key.interval.to_string(),
        candles,
        latest_indicators: Indicators {
            initialized: true,
            regime: if rising {
                "TRENDING_UP"
            } else {
                "TRENDING_DOWN"
            }
            .into(),
            rsi_14: 50.0 + phase.sin() * 17.0,
            atr_14: px * 0.00144,
            squeeze_on: phase.sin() > 0.7,
            squeeze_momentum: phase.cos() * 1.7,
            smc_trend: if rising { 1 } else { -1 },
            vp_poc: px * 0.9992,
            vp_vah: px * 1.0034,
            vp_val: px * 0.995,
        },
    })
}

fn snapshot(market: Market) -> Snapshot {
    let mut data = Snapshot {
        market_type: market,
        capital: if market == Market::Crypto {
            10000.35
        } else {
            25000.35
        },
        total_pnl: 0.35,
        drawdown_pct: 2.1,
        max_drawdown_limit_pct: 10.0,
        daily_pnl_pct: 0.0,
        max_daily_loss_limit_pct: 3.0,
        trades: vec![Trade {
            symbol: market.default_symbol().into(),
            side: "SHORT".into(),
            time: "2026-06-01T15:34:00+00:00".into(),
            pnl: 0.35,
            size: 1.0,
            entry_price: if market == Market::Crypto {
                50100.50
            } else {
                204.50
            },
            exit_price: if market == Market::Crypto {
                50100.0
            } else {
                204.0
            },
            fees: 0.15,
            reason: "TAKE_PROFIT".into(),
        }],
        ..Snapshot::default()
    };
    for &(symbol, price, change_pct) in samples(market) {
        let history = history(&ChartKey {
            market,
            symbol: symbol.into(),
            interval: market.native_interval(),
            days: 1,
        })
        .expect("known demo ticker");
        data.coins.insert(
            symbol.into(),
            Quote {
                price,
                change_pct,
                candles: history.candles,
                indicators: history.latest_indicators,
                signal_direction: "HOLD".into(),
                ..Quote::default()
            },
        );
    }
    if let Some(q) = data.coins.get_mut("AAPL") {
        let pnl = (q.price - 204.) * 5.;
        data.gross_exposure = q.price * 5.;
        data.capital += pnl;
        data.total_pnl += pnl;
        q.positions.push(Position {
            side: "LONG".into(),
            size: 5.,
            entry_price: 204.,
            unrealized_pnl: pnl,
            stop_loss: 201.60,
            take_profit: 208.80,
        });
    }
    data
}

fn forecast(key: &ChartKey, note: &str) -> anyhow::Result<Forecast> {
    let px = price(key)?;
    let end = AS_OF / key.interval.secs * key.interval.secs;
    let band = |sign: f64| {
        (1..=24)
            .map(|i| {
                let t = f64::from(i) / 24.0;
                let width = if note.is_empty() { 0.009 } else { 0.014 };
                px * (1.0 + 0.0016 * (t * 4.0).sin() + sign * t.sqrt() * width)
            })
            .collect()
    };
    Ok(Forecast {
        symbol: key.symbol.clone(),
        timeframe: key.interval.to_string(),
        model_used: "DEMO".into(),
        is_fallback: false,
        fallback_reason: String::new(),
        timestamps: (1..=24).map(|i| end + i * key.interval.secs).collect(),
        q10: band(-1.0),
        q50: band(0.0),
        q90: band(1.0),
        text_steering_applied: !note.is_empty(),
    })
}

fn report(spec: Backtest) -> Report {
    let mut sample = Report {
        symbol: spec.chart.symbol,
        timeframe: spec.chart.interval.to_string(),
        total_return_pct: 2.40,
        sharpe_ratio: 1.12,
        max_drawdown_pct: 3.24,
        total_trades: 12,
        win_rate_pct: 58.33,
        ..Report::default()
    };
    if spec.strategy == Strategy::WalkForward {
        sample.oos_avg_auc = Some(0.53);
        sample.folds = [0.9, -0.6, 2.1]
            .map(|ret| Fold {
                oos_return_pct: ret,
                oos_sharpe: ret * 1.4,
                oos_trades: 4,
            })
            .into();
    } else {
        sample.final_equity = Some(102400.0);
        sample.total_commissions = Some(18.36);
        sample.equity_curve = (0..=100)
            .map(|i| {
                let t = f64::from(i);
                Equity {
                    equity: 100000.0 + 24.0 * t + 840.0 * (t * std::f64::consts::PI / 10.0).sin(),
                }
            })
            .collect();
    }
    sample
}

pub fn answer(request: Request) -> Update {
    match request {
        Request::Feed(market) => Update::Feed(snapshot(market)),
        Request::History(key, _) => Update::History(history(&key)),
        Request::Forecast(key, _, note) => Update::Forecast(forecast(&key, &note)),
        Request::Backtest(spec) => Update::Backtest(Ok(report(spec))),
        Request::Alpaca => Update::Alpaca(Ok(Broker {
            reason: "Offline demo. Start without --demo to inspect the configured account.".into(),
            ..Broker::default()
        })),
    }
}
