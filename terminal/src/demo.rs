//! Fixed, offline examples for trying the client without a database or broker.
use std::collections::BTreeMap;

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
    let native = market.native_interval();
    let mut data = Snapshot {
        market_type: market,
        server_time: AS_OF + 37,
        auto_trade_enabled: true,
        automation: Some(Automation {
            strategy: "adaptive".into(),
            timeframe: native.to_string(),
            native_timeframe: native.to_string(),
            max_holding_bars: 120,
            risk_pct: 0.5,
        }),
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
            entry_time: "2026-06-01T15:10:00+00:00".into(),
            source: "auto".into(),
            entry_reason: "Range reversal".into(),
            bars_held: if market == Market::Crypto { 24 } else { 4 },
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
        let (status, reason) = match symbol {
            "AAPL" => ("long", "Trend continuation · managing position"),
            "ETHUSDT" | "MSFT" => ("blocked", "Target below the fee and spread threshold"),
            "SOLUSDT" | "NVDA" => ("cooldown", "Post-loss cooldown · 2 native bars left"),
            _ => ("waiting", "Waiting for RSI 45–70 and volume"),
        };
        let checks = if status == "cooldown" {
            BTreeMap::new()
        } else {
            BTreeMap::from([
                ("EMA 9/21/50 aligned".into(), true),
                ("Above EMA 200".into(), true),
                ("MACD momentum".into(), true),
                ("Directional spread".into(), true),
                ("RSI 45–70".into(), status != "waiting"),
                ("Volume z > -0.3".into(), status != "waiting"),
                ("Candle imbalance".into(), true),
                ("Inside band limit".into(), true),
            ])
        };
        data.decisions.push(DecisionEvent {
            symbol: symbol.into(),
            at: AS_OF,
            status: status.into(),
            reason: reason.into(),
        });
        data.coins.insert(
            symbol.into(),
            Quote {
                price,
                change_pct,
                candles: history.candles,
                indicators: history.latest_indicators,
                signal_direction: "HOLD".into(),
                automation: Some(DecisionState {
                    status: status.into(),
                    reason: reason.into(),
                    last_evaluation: Some(AS_OF),
                    next_evaluation: matches!(status, "waiting" | "blocked")
                        .then_some(AS_OF + native.secs),
                    regime: "trending_up".into(),
                    bars: 180,
                    warmup: 55,
                    cooldown: if status == "cooldown" { 2 } else { 0 },
                    checks,
                    stale: false,
                }),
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
            source: "auto".into(),
            bars_held: 6,
            entry_time: "2026-06-01T15:30:00+00:00".into(),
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
    let q10: Vec<f64> = band(-1.0);
    let q50: Vec<f64> = band(0.0);
    let q90: Vec<f64> = band(1.0);
    let sl = q10.iter().copied().fold(f64::INFINITY, f64::min);
    let tp = q90.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    let exp_ret = (q50.last().copied().unwrap_or(px) - px) / px * 100.0;
    Ok(Forecast {
        symbol: key.symbol.clone(),
        timeframe: key.interval.to_string(),
        model_used: "DEMO".into(),
        is_fallback: false,
        fallback_reason: String::new(),
        timestamps: (1..=24).map(|i| end + i * key.interval.secs).collect(),
        q10,
        q50,
        q90,
        text_steering_applied: !note.is_empty(),
        latency_ms: 42.0,
        expected_return_pct: exp_ret,
        suggested_sl: sl,
        suggested_tp: tp,
    })
}

fn report(spec: Backtest) -> Report {
    let mut sample = Report {
        symbol: if spec.strategy.is_portfolio() {
            format!("{} SYMS", spec.chart.market.default_portfolio().len())
        } else {
            spec.chart.symbol
        },
        timeframe: spec.chart.interval.to_string(),
        total_return_pct: if spec.strategy.is_portfolio() {
            14.82
        } else {
            2.40
        },
        sharpe_ratio: if spec.strategy.is_portfolio() {
            1.64
        } else {
            1.12
        },
        sharpe_confidence_pct: Some(if spec.strategy.is_portfolio() {
            93.0
        } else {
            71.0
        }),
        max_drawdown_pct: if spec.strategy.is_portfolio() {
            4.85
        } else {
            3.24
        },
        total_trades: if spec.strategy.is_portfolio() { 48 } else { 12 },
        win_rate_pct: if spec.strategy.is_portfolio() {
            60.42
        } else {
            58.33
        },
        maker_fills: Some(36),
        taker_fills: Some(12),
        ..Report::default()
    };
    if spec.strategy == Strategy::WalkForward || spec.strategy == Strategy::PortfolioMl {
        sample.oos_avg_auc = (spec.strategy == Strategy::WalkForward).then_some(0.53);
        sample.oos_avg_rank_ic = (spec.strategy == Strategy::PortfolioMl).then_some(0.084);
        sample.folds = [0.9, -0.6, 2.1]
            .map(|ret| Fold {
                oos_return_pct: ret,
                oos_sharpe: ret * 1.4,
                oos_trades: 4,
                oos_rank_ic: Some(0.08 + ret * 0.01),
            })
            .into();
    } else {
        sample.final_equity = Some(100_000.0 * (1.0 + sample.total_return_pct / 100.0));
        sample.total_commissions = Some(18.36);
        sample.equity_curve = (0..=100)
            .map(|i| {
                let t = f64::from(i);
                Equity {
                    equity: 100_000.0 + 24.0 * t + 840.0 * (t * std::f64::consts::PI / 10.0).sin(),
                }
            })
            .collect();
    }
    if spec.strategy.is_portfolio() {
        sample.symbols = spec.chart.market.default_portfolio();
        let mut attr = BTreeMap::new();
        for (i, sym) in sample.symbols.iter().take(6).enumerate() {
            let v = match i {
                0 => 4820.0,
                1 => 3610.0,
                2 => 2940.0,
                3 => 1450.0,
                4 => -620.0,
                _ => 1120.0,
            };
            attr.insert(sym.clone(), v);
        }
        sample.pnl_by_symbol = attr;
    }
    sample
}

fn demo_depth(symbol: String) -> DepthState {
    let base = CRYPTO
        .iter()
        .chain(STOCKS.iter())
        .find(|s| s.0 == symbol)
        .map_or(50221.57, |s| s.1);
    let step = (base * 0.00012).max(0.01);
    let bids: Vec<BookLevel> = (1..=15)
        .map(|i| BookLevel {
            price: base - step * i as f64,
            qty: 0.45 + ((i * 7 % 11) as f64) * 0.28,
        })
        .collect();
    let asks: Vec<BookLevel> = (1..=15)
        .map(|i| BookLevel {
            price: base + step * i as f64,
            qty: 0.40 + ((i * 5 % 11) as f64) * 0.24,
        })
        .collect();
    let tape: Vec<TapeTrade> = (0..18)
        .map(|i| TapeTrade {
            price: base + if i % 2 == 0 { step } else { -step } * 0.5,
            qty: 0.12 + ((i * 13 % 17) as f64) * 0.15,
            buyer_is_maker: i % 3 == 0,
            ts_ms: (AS_OF - i * 3) * 1000,
        })
        .collect();
    let mut state = DepthState {
        symbol,
        bids,
        asks,
        tape,
        ofi: 0.0,
        connected: true,
        error: None,
    };
    state.recompute_ofi();
    state
}

fn demo_boot() -> BootStatus {
    BootStatus {
        ready: true,
        overall_progress: 100,
        feeds: FeedBoot {
            crypto_loaded: 3,
            crypto_total: 3,
            stocks_loaded: 5,
            stocks_total: 5,
            ready: true,
        },
        gpu: GpuBoot {
            stage: "ready".into(),
            progress: 100,
            message: "DEMO GPU telemetry · Chronos-3 Base + TimesFM 3.0 resident".into(),
            chronos3_loaded: true,
            chronos3_id: "amazon/chronos-3-base".into(),
            timesfm3_loaded: true,
            timesfm3_id: "google/timesfm-3.0-pytorch".into(),
            vram_allocated_mb: 2197.4,
            vram_total_mb: 4095.5,
            error: String::new(),
            ready: true,
        },
        hardware: HardwareInfo {
            device: "cuda".into(),
            gpu_name: "NVIDIA GeForce RTX 3050 Laptop GPU".into(),
            vram_gb: 4.0,
            low_vram_mode: false,
            torch_installed: true,
            chronos_installed: true,
            timesfm_installed: true,
            recommended_chronos_size: "base".into(),
            recommended_timesfm_version: "3.0".into(),
            recommended_max_context: 512,
        },
    }
}

pub fn answer(request: Request) -> Update {
    match request {
        Request::Feed(market) => Update::Feed(snapshot(market)),
        Request::Depth(symbol) => Update::Depth(demo_depth(symbol)),
        Request::History(key, _) => Update::History(history(&key)),
        Request::Forecast(key, _, note) => Update::Forecast(forecast(&key, &note)),
        Request::Backtest(spec) => Update::Backtest(Ok(report(spec))),
        Request::Alpaca => Update::Alpaca(Ok(Broker {
            reason: "Offline demo. Start without --demo to inspect the configured account.".into(),
            ..Broker::default()
        })),
        Request::BootStatus => Update::Boot(Ok(demo_boot())),
        Request::Trade(action) => {
            Update::TradeResult(Ok(format!("DEMO simulated execution: {action:?}")))
        }
    }
}
