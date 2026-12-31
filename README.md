# QuantiVision Terminal — Hybrid Quantitative Platform

> Powered by **[QuantiVision](https://www.quantivision.ca/)** — Quantitative Research & Execution Systems.

An institutional-grade hybrid trading and research platform combining **[NautilusTrader](https://nautilustrader.io/)** (Rust-native event-driven core), a **leak-free Python ML alpha pipeline**, **50 free unlimited compiled $O(1)$ & causal price-action indicators**, **optional 4 GB VRAM GPU Time-Series Foundation Models** (Amazon Chronos-3 & Google TimesFM 2.5), **Maker-First execution**, and a **unified real-time React + TradingView Lightweight Charts terminal** across **Crypto** and **US Equities**.

---

## Table of Contents

- [Key Features](#key-features)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Configuration (`.env`)](#configuration-env)
- [GPU Time-Series Foundation Models (4 GB VRAM Safe)](#gpu-time-series-foundation-models-4-gb-vram-safe)
- [Strategies & Quant Discipline](#strategies--quant-discipline)
- [Indicators & Causal Price Action](#indicators--causal-price-action)
- [CLI Reference](#cli-reference)
- [Web Terminal & Dashboard API](#web-terminal--dashboard-api)
- [Repository Structure](#repository-structure)
- [Testing & Verification](#testing--verification)
- [License & Risk Notice](#license--risk-notice)

---

## Key Features

- **Zero Training-Serving Skew**: Offline ML training, deterministic NautilusTrader backtests, and live dashboard feeds all process bars sequentially through the exact same compiled [`StreamingFeatureEngine`](nautilus_engine/features/streaming.py).
- **Multi-Asset Execution (Crypto + US Equities)**:
  - **Crypto**: Free Binance Vision public klines & combined WebSocket streams (zero keys required), Hyperliquid → OKX → Gate.io perpetual funding/basis fetcher, plus signed Binance Testnet/Live Post-Only maker (`GTX` / `LIMIT_MAKER`) portfolio execution.
  - **US Equities & 24/7 Crypto (Alpaca)**: Alpaca Paper/Live REST adapter with live IEX quotes, a 50 bps pre-market spread collar, fractional order support, single-position liquidation, and broker-level Emergency Flatten.
- **Strictly Causal Institutional Price Action**: Zero-repainting Smart Money Concepts (`BOS`/`CHoCH` & Liquidity Sweeps), Unmitigated Fair Value Gaps (`FVG`), Volatility Squeeze Momentum (`BB` inside `KC`), and Rolling 60-bar Volume Profile (`POC` / `VAH` / `VAL`).
- **Leak-Free Machine Learning**:
  - Single-asset triple-barrier `PurgedAlphaEnsemble` (LightGBM + XGBoost) with purged/embargoed chronological splits.
  - Multi-asset `PurgedCrossSectionalRanker` predicting cross-sectionally z-scored excess returns, evaluated on Spearman Rank IC, ICIR, and top-minus-bottom spreads.
- **4 GB VRAM-Safe AI Probabilistic Forecasting**: Auto-detects CUDA/MPS/CPU & VRAM to project non-crossing `q10 / q25 / q50 / q75 / q90` cones, inverse-uncertainty position scaling, and probabilistic `SL` / `TP` bounds using **Amazon Chronos-3** (with natural-language event steering) and **Google TimesFM 2.5**.
- **Hard Institutional Risk Guardrails**: Volatility-targeted sizing, graduated drawdown de-risking, daily-loss circuit breakers, single-position notional caps, and one-click local + broker Emergency Kill Switches.
- **Persistent Unified Terminal**: FastAPI + WebSocket backend with SQLite trade/position persistence across restarts and a multi-view React + TradingView Lightweight Charts UI (`1m / 5m / 15m / 1h / 4h / 1d` × configurable `1–365` days history).

---

## Architecture

```mermaid
flowchart LR
    subgraph Data["Market & Alt Data"]
        BV["Binance Vision WS/REST\n(Free Crypto)"]
        HD["Hyperliquid / OKX / Gate\n(Funding & Basis)"]
        AL["Alpaca IEX / Yahoo\n(US Equities + 24/7 Crypto)"]
        PQ[("Parquet Data Catalog\ndata_catalog/")]
    end

    subgraph Core["NautilusTrader Hybrid Core"]
        FE["StreamingFeatureEngine\nO(1) Indicators + Causal SMC/FVG/VP"]
        OFI["OrderFlowImbalance\n& Microprice Tracker"]
        ML["Purged ML Models\n(LGBM + XGBoost)"]
        FM["Foundation Models\nChronos-3 & TimesFM 2.5"]
        ST["Strategies\nAdaptive | Carry+Trend | CS Portfolio"]
    end

    subgraph Exec["Execution & Persistence"]
        BT["Nautilus Backtest &\nPortfolio Runners"]
        PL["PaperExecutionLedger\n+ SQLite DB"]
        LA["AlpacaBrokerClient\n(Paper / Live)"]
        LB["BinanceLiveExecutor\n(Post-Only Maker)"]
    end

    subgraph UI["Unified Terminal"]
        API["FastAPI + WebSocket\ndashboard/nautilus_server.py"]
        WEB["React + Lightweight Charts\ndashboard/frontend/"]
    end

    BV --> PQ
    HD --> PQ
    AL --> PQ
    PQ --> FE
    FE --> ML
    FE --> ST
    OFI --> ST
    PQ --> FM
    FM --> ST
    ML --> ST
    ST --> BT
    ST --> PL
    ST --> LA
    ST --> LB
    PL --> API
    LA --> API
    FM --> API
    BT --> API
    API <--> WEB
```

---

## Quick Start

### 1. Core Installation

Requires **Python 3.10+** (tested on 3.12) and **Node.js 18+** (for the frontend).

```bash
git clone https://github.com/jatin711-debug/Python-HFT-Engine.git
cd Python-HFT-Engine

python3 -m pip install -r requirements.txt
cp .env.example .env
```

> Public Binance crypto market data, local Parquet caching, backtesting, and simulated paper trading work out of the box with **zero API keys**.

### 2. Optional Local GPU Setup (Chronos-3 + TimesFM 2.5)

Skip this if you only need CPU backtesting & live trading (the forecast endpoint provides a transparent causal EWMA quantile fallback when GPU packages are absent).

```bash
# Install PyTorch CUDA first (adjust cu124 if needed for your CUDA driver)
pip install torch>=2.2.0 --index-url https://download.pytorch.org/whl/cu124

# Install Apache-2.0 Time-Series Foundation Models
pip install -r requirements-gpu.txt
```

### 3. Launch the Unified Terminal

Start the backend server (port `8000`):

```bash
python3 dashboard/nautilus_server.py
```

In a second terminal, start the React frontend (Vite dev server on port `5173`):

```bash
cd dashboard/frontend
npm install
npm run dev
```

*(A pre-built production bundle is also maintained under `dashboard/frontend/dist/` via `npm run build`.)*

### 4. Run Your First Backtest or Dry-Run Rebalance

```bash
# Multi-asset US Equities Purged ML Walk-Forward Portfolio (11 tickers, monthly rebalance)
python3 nautilus_cli.py portfolio --asset equities \
  --symbols AAPL MSFT NVDA AMZN GOOGL META AMD JPM V SPY QQQ \
  --timeframe 1d --long-only --rebalance-bars 21 --use-ml

# Multi-asset Crypto Maker-First Portfolio (8 pairs, weekly rebalance, Post-Only limits)
python3 nautilus_cli.py portfolio --asset crypto \
  --symbols BTCUSDT ETHUSDT SOLUSDT BNBUSDT XRPUSDT AVAXUSDT LINKUSDT ADAUSDT \
  --timeframe 1d --rebalance-bars 7 --maker --use-ml

# Preview Alpaca Paper rebalance orders (dry-run by default; pass --execute to submit)
python3 nautilus_cli.py live-alpaca --symbols AAPL MSFT NVDA AMZN GOOGL META AMD JPM V SPY QQQ
```

---

## Configuration (`.env`)

Copy [`.env.example`](.env.example) to `.env`. Never commit `.env` or API secrets.

| Variable | Default | Purpose |
|---|---|---|
| `TRADING_MODE` | `paper` | `paper` \| `testnet` \| `live` |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | *(empty)* | Required only for authenticated Binance Testnet/Live execution |
| `BINANCE_TESTNET` | `true` | Target Binance Testnet when `true` |
| `ALPACA_API_KEY` / `ALPACA_API_SECRET` | *(empty)* | Alpaca Paper/Live API credentials (`ALPACA_RAW_KEY`/`ALPACA_RAW_SECRET` and `ALPACA_PAPER_KEY_ID`/`ALPACA_PAPER_SECRET_KEY` are also checked first for custom-header setups) |
| `ALPACA_PAPER` | `true` | Route to `paper-api.alpaca.markets` when `true` |
| `ALPACA_DATA_FEED` | `iex` | Alpaca market data feed (`iex` free tier or `sip`) |
| `FINNHUB_API_KEY` | *(empty)* | Optional free Finnhub key for extra US market data |
| `DATA_CATALOG_PATH` | `./data_catalog` | Local Parquet OHLCV & catalog cache directory |
| `MODEL_STORE_PATH` | `./models/saved` | Directory for persisted ML model artifacts |
| `DATABASE_PATH` | `./nautilus_trading.db` | SQLite database path for trades, positions & daily P&L |
| `MAX_DAILY_LOSS_PCT` | `0.03` | Daily loss circuit breaker (3%) |
| `MAX_DRAWDOWN_PCT` | `0.10` | Hard portfolio drawdown kill switch (10%) |
| `MAX_POSITION_NOTIONAL_PCT` | `0.20` | Maximum single-position allocation (20%) |
| `MAX_TOTAL_EXPOSURE_PCT` | `1.00` | Maximum gross portfolio exposure (100%) |
| `PORT` | `8000` | FastAPI backend port |
| `DISABLE_LIVE_FEEDS` | `false` | Set `true` in tests/CI to disable live WS/polling loops |

---

## GPU Time-Series Foundation Models (4 GB VRAM Safe)

[`nautilus_engine/ml/foundation_models.py`](nautilus_engine/ml/foundation_models.py) wraps two leading foundation-model families behind a VRAM-aware lazy manager ([`FoundationModelManager`](nautilus_engine/ml/foundation_models.py)):

| Hardware Detected | Default Chronos-3 | Default TimesFM | Max Context | Execution Mode |
|---|---|---|---|---|
| **CUDA `<= 5.5 GB` (e.g. 4 GB NVIDIA)** | `amazon/chronos-3-small` (`156M`, ~`0.55 GB` fp16) | `google/timesfm-2.5-200m-pytorch` (`200M`, ~`0.85 GB`) | `512` | Sequential unload (`empty_cache()`) |
| **CUDA `5.5–10.5 GB`** | `amazon/chronos-3-base` (`473M`, ~`1.35 GB` fp16) | `google/timesfm-2.5-200m-pytorch` | `1024` | Cached in VRAM |
| **CUDA `> 10.5 GB`** | `amazon/chronos-3-large` (`1.5B`, ~`3.5 GB` fp16) | `google/timesfm-2.5-200m-pytorch` | `2048` | Cached in VRAM |
| **Apple Silicon (MPS)** | `amazon/chronos-3-base` | `google/timesfm-2.5-200m-pytorch` | `1024` | MPS |
| **CPU / Missing Packages** | `amazon/chronos-3-mini` (or EWMA fallback) | `2.5` (or EWMA fallback) | `512` | Transparent `is_fallback=True` |

### Key Design Decisions
- **License Hygiene**: Defaults strictly to **Apache-2.0** weights (`amazon/chronos-3-*` and `google/timesfm-2.5-200m-pytorch`) suitable for personal/commercial trading. `google/timesfm-3.0-pytorch` carries a non-commercial research license and is opt-in only.
- **Role in the Stack**: Used for **probabilistic uncertainty sizing** (`suggested_position_scale`), **horizon min/max SL/TP bands**, **portfolio alpha blending** (`use_foundation_models=True` in [`compute_live_target_weights`](nautilus_engine/live/target_weights.py)), and **chart probability cones** (`AI q10 / q50 / q90`) — never on the sub-second execution hot path.
- **Chronos-3 Natural-Language Event Steering**: Optional plain-text notes (e.g., *"FOMC rate decision tomorrow; high volatility expected"*) steer forward uncertainty & directional skew right from the chart's **AI Forecast** popover.

---

## Strategies & Quant Discipline

| Strategy | Module | Execution & Alpha Logic |
|---|---|---|
| **`AdaptiveRegimeStrategy`** | [`adaptive_regime_strategy.py`](nautilus_engine/strategies/adaptive_regime_strategy.py) | EMA-200 macro filter + causal regime-conditioned trend vs. mean-reversion vs. high-volatility logic with ATR trailing/breakeven stops |
| **`CryptoCarryTrendStrategy`** | [`crypto_alpha_strategy.py`](nautilus_engine/strategies/crypto_alpha_strategy.py) | Maker-First Post-Only limit entries + Hyperliquid/OKX/Gate perpetual funding crowding filter + OFI toxic-flow guard |
| **`MLAlphaStrategy`** | [`ml_alpha_strategy.py`](nautilus_engine/strategies/ml_alpha_strategy.py) | Real-time inference on triple-barrier `PurgedAlphaEnsemble` (LightGBM + XGBoost) evaluated strictly out-of-sample |
| **`CrossSectionalAlphaStrategy`** | [`cross_sectional_portfolio.py`](nautilus_engine/strategies/cross_sectional_portfolio.py) | Multi-asset basket in ONE Nautilus `BacktestEngine`: Jegadeesh–Titman skip-window momentum, optional `PurgedCrossSectionalRanker` blend, volatility targeting, inverse-vol risk parity, breadth-adaptive L/S, and graduated DD de-risking |

---

## Indicators & Causal Price Action

All indicators run incrementally in $O(1)$ per bar (zero DataFrame reallocation on the live path):

- **32 Compiled NautilusTrader & Microstructure Indicators** ([`streaming.py`](nautilus_engine/features/streaming.py), [`ofi.py`](nautilus_engine/features/ofi.py)):
  - Trend: `EMA 9/21/50/200`, `HMA 20`, `VWAP`, `LinearRegression` (slope & $R^2$), `DirectionalMovement`
  - Momentum: `RSI 14`, `MACD (12,26,9)`, `Stochastics (14,3)`, `CCI 20`, `ROC 10`
  - Volatility & Channels: `ATR 14`, `BollingerBands (20,2)`, `KeltnerChannel (20,1.5)`, `DonchianChannel (20)`, `VolatilityRatio`, `EfficiencyRatio`
  - Volume & Microstructure: `OBV`, rolling return/volume z-scores, bar imbalance, wick ratios, Cont–Kukanov–Stoikov `OFI` & Stoikov microprice
- **18 Strictly Causal Price-Action Indicators** ([`price_action.py`](nautilus_engine/features/price_action.py)):
  - **Smart Money Concepts (`SMC`)**: confirmed swing highs/lows (strictly lagged by `right_bars`, zero repainting), `BOS` / `CHoCH` events, premium/discount position, liquidity sweeps
  - **Fair Value Gaps (`FVG`)**: 3-bar imbalances with causal midpoint mitigation tracking
  - **Volatility Squeeze Momentum**: BB-inside-KC compression count, release trigger, and ATR-normalized momentum histogram
  - **Rolling Volume Profile (`60`-bar)**: Point of Control (`vp_poc`), 70% Value Area High (`vp_vah`), Value Area Low (`vp_val`), and ATR distance from POC

> **OOS Feature Selection Discipline**: All 18 price-action outputs are exposed to chart overlays and rule strategies, while the ML vector includes only the **4 continuous features** validated via controlled walk-forward ablation (`smc_premium_discount`, `squeeze_momentum`, `price_vs_poc_atr`, `vp_value_area_pos`), keeping total ML features lean (33 base + cross-sectional ranks).

---

## CLI Reference

All workflows are accessible through [`nautilus_cli.py`](nautilus_cli.py):

| Subcommand | Description | Key Flags |
|---|---|---|
| `backtest` | Single-asset deterministic NautilusTrader backtest | `--asset {crypto,equities}`, `--symbol`, `--timeframe`, `--strategy {adaptive,carry_trend,ml_walkforward}`, `--capital`, `--bars`, `--days`, `--folds`, `--maker`, `--spot-fees`, `--long-only`, `--refresh`, `--allow-synthetic`, `--json-out` |
| `portfolio` | Multi-asset cross-sectional portfolio backtest in one Nautilus engine | `--asset`, `--symbols ...`, `--timeframe`, `--top-k`, `--bottom-k`, `--rebalance-bars`, `--use-ml`, `--walk-forward`, `--ml-weight`, `--folds`, `--maker`, `--long-only`, `--no-funding`, `--json-out` |
| `multi` | Benchmark multiple symbols independently | `--asset`, `--symbols ...`, `--strategy {adaptive,carry_trend}`, `--timeframe`, `--maker`, `--spot-fees` |
| `live-binance` | Launch native NautilusTrader Binance `TradingNode` | `--symbols ...`, `--timeframe`, `--mainnet` (default: testnet), `--spot` (default: USDT-M futures) |
| `live-alpaca` | Reconcile US Equities portfolio on Alpaca Paper/Live (dry-run by default) | `--symbols ...`, `--timeframe`, `--top-k`, `--no-ml`, `--market-orders`, `--execute` |
| `live-binance-portfolio` | Reconcile Crypto portfolio on Binance Testnet/Live (Maker-First) | `--symbols ...`, `--timeframe`, `--top-k`, `--bottom-k`, `--long-only`, `--no-ml`, `--market-orders`, `--mainnet`, `--spot`, `--execute` |

---

## Web Terminal & Dashboard API

### Dashboard Views (`dashboard/frontend/`)
- **Terminal (`dashboard`)**: Live ticker strip, TradingView Lightweight Charts canvas with `1D/3D/7D/30D/90D/1Y` + custom `X`-day lookback, multi-select Nautilus/SMC/FVG/VP overlays, `RSI`/`MACD`/`Squeeze` oscillator panes, **AI Forecast** cone popover, collapsible Positions/Executions/Indicators blotter, Risk Kill Switch widget, and **Dual Order Ticket** (`Local Sim` persisted in SQLite vs. `Alpaca Paper` live routing).
- **Backtest Lab**, **Markets**, **Positions**, **Execution Blotter**, **Analytics**, **Settings**, and **Command Palette (`Ctrl+K`)**.

### Backend REST & WebSocket Endpoints (`dashboard/nautilus_server.py`)

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/status` | Engine uptime, ledger stats, indicator count (`50`), SQLite DB path |
| `GET` | `/api/indicators` | Full list of free $O(1)$ overlay & oscillator indicators |
| `GET` | `/api/candles/{market}/{symbol}` | Configurable multi-timeframe history (`timeframe`, `days=1..365`, `max_bars`, `refresh`, `allow_synthetic`) + all 50 indicators |
| `GET` | `/api/forecast/status` | Local GPU/VRAM hardware profile & Chronos-3 / TimesFM installation status |
| `POST` | `/api/forecast` | Run Chronos-3 / TimesFM 2.5 / Ensemble quantile forecast + event steering |
| `GET` | `/api/live/brokers` | Alpaca & Binance account connection status |
| `GET` | `/api/live/alpaca/state` | Live Alpaca Paper/Live account equity, open positions, and pending orders |
| `POST` | `/api/live/rebalance` | Run Alpaca or Binance portfolio rebalance (dry-run by default) |
| `POST` | `/api/live/emergency-flatten` | Broker-level cancel-all & liquidate-all across Alpaca & Binance |
| `POST` | `/api/trade/manual` | Place manual order (`execution_mode`: `local` or `alpaca_paper`, optional `notional_usd`) |
| `POST` | `/api/positions/{market}/{symbol}/close` | Close a position (`execution_mode`: `local` or `alpaca_paper`) |
| `POST` | `/api/kill-switch` | Trigger or reset local ledger Emergency Kill Switch (`crypto`, `stocks`, `all`) |
| `POST` | `/api/backtest` | Run single-asset NautilusTrader backtest / walk-forward ML |
| `POST` | `/api/backtest/portfolio` | Run multi-asset cross-sectional portfolio / ML walk-forward backtest |
| `WS` | `/ws/crypto`, `/ws/stocks`, `/ws` | Real-time state stream + actions (`switch_symbol`, `add_symbol`, `remove_symbol`, `toggle_auto_trade`, `kill_switch`, `reset_kill_switch`, `close_position`) |

---

## Repository Structure

```text
Python-HFT-Engine/
├── nautilus_cli.py                      # Unified CLI entrypoint
├── requirements.txt                     # Core Python & NautilusTrader dependencies
├── requirements-gpu.txt                 # Optional 4 GB+ GPU deps (Chronos-3 & TimesFM 2.5)
├── .env.example                         # Environment & risk-limit template
├── README.md
├── nautilus_engine/
│   ├── config.py                        # Cost profiles, risk guardrails, credentials
│   ├── instruments.py                   # Canonical CurrencyPair & Equity builders
│   ├── data/
│   │   ├── catalog.py                   # Parquet catalog + Binance/Alpaca/Yahoo fetchers
│   │   └── crypto_derivatives.py        # Free global funding/basis fetcher
│   ├── features/
│   │   ├── streaming.py                 # O(1) compiled Nautilus indicators
│   │   ├── price_action.py              # Strictly causal SMC, FVG, Squeeze, Volume Profile
│   │   └── ofi.py                       # Order Flow Imbalance & microprice tracker
│   ├── ml/
│   │   ├── alpha_model.py               # Triple-barrier PurgedAlphaEnsemble
│   │   ├── cross_sectional_ranker.py    # PurgedCrossSectionalRanker (Rank IC / ICIR)
│   │   └── foundation_models.py         # 4 GB VRAM-safe Chronos-3 & TimesFM 2.5 engine
│   ├── strategies/
│   │   ├── base.py                      # Maker-First execution, ATR stops & kill switch
│   │   ├── adaptive_regime_strategy.py
│   │   ├── crypto_alpha_strategy.py
│   │   ├── ml_alpha_strategy.py
│   │   └── cross_sectional_portfolio.py
│   ├── backtest/
│   │   ├── runner.py                    # Single-asset & walk-forward backtest runner
│   │   └── portfolio_runner.py          # Multi-asset portfolio & walk-forward runner
│   └── live/
│       ├── node.py                      # Binance TradingNode + PaperExecutionLedger
│       ├── target_weights.py            # Backtest-to-live parity weights + FM risk sizing
│       ├── alpaca_executor.py           # Alpaca equities & 24/7 crypto REST adapter
│       └── binance_executor.py          # Binance Post-Only maker REST adapter
├── dashboard/
│   ├── nautilus_server.py               # FastAPI + WebSocket backend (SQLite persisted)
│   ├── database.py                      # SQLite persistence layer
│   └── frontend/                        # React + Vite + Redux + Lightweight Charts UI
└── tests/
    └── test_nautilus_engine.py          # 17 deterministic unit & integration tests
```

---

## Testing & Verification

Run the full test suite (always use `python3 -m pytest` to ensure the project interpreter is used):

```bash
python3 -m pytest -v
```

Latest verification covers **17/17 passing tests**, including:
- Zero training-serving skew between streaming and batch feature paths
- Strictly zero repainting / zero look-ahead on causal SMC, FVG, Squeeze, and Volume Profile
- Triple-barrier labeling, purged walk-forward ML, and cross-sectional Rank IC validation
- Deterministic NautilusTrader backtests, Maker-First execution, OFI tracking, and kill switches
- SQLite trade/position persistence across simulated server restarts
- `/api/candles/{market}/{symbol}`, `/api/live/alpaca/state`, Alpaca crypto short guardrails, and `/api/forecast` non-crossing quantiles + text steering

---

## Credits

Built and branded for **[QuantiVision](https://www.quantivision.ca/)** (`https://www.quantivision.ca/`).

---

## License & Risk Notice

- This software is for **educational, research, and paper-trading purposes**. Live trading involves substantial risk of capital loss; always validate strategies out-of-sample and in paper/testnet environments before deploying real funds.
- Note on pretrained weights: **Amazon Chronos-3** and **Google TimesFM 2.5** are Apache-2.0. **Google TimesFM 3.0** (`google/timesfm-3.0-pytorch`) is governed by a non-commercial research license and is strictly opt-in.
