<div align="center">
  <a href="https://www.quantivision.ca/">
    <img src="dashboard/frontend/public/logo.png" alt="QuantiVision Logo" width="84" height="84" />
  </a>

  <h1>QuantiVision Terminal</h1>

  <p>
    <strong>Institutional Hybrid Quantitative Trading &amp; AI Forecasting Platform</strong><br />
    NautilusTrader Rust Core · Purged ML Ensembles · Local CUDA Foundation Models · Real-Time Multi-Asset Terminal
  </p>

  <p>
    <a href="https://www.quantivision.ca/"><img src="https://img.shields.io/badge/QuantiVision-quantivision.ca-0a0a0a?style=flat-square&logoColor=white" alt="QuantiVision" /></a>
    <img src="https://img.shields.io/badge/Python-3.10%2B-18181b?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
    <img src="https://img.shields.io/badge/Engine-NautilusTrader-18181b?style=flat-square" alt="NautilusTrader" />
    <img src="https://img.shields.io/badge/GPU-Chronos--3%20Base%20%2B%20TimesFM%203.0-18181b?style=flat-square&logo=nvidia&logoColor=76b900" alt="CUDA Foundation Models" />
    <img src="https://img.shields.io/badge/Frontend-React%20%2B%20Lightweight%20Charts-18181b?style=flat-square&logo=react&logoColor=61dafb" alt="React + Lightweight Charts" />
    <img src="https://img.shields.io/badge/Tests-17%2F17%20Passing-10b981?style=flat-square" alt="Tests Passing" />
  </p>

  <p>
    <a href="#quick-start">Quick Start</a> ·
    <a href="#architecture">Architecture</a> ·
    <a href="#gpu-foundation-models">GPU Models</a> ·
    <a href="#terminal--drawing-suite">Terminal &amp; Fibonacci Tools</a> ·
    <a href="#cli-reference">CLI</a> ·
    <a href="#api-reference">API</a> ·
    <a href="#credits">Credits</a>
  </p>
</div>

---

## Overview

**QuantiVision Terminal** combines **[NautilusTrader](https://nautilustrader.io/)**'s Rust-native event-driven execution core with a leak-free Python machine learning stack, **50 compiled $O(1)$ & strictly causal price-action indicators**, **local CUDA Time-Series Foundation Models** (**Amazon Chronos-3 Base** + **Google TimesFM 3.0**), and a high-density **React + TradingView Lightweight Charts** web workstation covering both **Crypto** and **US Equities**.

### Platform Highlights

| Pillar | Capabilities |
|---|---|
| **Zero Training–Serving Skew** | Offline ML training, deterministic Nautilus backtests, and live dashboard feeds all execute sequentially through the exact same compiled [`StreamingFeatureEngine`](nautilus_engine/features/streaming.py). |
| **Multi-Asset Data & Execution** | **Crypto**: Free Binance Vision public streams + Hyperliquid/OKX/Gate perpetual funding + signed Binance Post-Only Maker (`GTX`/`LIMIT_MAKER`). **US Equities & 24/7 Crypto**: Alpaca Paper/Live REST with 50 bps pre-market spread collar, fractional orders, and Emergency Flatten. |
| **50 Causal $O(1)$ Indicators** | 32 compiled technical & Order Flow Imbalance (`OFI` / Stoikov microprice) indicators + 18 zero-repainting price-action metrics (**SMC `BOS`/`CHoCH` & sweeps**, **Fair Value Gaps**, **Volatility Squeeze**, **60-bar Volume Profile `POC`/`VAH`/`VAL`**). |
| **Leak-Free ML Alpha** | Triple-barrier `PurgedAlphaEnsemble` (LightGBM + XGBoost) and multi-asset `PurgedCrossSectionalRanker` evaluated strictly out-of-sample on Spearman Rank IC, ICIR, and top-minus-bottom spreads. |
| **Local CUDA Foundation Models** | **Amazon Chronos-3 Base (`473M`)** + **Google TimesFM 3.0 (`330M`)** kept hot in VRAM together (`~2.2 GB` on 4 GB+ NVIDIA GPUs) with startup pre-warming, non-crossing `q10–q90` probability cones, natural-language event steering, and inverse-uncertainty sizing. |
| **Institutional Web Terminal** | **Black & Silver (Noir)**, **Slate Dark**, and **Light** themes; `1m–1d` × `1–365d` cached candles; full native **Fibonacci & Drawing Toolbar**; GPU pre-warm Boot Screen; SQLite-persisted trades/positions; and `Ctrl+K` command palette. |

---

## Architecture

```mermaid
flowchart LR
    subgraph Data["Market & Alt Data"]
        BV["Binance Vision WS/REST\n(Free Crypto)"]
        HD["Hyperliquid / OKX / Gate\n(Funding & Basis)"]
        AL["Alpaca IEX / Yahoo\n(US Equities + 24/7 Crypto)"]
        PQ[("Parquet Catalog\ndata_catalog/")]
    end

    subgraph Core["QuantiVision / Nautilus Core"]
        FE["StreamingFeatureEngine\n50 O(1) + Causal SMC/FVG/VP"]
        OFI["OFI & Microprice Tracker"]
        ML["Purged ML Models\n(LightGBM + XGBoost)"]
        FM["Local CUDA Foundation Models\nChronos-3 Base + TimesFM 3.0"]
        ST["Strategies\nAdaptive · Carry+Trend · CS Portfolio"]
    end

    subgraph Exec["Execution & Persistence"]
        BT["Nautilus Backtest &\nPortfolio Runners"]
        PL["PaperExecutionLedger\n+ SQLite DB"]
        LA["AlpacaBrokerClient"]
        LB["BinanceLiveExecutor"]
    end

    subgraph UI["QuantiVision Terminal"]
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

Requires **Python 3.10+** (tested on `3.12`) and **Node.js 18+**. Public Binance crypto feeds, Parquet caching, backtesting, and simulated paper trading work out of the box with **zero API keys**.

### 1. Install Core Dependencies

```bash
git clone https://github.com/jatin711-debug/Python-HFT-Engine.git
cd Python-HFT-Engine

python3 -m pip install -r requirements.txt
cp .env.example .env
```

### 2. Optional Local CUDA GPU Setup (Chronos-3 Base + TimesFM 3.0)

Skip this step for CPU-only usage (the `/api/forecast` endpoint transparently falls back to a causal EWMA quantile cone when GPU packages are absent).

```bash
# Install PyTorch with CUDA support (adjust wheel index for your driver)
pip install torch>=2.2.0 --index-url https://download.pytorch.org/whl/cu124

# Install Chronos-3 & TimesFM 3.0
pip install -r requirements-gpu.txt
```

### 3. Launch QuantiVision Terminal

Start the backend API, live feeds, and GPU pre-warmer on port `8000`:

```bash
python3 dashboard/nautilus_server.py
```

In a second terminal, start the React + Vite frontend on port `5173`:

```bash
cd dashboard/frontend
npm install
npm run dev
```

Open **http://localhost:5173** — the **QuantiVision Boot Screen** will display live feed sync, CUDA detection, and resident GPU VRAM allocation before entering the workspace.

### 4. Run Backtests or Dry-Run Rebalances via CLI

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

## GPU Foundation Models

[`nautilus_engine/ml/foundation_models.py`](nautilus_engine/ml/foundation_models.py) manages **Amazon Chronos-3** and **Google TimesFM 3.0** with automatic hardware detection, non-crossing quantile enforcement (`q10 ≤ q25 ≤ q50 ≤ q75 ≤ q90`), and startup CUDA pre-warming:

| Hardware Profile | Default Chronos-3 | Default TimesFM | Context | Residency Mode |
|---|---|---|---|---|
| **CUDA `4–10 GB` (e.g. RTX 3050 4 GB)** | `amazon/chronos-3-base` (`473M`, ~`950 MB` fp16) | `google/timesfm-3.0-pytorch` (`330M`, ~`1.27 GB`) | `512–1024` | Both resident in VRAM (`~2.2 GB` total) |
| **CUDA `> 10.5 GB`** | `amazon/chronos-3-large` (`1.5B`, ~`3.0 GB` fp16) | `google/timesfm-3.0-pytorch` | `2048` | Both resident in VRAM |
| **CUDA `< 3.5 GB`** | `amazon/chronos-3-base` | `google/timesfm-3.0-pytorch` | `512` | Sequential offload (`empty_cache()`) |
| **CPU / No GPU Packages** | `amazon/chronos-3-mini` (or EWMA fallback) | EWMA quantile fallback | `512` | Transparent `is_fallback=True` |

- **Ensemble Mode**: Averages `amazon/chronos-3-base` + `google/timesfm-3.0-pytorch` projections on CUDA (`~2.8s` warm latency on an RTX 3050 Laptop GPU) to compute expected return, uncertainty cone width, inverse-uncertainty position scaling (`suggested_position_scale`), and probabilistic `SL`/`TP` bounds.
- **Natural-Language Event Steering**: Optional plain-text macro/event notes (e.g. *"FOMC rate decision tomorrow; elevated volatility"*) adjust forward cone width and skew directly from the chart's **AI Forecast** popover.

---

## Terminal & Drawing Suite

### Workspace Views (`dashboard/frontend/`)
- **Trading Terminal**: Live ticker strip (`+ Add Pair/Ticker`), clean `O(1)` incremental candlestick/area/line chart (`1m/5m/15m/1h/4h/1d` × `1D–1Y` + custom days with 45s client LRU cache), opt-in indicator overlays (off by default), `RSI` / `MACD` / `Squeeze` oscillators, **AI Forecast** cone, collapsible bottom blotter, Risk Kill Switch, and dual **Local Sim / Alpaca Paper** Order Ticket.
- **Backtest & ML Lab**: Single-asset and cross-sectional multi-asset portfolio backtests + purged walk-forward ML with equity curves and per-symbol attribution.
- **Markets Screener**, **Positions & Risk**, **Execution Blotter** (with CSV export), **Analytics & 24-Metric Telemetry**, **Brokers & Settings** (with **Black & Silver / Slate / Light** theme picker), and global **`Ctrl+K` Command Palette**.

### Native Chart Drawing & Fibonacci Suite
Implemented via Lightweight Charts v5 `ISeriesPrimitive` Canvas2D rendering ([`drawingPrimitives.js`](dashboard/frontend/src/components/chart/drawingPrimitives.js), [`DrawingToolbar.jsx`](dashboard/frontend/src/components/chart/DrawingToolbar.jsx)) with per-symbol `localStorage` persistence:

- **Fibonacci Suite**: **Fib Retracement** (shaded `0`–`1` with highlighted `0.618–0.65` Golden Pocket), **Trend-Based Fib Extension** (`A → B → C`, `0.382–2.618`), **Fib Time Zones** (`1, 2, 3, 5, 8, 13, 21, 34, 55`), and 1-click **Auto-Fib (Live Swings)**.
- **Lines & Zones**: Trendline, Ray, Extended Line, Horizontal S/R Line, Vertical Line, Parallel Channel, and Supply/Demand Zone Box.
- **Risk/Reward & Utilities**: Draggable **Long / Short Position** boxes with live `R:R` ratio & `%` labels, **Measure Ruler** (`$Δ`, `%`, bars, duration), inline **Text Notes**, **Freehand Brush**, **Magnet OHLC Snap**, **Stay in Drawing Mode**, **Lock**, **Hide/Show**, and **`Esc` / `Del`** shortcuts.

---

## Quant Strategies & Indicators

| Strategy | Module | Core Alpha & Execution |
|---|---|---|
| **`AdaptiveRegimeStrategy`** | [`adaptive_regime_strategy.py`](nautilus_engine/strategies/adaptive_regime_strategy.py) | EMA-200 macro filter + causal regime-conditioned trend vs. mean-reversion vs. high-volatility logic with ATR trailing stops |
| **`CryptoCarryTrendStrategy`** | [`crypto_alpha_strategy.py`](nautilus_engine/strategies/crypto_alpha_strategy.py) | Maker-First Post-Only limit entries + perpetual funding crowding filter + OFI toxic-flow guard |
| **`MLAlphaStrategy`** | [`ml_alpha_strategy.py`](nautilus_engine/strategies/ml_alpha_strategy.py) | Real-time bar inference on triple-barrier `PurgedAlphaEnsemble` (LightGBM + XGBoost) |
| **`CrossSectionalAlphaStrategy`** | [`cross_sectional_portfolio.py`](nautilus_engine/strategies/cross_sectional_portfolio.py) | Multi-asset basket in one Nautilus `BacktestEngine`: skip-window momentum, optional `PurgedCrossSectionalRanker` blend, volatility targeting, risk parity, and graduated DD de-risking |

---

## Configuration, CLI & API Reference

<details>
<summary><strong>Environment Variables (<code>.env</code>)</strong></summary>

Copy [`.env.example`](.env.example) to `.env`. Never commit `.env` or API secrets.

| Variable | Default | Purpose |
|---|---|---|
| `TRADING_MODE` | `paper` | `paper` \| `testnet` \| `live` |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | *(empty)* | Required only for authenticated Binance Testnet/Live execution |
| `BINANCE_TESTNET` | `true` | Target Binance Testnet when `true` |
| `ALPACA_API_KEY` / `ALPACA_API_SECRET` | *(empty)* | Alpaca Paper/Live credentials (also checks `ALPACA_RAW_KEY`/`ALPACA_RAW_SECRET` & `ALPACA_PAPER_KEY_ID`/`ALPACA_PAPER_SECRET_KEY`) |
| `ALPACA_PAPER` | `true` | Route to `paper-api.alpaca.markets` when `true` |
| `ALPACA_DATA_FEED` | `iex` | Alpaca data feed (`iex` free tier or `sip`) |
| `DATA_CATALOG_PATH` | `./data_catalog` | Local Parquet OHLCV & catalog cache |
| `MODEL_STORE_PATH` | `./models/saved` | Persisted ML model artifacts |
| `DATABASE_PATH` | `./nautilus_trading.db` | SQLite database for trades & open positions |
| `MAX_DAILY_LOSS_PCT` / `MAX_DRAWDOWN_PCT` | `0.03` / `0.10` | Daily loss circuit breaker (3%) & hard drawdown kill switch (10%) |
| `MAX_POSITION_NOTIONAL_PCT` / `MAX_TOTAL_EXPOSURE_PCT` | `0.20` / `1.00` | Per-position cap (20%) & gross exposure cap (100%) |
| `PORT` | `8000` | FastAPI backend port |
| `DISABLE_LIVE_FEEDS` / `DISABLE_GPU_PREWARM` | `false` | Disable live loops or startup GPU pre-warming (for tests/CI) |

</details>

<details id="cli-reference">
<summary><strong>CLI Reference (<code>nautilus_cli.py</code>)</strong></summary>

| Subcommand | Description | Key Flags |
|---|---|---|
| `backtest` | Single-asset deterministic NautilusTrader backtest | `--asset {crypto,equities}`, `--symbol`, `--timeframe`, `--strategy {adaptive,carry_trend,ml_walkforward}`, `--capital`, `--bars`, `--days`, `--folds`, `--maker`, `--spot-fees`, `--long-only`, `--refresh`, `--json-out` |
| `portfolio` | Multi-asset cross-sectional portfolio backtest | `--asset`, `--symbols ...`, `--timeframe`, `--top-k`, `--bottom-k`, `--rebalance-bars`, `--use-ml`, `--walk-forward`, `--ml-weight`, `--folds`, `--maker`, `--long-only`, `--json-out` |
| `multi` | Benchmark multiple symbols independently | `--asset`, `--symbols ...`, `--strategy {adaptive,carry_trend}`, `--timeframe`, `--maker` |
| `live-binance` | Launch native NautilusTrader Binance `TradingNode` | `--symbols ...`, `--timeframe`, `--mainnet`, `--spot` |
| `live-alpaca` | Reconcile US Equities portfolio on Alpaca (dry-run default) | `--symbols ...`, `--timeframe`, `--top-k`, `--no-ml`, `--market-orders`, `--execute` |
| `live-binance-portfolio` | Reconcile Crypto portfolio on Binance (Maker-First) | `--symbols ...`, `--timeframe`, `--top-k`, `--bottom-k`, `--long-only`, `--no-ml`, `--mainnet`, `--spot`, `--execute` |

</details>

<details id="api-reference">
<summary><strong>REST &amp; WebSocket API (<code>dashboard/nautilus_server.py</code>)</strong></summary>

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/boot/status` | Startup feed readiness, GPU pre-warm progress, and live CUDA VRAM telemetry |
| `GET` | `/api/status` | Engine uptime, ledger stats, indicator count (`50`), SQLite DB path |
| `GET` | `/api/indicators` | Full list of free $O(1)$ overlay & oscillator indicators |
| `GET` | `/api/candles/{market}/{symbol}` | Multi-timeframe OHLCV (`1m–1d`, `days=1..365`, TTL-validated Parquet cache) + 50 indicators |
| `GET` | `/api/forecast/status` | Local GPU/VRAM hardware profile & Chronos-3 / TimesFM availability |
| `POST` | `/api/forecast` | Run Chronos-3 Base / TimesFM 3.0 / Ensemble quantile forecast + event steering |
| `GET` | `/api/live/brokers` | Alpaca & Binance account connection status |
| `GET` | `/api/live/alpaca/state` | Live Alpaca Paper/Live account equity, open positions, and orders |
| `POST` | `/api/live/rebalance` | Run Alpaca or Binance portfolio rebalance (dry-run default) |
| `POST` | `/api/live/emergency-flatten` | Cancel all & liquidate all across Alpaca & Binance |
| `POST` | `/api/trade/manual` | Place manual order (`execution_mode`: `local` or `alpaca_paper`) |
| `POST` | `/api/positions/{market}/{symbol}/close` | Close an open position (`local` or `alpaca_paper`) |
| `POST` | `/api/kill-switch` | Trigger or reset local Emergency Kill Switch (`crypto`, `stocks`, `all`) |
| `POST` | `/api/backtest` | Run single-asset NautilusTrader backtest / walk-forward ML |
| `POST` | `/api/backtest/portfolio` | Run multi-asset cross-sectional portfolio / ML walk-forward backtest |
| `WS` | `/ws/crypto`, `/ws/stocks`, `/ws` | Live state stream + actions (`switch_symbol`, `add_symbol`, `remove_symbol`, `toggle_auto_trade`, `kill_switch`, `reset_kill_switch`, `close_position`) |

</details>

<details>
<summary><strong>Repository Structure</strong></summary>

```text
Python-HFT-Engine/
├── nautilus_cli.py                      # Unified CLI entrypoint
├── requirements.txt                     # Core Python & NautilusTrader dependencies
├── requirements-gpu.txt                 # Local CUDA GPU deps (Chronos-3 & TimesFM 3.0)
├── .env.example                         # Environment & risk-limit template
├── nautilus_engine/
│   ├── config.py                        # Cost profiles, risk guardrails, credentials
│   ├── instruments.py                   # Canonical CurrencyPair & Equity builders
│   ├── data/
│   │   ├── catalog.py                   # TTL-validated Parquet catalog + Binance/Alpaca/Yahoo
│   │   └── crypto_derivatives.py        # Global perpetual funding & basis fetcher
│   ├── features/
│   │   ├── streaming.py                 # 32 compiled O(1) Nautilus indicators
│   │   ├── price_action.py              # 18 causal SMC, FVG, Squeeze & Volume Profile features
│   │   └── ofi.py                       # Order Flow Imbalance & microprice tracker
│   ├── ml/
│   │   ├── alpha_model.py               # Triple-barrier PurgedAlphaEnsemble
│   │   ├── cross_sectional_ranker.py    # PurgedCrossSectionalRanker (Rank IC / ICIR)
│   │   └── foundation_models.py         # CUDA Chronos-3 Base & TimesFM 3.0 manager
│   ├── strategies/                      # Adaptive, Carry+Trend, ML Alpha & CS Portfolio
│   ├── backtest/                        # Single-asset & multi-asset Nautilus runners
│   └── live/                            # TradingNode, PaperLedger, Alpaca & Binance adapters
├── dashboard/
│   ├── nautilus_server.py               # FastAPI + WebSocket backend + GPU pre-warmer
│   ├── database.py                      # SQLite persistence layer
│   └── frontend/                        # QuantiVision React + Vite + Lightweight Charts UI
└── tests/
    └── test_nautilus_engine.py          # 17 deterministic unit & integration tests
```

</details>

---

## Testing & Verification

```bash
python3 -m pytest -v
```

Covers **17/17 passing tests**: zero training-serving skew, zero-repainting causal SMC/FVG/Squeeze/Volume Profile, triple-barrier purged walk-forward ML, cross-sectional Rank IC, deterministic NautilusTrader Maker-First backtests, OFI & kill switches, SQLite restart persistence, `/api/candles`, Alpaca crypto short guardrails, and `/api/forecast` non-crossing quantiles + event steering.

---

## Credits

Designed, engineered, and branded for **[QuantiVision](https://www.quantivision.ca/)** — visit **[https://www.quantivision.ca/](https://www.quantivision.ca/)**.

---

## License & Risk Notice

- This platform is intended for **research, education, and paper trading**. Live market execution carries substantial risk of financial loss; validate all strategies out-of-sample and in paper/testnet environments before deploying live capital.
- **Pretrained Model Licenses**: **Amazon Chronos-3** (`amazon/chronos-3-*`) is licensed under **Apache-2.0**. **Google TimesFM 3.0** (`google/timesfm-3.0-pytorch`) is governed by Google Research's non-commercial research license.
