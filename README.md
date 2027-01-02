<div align="center">
  <a href="https://www.quantivision.ca/">
    <img src="dashboard/frontend/public/logo.png" alt="QuantiVision Logo" width="84" height="84" />
  </a>

  <h1>QuantiVision TradeOS</h1>

  <p>
    <strong>Quant Trading Engine + Terminal · Institutional Hybrid Quantitative Trading &amp; AI Forecasting Platform</strong><br />
    NautilusTrader Rust Core · Purged ML Ensembles · Local CUDA Foundation Models · Real-Time Multi-Asset Terminal
  </p>

  <p>
    <a href="https://www.quantivision.ca/"><img src="https://img.shields.io/badge/QuantiVision-quantivision.ca-0a0a0a?style=flat-square&logoColor=white" alt="QuantiVision" /></a>
    <img src="https://img.shields.io/badge/Python-3.12%2B-18181b?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+" />
    <img src="https://img.shields.io/badge/Engine-NautilusTrader-18181b?style=flat-square" alt="NautilusTrader" />
    <img src="https://img.shields.io/badge/GPU-Chronos--3%20Base%20%2B%20TimesFM%203.0-18181b?style=flat-square&logo=nvidia&logoColor=76b900" alt="CUDA Foundation Models" />
    <img src="https://img.shields.io/badge/Frontend-React%20%2B%20Lightweight%20Charts-18181b?style=flat-square&logo=react&logoColor=61dafb" alt="React + Lightweight Charts" />
    <a href="terminal/README.md"><img src="https://img.shields.io/badge/Rust-Ratatui%200.30.2-18181b?style=flat-square&logo=rust" alt="Rust terminal with Ratatui 0.30.2" /></a>
    <a href="#testing--verification"><img src="https://img.shields.io/badge/Tests-Python%20%7C%20Rust%20%7C%20FastAPI-10b981?style=flat-square" alt="Python, Rust and FastAPI tests" /></a>
  </p>

  <p>
    <a href="#quick-start">Quick Start</a> ·
    <a href="#native-rust-terminal">Rust Terminal</a> ·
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

**QuantiVision Terminal** combines [NautilusTrader](https://nautilustrader.io/), Python strategies and local forecasting models for crypto and US equities. The [native Rust terminal](#native-rust-terminal) and [React dashboard](#terminal--drawing-suite) share the same FastAPI and WebSocket backend. You can run both clients at once.

### Native Rust terminal

![QuantiVision Rust terminal Desk with 7 tabs, 15-minute candlesticks, EMA 9/21 overlays, entry/stop levels, 6-hour forecast bands, risk limits and simulated ledger](terminal/docs/desk.png)

![QuantiVision Rust terminal Paper Automation monitor with next candle-close countdown, rule-by-rule checks and decision history](terminal/docs/auto.png)

**Try this view** from the repository root with Rust 1.88+ and Cargo. The demo uses fixed sample data and runs without Python, a GPU, broker credentials or a dashboard server.

```sh
cargo run --locked -- --demo --market stocks
```

Press `c` for candlesticks and `e` for the moving averages shown above. Use `←` and `→` to inspect bars, `End` to return to the latest bar, `?` for help and `q` to quit.

| View | What you can do |
|---|---|
| `1` Desk | Switch markets with `m`, toggle candlesticks (`c`), EMAs (`e`), Fibonacci (`i`), overlays (`v`), forecasts (`f`), 2×2 grid (`g`), and inspect the simulated ledger (`p`). |
| `2` Markets | Sort with `o`, select a ticker with `↑` or `↓`, and press `Enter` to open its chart. |
| `3` Depth | Live native Rust Binance L2 orderbook ladder, OFI imbalance meter, and trade tape. |
| `4` Backtest | Run single-asset or multi-asset portfolio backtests (`a`, `P`, `t`, `d`, `Enter`). |
| `5` Alpaca | Inspect the configured account, positions, and open orders (`r` to refresh). |
| `6` GPU | Live CUDA device, VRAM utilization, and Chronos-3 / TimesFM 3.0 residency telemetry. |
| `7` Auto | Paper automation monitor with next candle-close countdown, rule checks, decision history, and confirmed local paper controls (`--trade`). |

The Rust client is **read-only by default**. Launch explicitly with `--trade` to unlock 2-step confirmed manual orders, kill-switch actions, and local paper automation settings. Alpaca paper orders carry the dollar size you set with `/size`. Paper automation defaults to paused on fresh setups and never routes orders to a live broker.

Press `/` to enter commands such as `stocks NVDA`, `tf 1h 30d` or `fc ensemble`. See the [terminal guide](terminal/README.md) for shortcuts, data freshness, forecast fallbacks and plain-text snapshots.

### Platform Highlights

| Pillar | Capabilities |
|---|---|
| **Zero Training–Serving Skew** | Offline ML training, deterministic Nautilus backtests, and live dashboard feeds all execute sequentially through the exact same compiled [`StreamingFeatureEngine`](nautilus_engine/features/streaming.py). |
| **Multi-Asset Data & Execution** | **Crypto**: Free Binance Vision public streams + Binance/Hyperliquid/OKX/Gate perpetual funding, charged in backtests + signed Binance Post-Only Maker (`GTX`/`LIMIT_MAKER`). **US Equities & 24/7 Crypto**: Alpaca Paper/Live REST with 50 bps pre-market spread collar, fractional orders, and Emergency Flatten. |
| **50 Causal $O(1)$ Indicators** | 32 compiled technical & Order Flow Imbalance (`OFI` / Stoikov microprice) indicators + 18 zero-repainting price-action metrics (**SMC `BOS`/`CHoCH` & sweeps**, **Fair Value Gaps**, **Volatility Squeeze**, **60-bar Volume Profile `POC`/`VAH`/`VAL`**). |
| **Leak-Free ML Alpha** | Triple-barrier `PurgedAlphaEnsemble` (LightGBM + XGBoost) and multi-asset `PurgedCrossSectionalRanker` evaluated strictly out-of-sample on Spearman Rank IC, ICIR, and top-minus-bottom spreads. |
| **Local CUDA Foundation Models** | **Amazon Chronos-3 Base (`473M`)** + **Google TimesFM 3.0 (`330M`)** kept hot in VRAM together (`~2.2 GB` on 4 GB+ NVIDIA GPUs) with startup pre-warming, non-crossing `q10–q90` probability cones, keyword-based event notes, and inverse-uncertainty sizing. TimesFM 3.0 weights are for non-commercial use only. |
| **Institutional Web Terminal** | **Black & Silver (Noir)**, **Slate Dark**, and **Light** themes; `1m–1d` × `1–365d` cached candles; full native **Fibonacci & Drawing Toolbar**; GPU pre-warm Boot Screen; SQLite-persisted trades/positions; and `Ctrl+K` command palette. |
| **[Native Rust terminal](terminal/README.md)** | Ratatui charts, EMA overlays, forecast bands, market watchlists, single-asset backtests and read-only Alpaca account snapshots. |

---

## Architecture

```mermaid
flowchart LR
    subgraph Data["Market & Alt Data"]
        BV["Binance Vision WS/REST\n(Free Crypto)"]
        HD["Binance archive / Hyperliquid / OKX / Gate\n(Funding & Basis)"]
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
        RC["PortfolioReconciler\n+ persistent risk state"]
        LA["Alpaca client"]
        LB["Binance client"]
    end

    subgraph UI["QuantiVision Terminal"]
        API["FastAPI + WebSocket\ndashboard/nautilus_server.py"]
        WEB["React + Lightweight Charts\ndashboard/frontend/"]
        TUI["Rust + Ratatui\nterminal/"]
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
    ST --> RC
    RC --> LA
    RC --> LB
    PL --> API
    LA --> API
    FM --> API
    BT --> API
    API <--> WEB
    API <--> TUI
```

---

## Quick Start

Clone the repository and run the following commands from its root.

```bash
git clone https://github.com/jatin711-debug/quantivision-tradeos.git
cd quantivision-tradeos
```

### Run the offline demo

With **Rust 1.88+** and Cargo, launch the crypto Desk in a UTF-8 terminal. Use at least 64 × 18 characters. A window of 120 × 32 or larger shows the full layout.

```sh
cargo run --locked -- --demo
```

On Windows, build the optimized executable once and launch it directly from PowerShell.

```powershell
cargo build --locked --release
.\target\release\quantivision.exe --demo
```

### 1. Install the backend for connected use

The backend requires **Python 3.12+**, the minimum for current NautilusTrader releases. Public crypto data and local simulation work without broker credentials. Use `python` in place of `python3` on Windows if needed.

```bash
python3 -m pip install -r requirements.lock   # the exact versions tests run against
```

Use `requirements.txt` instead to get the newest compatible versions.

To customize the backend, copy [`.env.example`](.env.example) to `.env` if you don't already have one.

### 2. Optional Local CUDA GPU Setup (Chronos-3 Base + TimesFM 3.0)

Skip this step for CPU-only usage (the `/api/forecast` endpoint transparently falls back to a causal EWMA quantile cone when GPU packages are absent).

```bash
# Install PyTorch with CUDA support (adjust wheel index for your driver)
python3 -m pip install "torch>=2.7" --index-url https://download.pytorch.org/whl/cu126

# Install Chronos-3 & TimesFM 3.0
python3 -m pip install -r requirements-gpu.txt
```

### 3. Launch QuantiVision Terminal

Start the backend on localhost and leave it running.

```bash
python3 -m uvicorn dashboard.nautilus_server:app --host 127.0.0.1 --port 8000
```

In a second shell, start the Rust client from the repository root.

```bash
cargo run --locked --release
```

The default server is `http://127.0.0.1:8000`. Set `QV_SERVER` in the client shell or pass `--server` to use another dashboard. The Rust client works independently of the React development server.

For the web dashboard, open **http://localhost:8000**. The backend serves the built frontend from `dashboard/frontend/dist`, so Node.js isn't needed. The **QuantiVision Boot Screen** displays live feed sync, CUDA detection, and resident GPU VRAM allocation before entering the workspace.

To work on the frontend, use **Node.js 20.19+** and open the development server at **http://localhost:5173**. Run `npm run build` and commit `dist/` with your change.

```bash
cd dashboard/frontend
npm ci
npm run dev
```

#### Access from other machines

The API can close positions and send broker orders, so without a token it only answers this computer. To use it from elsewhere, set a long random `DASHBOARD_API_TOKEN` and `HOST=0.0.0.0` in `.env`, and put the server behind HTTPS so the token isn't sent in the clear.

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # a suitable token
python3 dashboard/nautilus_server.py                            # reads HOST and PORT
```

The web dashboard asks for the token when it needs one. The Rust client reads `QV_API_TOKEN` or `--token`. Other clients send `Authorization: Bearer <token>`. Web pages on other origins are refused unless listed in `DASHBOARD_ALLOWED_ORIGINS`.

### 4. Run Backtests or Dry-Run Rebalances via CLI

Most strategies do not survive their trading costs, including several in this repository. Read [which ones were tested and how they did](docs/strategy_validation.md) before choosing one.

```bash
# Diversified daily book of ETFs, BTC and ETH, next to the same assets held untimed
python3 nautilus_cli.py book

# Preview its orders for an Alpaca account (dry-run by default; pass --execute to submit)
python3 nautilus_cli.py live-book --mode timed

# Trade the crypto pair (taker flow and funding) in a local paper account, once a day
python3 nautilus_cli.py paper-pair
python3 nautilus_cli.py paper-pair --status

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

### Paper trading the crypto pair

`paper-pair` holds about 45 Binance perpetual futures, long and short, chosen by market-order flow and funding. It is the best candidate so far and [not proven](docs/strategy_validation.md#the-crypto-pair), so it runs on paper only. It uses Binance's real quotes and funding payments, needs no API key and can't send an order.

Run it once a day shortly after 00:00 UTC. With cron, on a computer whose clock is set to UTC:

```cron
5 0 * * *  cd /path/to/quantivision-tradeos && python3 nautilus_cli.py paper-pair >> paper_pair.log 2>&1
```

- A missed day is caught up on the next run: funding is settled for the whole gap, and the account is traded to the latest targets.
- If any price can't be downloaded, nothing is traded. Run it again later.
- `--capital 20000` sets the size of a new account. The account is the file `PAPER_PAIR_PATH`. Move it away to start over.
- Binance's futures API must be available from your location.

### How live rebalances protect the account

`live-alpaca`, `live-book`, `live-binance-portfolio` and `POST /api/live/rebalance` share one reconciler:

- **Nothing is sent without `--execute`**, and a real-money account also needs `TRADING_MODE=live`.
- **Bad data stops the run.** If any symbol is missing, stale, simulated or on a different bar than the rest, no order is sent. A data outage is never read as "sell it".
- **Old orders go first.** Resting orders in the managed symbols are cancelled, and the run waits for confirmation, before positions are read.
- **Other holdings are left alone** unless you pass `--liquidate-unlisted`.
- **Losses are remembered.** Equity peaks and daily baselines are kept in `LIVE_STATE_PATH`. A drawdown breach blocks new rebalances until you review it and run `live-risk --reset ACCOUNT`.
- Position and exposure caps (for `live-book` the position cap covers coins only), order-rate limits and the exchange's own price and size rules apply to every order.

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
- **Event notes**: An optional note in the chart's **AI Forecast** popover adjusts the cone by keyword. Any note widens it, event words such as *FOMC* or *earnings* widen it more, and words such as *bullish* or *outflow* shift its median. No language model reads the note.
- **Licences**: Each result carries `license` and `commercial_use`. TimesFM 3.0, and therefore the ensemble, is for non-commercial use only.

---

## Terminal & Drawing Suite

### Web dashboard views (`dashboard/frontend/`)

![QuantiVision React Web Trading Terminal with live BTCUSDT 15-minute candlesticks, Fibonacci & drawing toolbar, live ticker strip and collapsible execution blotter](dashboard/docs/web-terminal.png)

![QuantiVision React Web Paper Automation monitor with local simulator controls, monitored symbols table, rule checks and decision history](dashboard/docs/web-automation.png)

- **Trading Terminal**: Live ticker strip (`+ Add Pair/Ticker`), clean `O(1)` incremental candlestick/area/line chart (`1m/5m/15m/1h/4h/1d` × `1D–1Y` + custom days with 45s client LRU cache), opt-in indicator overlays (off by default), `RSI` / `MACD` / `Squeeze` oscillators, **AI Forecast** cone, collapsible bottom blotter, Risk Kill Switch, and dual **Local Sim / Alpaca Paper** Order Ticket.
- **Paper Automation**: Dedicated local paper simulator monitor with explicit pause/enable confirmation, Adaptive Regime filters (`All regimes`, `Trend only`, `Range only`, `Breakout`), signal timeframe (`1m`/`5m`/`15m`), risk-per-trade %, next candle-close countdown, rule-by-rule checks, and session decision history.
- **Backtest & ML Lab**: Single-asset and cross-sectional multi-asset portfolio backtests + purged walk-forward ML with equity curves and per-symbol attribution.
- **Markets Screener**, **Positions & Risk**, **Execution Blotter** (with trade provenance, entry/exit UTC, bars held, and CSV export), **Analytics & 24-Metric Telemetry**, **Brokers & Settings** (with **Black & Silver / Slate / Light** theme picker), and global **`Ctrl+K` Command Palette**.

### Web chart drawing and Fibonacci tools
Implemented via Lightweight Charts v5 `ISeriesPrimitive` Canvas2D rendering ([`drawingPrimitives.js`](dashboard/frontend/src/components/chart/drawingPrimitives.js), [`DrawingToolbar.jsx`](dashboard/frontend/src/components/chart/DrawingToolbar.jsx)) with per-symbol `localStorage` persistence:

- **Fibonacci Suite**: **Fib Retracement** (shaded `0`–`1` with highlighted `0.618–0.65` Golden Pocket), **Trend-Based Fib Extension** (`A → B → C`, `0.382–2.618`), **Fib Time Zones** (`1, 2, 3, 5, 8, 13, 21, 34, 55`), and 1-click **Auto-Fib (Live Swings)**.
- **Lines & Zones**: Trendline, Ray, Extended Line, Horizontal S/R Line, Vertical Line, Parallel Channel, and Supply/Demand Zone Box.
- **Risk/Reward & Utilities**: Draggable **Long / Short Position** boxes with live `R:R` ratio & `%` labels, **Measure Ruler** (`$Δ`, `%`, bars, duration), inline **Text Notes**, **Freehand Brush**, **Magnet OHLC Snap**, **Stay in Drawing Mode**, **Lock**, **Hide/Show**, and **`Esc` / `Del`** shortcuts.

---

## Quant Strategies & Indicators

| Strategy | Module | Core Alpha & Execution |
|---|---|---|
| **`AdaptiveRegimeStrategy`** | [`adaptive_regime_strategy.py`](nautilus_engine/strategies/adaptive_regime_strategy.py) | EMA-200 macro filter + causal regime-conditioned trend vs. mean-reversion vs. high-volatility logic with ATR trailing stops |
| **Diversified daily book** | [`book/`](nautilus_engine/book) | Ten ETFs, BTC and ETH, decided once a day. The timed version is always shown next to the same assets untimed. [Results and limits](docs/strategy_validation.md) |
| **Crypto pair** | [`crypto_pair/`](nautilus_engine/crypto_pair) | 50 most traded Binance perpetuals, long and short by taker flow and funding. Paper account only. [Results and limits](docs/strategy_validation.md#the-crypto-pair) |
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
| `TRADING_MODE` | `paper` | `paper` \| `testnet` \| `live`. Orders to real-money accounts are refused unless this is `live` |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | *(empty)* | Required only for authenticated Binance Testnet/Live execution |
| `BINANCE_TESTNET` | `true` | Target Binance Testnet when `true` |
| `ALPACA_API_KEY` / `ALPACA_API_SECRET` | *(empty)* | Alpaca Paper/Live credentials (also checks `ALPACA_RAW_KEY`/`ALPACA_RAW_SECRET` & `ALPACA_PAPER_KEY_ID`/`ALPACA_PAPER_SECRET_KEY`) |
| `ALPACA_PAPER` | `true` | Route to `paper-api.alpaca.markets` when `true` |
| `ALPACA_DATA_FEED` | `iex` | Alpaca data feed (`iex` free tier or `sip`) |
| `DATA_CATALOG_PATH` | `./data_catalog` | Local Parquet OHLCV & catalog cache |
| `MODEL_STORE_PATH` | `./models/saved` | Persisted ML model artifacts |
| `DATABASE_PATH` | `./nautilus_trading.db` | SQLite database for trades & open positions |
| `LIVE_STATE_PATH` | `./live_risk_state.json` | Equity peaks and daily baselines of live broker accounts |
| `PAPER_PAIR_PATH` | `./paper_pair_account.json` | Paper account of the crypto pair |
| `DASHBOARD_API_TOKEN` | *(empty)* | Required from every API client when set. Without it, only this computer can connect |
| `DASHBOARD_ALLOWED_ORIGINS` | *(empty)* | Extra browser origins allowed to call the API, comma separated |
| `MAX_DAILY_LOSS_PCT` / `MAX_DRAWDOWN_PCT` | `0.03` / `0.10` | Daily loss circuit breaker (3%) & hard drawdown kill switch (10%) |
| `MAX_POSITION_NOTIONAL_PCT` / `MAX_TOTAL_EXPOSURE_PCT` | `0.20` / `1.00` | Per-position cap (20%) & gross exposure cap (100%) |
| `MAX_ORDERS_PER_MINUTE` | `10` | Order-rate limit of live rebalances and the Binance node |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | Bind address of `python dashboard/nautilus_server.py` |
| `DISABLE_LIVE_FEEDS` / `DISABLE_GPU_PREWARM` | `false` | Disable live loops or startup GPU pre-warming (for tests/CI) |

</details>

<details id="cli-reference">
<summary><strong>CLI Reference (<code>nautilus_cli.py</code>)</strong></summary>

| Subcommand | Description | Key Flags |
|---|---|---|
| `book` | Backtest the diversified daily book against the same assets untimed and SPY | `--start`, `--cost-multiplier`, `--trials`, `--refresh`, `--json-out` |
| `live-book` | Reconcile the book on Alpaca (dry-run default) | `--mode {timed,passive}` (required), `--equity` (dry runs), `--execute` |
| `paper-pair` | Trade the crypto pair in a local paper account | `--capital` (new accounts), `--status`, `--json-out` |
| `backtest` | Single-asset deterministic NautilusTrader backtest | `--asset {crypto,equities}`, `--symbol`, `--timeframe`, `--strategy {adaptive,carry_trend,ml_walkforward}`, `--capital`, `--bars`, `--days`, `--folds`, `--maker`/`--no-maker` (default: only `carry_trend` enters passively), `--spot-fees`, `--long-only`, `--trials`, `--refresh`, `--allow-synthetic`, `--json-out` |
| `portfolio` | Multi-asset cross-sectional portfolio backtest | `--asset`, `--symbols ...`, `--timeframe`, `--top-k`, `--bottom-k`, `--rebalance-bars`, `--use-ml`, `--walk-forward`, `--ml-weight`, `--folds`, `--maker`, `--long-only`, `--json-out` |
| `multi` | Benchmark multiple symbols independently | `--asset`, `--symbols ...`, `--strategy {adaptive,carry_trend}`, `--timeframe`, `--maker`/`--no-maker` |
| `live-binance` | Launch native NautilusTrader Binance `TradingNode` | `--symbols ...`, `--timeframe`, `--mainnet`, `--spot` |
| `live-alpaca` | Reconcile US Equities portfolio on Alpaca (dry-run default) | `--symbols ...`, `--timeframe`, `--top-k`, `--no-ml`, `--market-orders`, `--liquidate-unlisted`, `--execute` |
| `live-binance-portfolio` | Reconcile Crypto portfolio on Binance (Maker-First) | `--symbols ...`, `--timeframe`, `--top-k`, `--bottom-k`, `--long-only`, `--no-ml`, `--market-orders`, `--mainnet`, `--spot`, `--liquidate-unlisted`, `--execute` |
| `live-risk` | Show live drawdown baselines, or resume a halted account | `--reset ACCOUNT` (for example `alpaca:paper`) |

Bars default to one day. Crypto backtests trade perpetual futures and include their funding, unless you pass `--spot-fees`. `--trials N` raises the bar for the Sharpe ratio after trying N variants.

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
| `POST` | `/api/forecast` | Run Chronos-3 Base / TimesFM 3.0 / Ensemble quantile forecast with an optional event note |
| `GET` | `/api/live/brokers` | Alpaca & Binance account connection status |
| `GET` | `/api/live/alpaca/state` | Live Alpaca Paper/Live account equity, open positions, and orders |
| `POST` | `/api/live/rebalance` | Run Alpaca or Binance portfolio rebalance (dry-run default) |
| `POST` | `/api/live/emergency-flatten` | Cancel orders and close positions on Alpaca, Binance or both. Stops a running rebalance and reports anything left open |
| `POST` | `/api/trade/manual` | Place manual order (`execution_mode`: `local`, sized by risk, or `alpaca_paper`, which needs `notional_usd`) |
| `POST` | `/api/automation` | Pause, resume or configure local paper automation |
| `POST` | `/api/positions/{market}/{symbol}/close` | Close an open position (`local` or `alpaca_paper`) |
| `POST` | `/api/kill-switch` | Trigger or reset local Emergency Kill Switch (`crypto`, `stocks`, `all`) |
| `POST` | `/api/backtest` | Run single-asset NautilusTrader backtest / walk-forward ML |
| `POST` | `/api/backtest/portfolio` | Run multi-asset cross-sectional portfolio / ML walk-forward backtest |
| `WS` | `/ws/crypto`, `/ws/stocks`, `/ws` | Live state stream + actions (`switch_symbol`, `add_symbol`, `remove_symbol`, `toggle_auto_trade`, `kill_switch`, `reset_kill_switch`, `close_position`) |

</details>

<details>
<summary><strong>Repository Structure</strong></summary>

```text
quantivision-tradeos/
├── nautilus_cli.py                      # Unified CLI entrypoint
├── requirements.txt                     # Direct Python dependencies
├── requirements.lock                    # Exact tested versions, tests and linter included
├── requirements-dev.txt                 # Test and lint tools
├── requirements-gpu.txt                 # Local CUDA GPU deps (Chronos-3 & TimesFM 3.0)
├── .env.example                         # Environment & risk-limit template
├── nautilus_engine/
│   ├── config.py                        # Cost profiles, risk guardrails, credentials
│   ├── instruments.py                   # Canonical CurrencyPair & Equity builders
│   ├── timeframes.py                    # Bar durations, annualisation, closed and stale bars
│   ├── data/
│   │   ├── catalog.py                   # TTL-validated Parquet catalog + Binance/Alpaca/Yahoo
│   │   ├── universe.py                  # Loads a basket and reports what is missing or simulated
│   │   └── crypto_derivatives.py        # Global perpetual funding & basis fetcher
│   ├── features/
│   │   ├── streaming.py                 # 32 compiled O(1) Nautilus indicators
│   │   ├── price_action.py              # 18 causal SMC, FVG, Squeeze & Volume Profile features
│   │   └── ofi.py                       # Order Flow Imbalance & microprice tracker
│   ├── ml/
│   │   ├── alpha_model.py               # Triple-barrier PurgedAlphaEnsemble
│   │   ├── cross_sectional_ranker.py    # PurgedCrossSectionalRanker (Rank IC / ICIR)
│   │   └── foundation_models.py         # CUDA Chronos-3 Base & TimesFM 3.0 manager
│   ├── trading/                         # Rules shared by backtest, paper and live trading
│   │   ├── exits.py                     # Stop, target, trail and time stop
│   │   ├── sizing.py, costs.py          # Position size and round-trip cost gate
│   │   ├── risk.py                      # Drawdown and daily-loss breakers
│   │   └── allocation.py                # Factor scores to portfolio weights
│   ├── book/                            # Diversified daily book: rules, weights, simulator
│   ├── strategies/                      # Adaptive, Carry+Trend, ML Alpha & CS Portfolio
│   ├── backtest/                        # Engine setup, runners and performance metrics
│   └── live/                            # See the module list in live/__init__.py
├── Cargo.toml                           # Rust workspace
├── terminal/                            # Ratatui client, offline demo and smoke tests
├── dashboard/
│   ├── nautilus_server.py               # FastAPI routes and WebSocket feeds
│   ├── hub.py                           # Market feeds, paper ledgers and GPU pre-warming
│   ├── automation.py                    # Local paper automation
│   ├── research.py, candles.py          # Forecasts, backtests and chart data
│   ├── broker_api.py                    # /api/live routes and Alpaca paper orders
│   ├── security.py                      # Token, origin and loopback checks
│   ├── database.py                      # SQLite persistence layer
│   └── frontend/                        # QuantiVision React + Vite + Lightweight Charts UI
├── docs/                                # Strategy validation results and research
└── tests/                               # Offline test suite, one module per subject
```

</details>

---

## Testing & Verification

Run the Rust tests and check formatting and lints from the repository root.

```sh
cargo test --workspace --locked
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
```

With the Python dependencies installed, test the compiled client against the real FastAPI routes. The [smoke test](terminal/tests/dashboard_smoke.py) uses fixture data, a temporary database and a local server. It disables broker credentials and model downloads.

```sh
cargo build --locked --release
python3 -B terminal/tests/dashboard_smoke.py --release
```

Run the Python suite and linter separately. The tests need no network, credentials or GPU.

```bash
python3 -m pip install -r requirements.lock
python3 -m pytest
ruff check .
```

The suite covers fills, costs and funding, the daily book, walk-forward ML, signals, live order safety, broker clients, API access control, persistence, market data and forecasts.

Test and build the web dashboard from `dashboard/frontend`.

```bash
npm ci
npm test
npm run build
```

[CI](.github/workflows/ci.yml) runs all of this on every pull request, and checks that the committed `dist/` matches the sources. After changing `requirements.txt` or `requirements-dev.txt`, refresh the lock file with the command at the top of `requirements.lock`.

---

## Credits

Designed, engineered, and branded for **[QuantiVision](https://www.quantivision.ca/)** — visit **[https://www.quantivision.ca/](https://www.quantivision.ca/)**.

---

## License & Risk Notice

- This platform is intended for **research, education, and paper trading**. Live market execution carries substantial risk of financial loss; validate all strategies out-of-sample and in paper/testnet environments before deploying live capital.
- **Pretrained Model Licenses**: **Amazon Chronos-3** (`amazon/chronos-3-*`) is licensed under **Apache-2.0**. **Google TimesFM 3.0** (`google/timesfm-3.0-pytorch`) may only be used non-commercially (TimesFM Non-Commercial License v1.0).
