# QuantiVision for the terminal

This Rust terminal client uses [Ratatui 0.30.2](https://ratatui.rs/) and the QuantiVision dashboard API — plus a native Rust WebSocket L2 orderbook stream for crypto pairs. You can keep the React web terminal open alongside it; navigation, overlays, alerts, themes, and ticker selection stay local to each terminal.

![The AAPL demo on the Desk, with candlesticks, EMA overlays, entry/stop lines, forecast bands, positions and risk limits](docs/desk.png)

![The Paper Automation view with per-symbol next-check countdown, rule-by-rule checks and decision history](docs/auto.png)

## Start here

Run these commands from the repository root with Rust 1.88 or newer and Cargo. A UTF-8 terminal at 120 × 32 or larger shows the full Desk. The layout adapts down to 64 × 18. Use a font with Braille and box-drawing characters.

```sh
cargo run --locked -- --demo
```

**Demo mode is offline.** It uses fixed sample quotes, an illustrative forecast, synthetic L2 orderbook & tape, GPU telemetry, and example single-asset & portfolio reports. No broker, GPU, Python packages or running server are needed. Try `↓` to select ETH, `c` for candles, `i` for Auto-Fibonacci + Golden Pocket, `o` to cycle RSI/MACD/Squeeze oscillators, `g` for the 2×2 Multi-Chart Matrix, `w` to switch themes (Noir / Slate / Amber), `3` for Depth L2, `6` for GPU telemetry, `?` for keys, and `q` to quit.

On Windows, build once with `cargo build --locked --release` and launch directly from PowerShell:

```powershell
.\target\release\quantivision.exe --demo
```

## Connect to the dashboard

Install the [Python dependencies](../README.md#quick-start) and start the backend in one shell. Binding to loopback keeps the server on your machine.

```sh
python -m uvicorn dashboard.nautilus_server:app --host 127.0.0.1 --port 8000
```

Start the client in another shell. The React development server is optional.

```sh
cargo run --locked --release
cargo run --locked --release -- --market stocks --symbol NVDA --timeframe 1h --days 30
cargo run --locked --release -- --theme amber
```

The default API is `http://127.0.0.1:8000`. Change it with `--server` or `QV_SERVER`. An HTTPS base URL selects WSS automatically. If the dashboard sets `DASHBOARD_API_TOKEN`, pass the same value in `QV_API_TOKEN` or `--token`. Prefer the variable: other users of the machine can see command-line arguments. Only connect to a trusted dashboard. The Rust client does not read the backend's credentials.

### Read-only by default · opt-in `--trade` mode

By default the terminal is **strictly read-only** (`READ ONLY` badge in the header): order entry, position close, and kill-switch commands are blocked. To enable manual execution and emergency kill-switch controls, launch explicitly with `--trade`:

```sh
cargo run --locked --release -- --trade
```

When `--trade` is active, the header displays `ARMED·TRADE`, and every order (`b` Buy/Long, `s` Short, `x` Close, `K` Kill Switch, or `/buy`, `/short`, `/close`, `/kill`) and local paper automation change (`Space`, `/auto on|off|tf|filter|risk`) requires **2-step confirmation** (`Y` / `Enter` to confirm, `N` / `Esc` to cancel). Press `E` or run `/exec local|alpaca` to switch manual order routing between Local Sim and Alpaca Paper. Local orders are sized by risk. Alpaca orders use the dollar amount set with `/size` (default $2,000), which the confirmation shows. Paper automation settings always apply only to the server's local simulator — never to a broker.

## Views & Features

- **1 · Desk**: Price / OHLC candlesticks, **Auto-Fibonacci + Golden Pocket (`0.618–0.650`)**, **VWAP**, **Bollinger Bands**, **EMA 9/21**, **Volume Profile (`POC/VAH/VAL`)**, live **Position Entry / SL / TP** lines, **24-bar AI Forecast** (Chronos-3 Base + TimesFM 3.0), switchable lower sub-pane (**Volume**, **RSI(14)**, **MACD**, **Squeeze**), and **2×2 Multi-Chart Matrix (`g`)**.
- **2 · Markets**: Sortable live screener (`o` cycles `SYM`, `CHG%`, `PRICE`, `RSI`, `SIG`) with inline Unicode sparklines (`TREND`) and a bottom feed sparkline.
- **3 · Depth (L2)**: Direct Rust `tokio-tungstenite` Binance `@depth20@100ms` + `@aggTrade` stream with 15-level bid/ask ladder, cumulative depth bars, spread (bps), rolling top-5 OFI imbalance meter, and scrolling live trade tape with whale (`★`) markers.
- **4 · Backtest**: Single-asset (`adaptive`, `carry_trend`, `ml_walkforward`) and **Multi-Asset Portfolio Backtest Lab** (`portfolio`, `portfolio_ml`) with walk-forward OOS folds, Rank IC, maker/taker fill breakdown, and per-symbol P&L attribution bars.
- **5 · Alpaca**: Broker account inspector (equity, cash, day P&L, buying power, open positions, and open orders).
- **6 · GPU**: Live hardware & VRAM telemetry from `GET /api/boot/status` showing CUDA device, VRAM utilization meter, Chronos-3 Base & TimesFM 3.0 GPU residency, and market feed progress.
- **7 · Auto**: Paper Automation & Strategy Monitor showing per-symbol state, next candle-close countdown, rule-by-rule check results, session decision history, and (with `--trade`) confirmed pause/resume, regime filter, signal timeframe, and risk-per-trade controls.
- **Incremental WebSockets, Mouse, Alerts & Themes**: Delta-encoded `/ws/{market}?stream=delta` updates for lower bandwidth, full mouse support (click tabs, click watchlist/markets rows, scroll-wheel zoom), price & RSI alerts with terminal bell (`/alert btc > 52000`, `/alert rsi < 30`), 3 color themes (**Noir** Black & Silver default, **Slate**, **Amber**), and persisted interactive preferences (`config.json`).

## Keyboard

| Key | Action |
| --- | --- |
| `1`–`7` or `F1`–`F7` | Desk, Markets, Depth L2, Backtest, Alpaca, GPU, Auto |
| `Tab` / `Shift+Tab` | Next or previous view |
| `↑` / `↓` or `k` / `j` | Select a watchlist symbol or scroll tables |
| `Mouse click` / `Scroll` | Click header tabs or watchlist/markets rows · scroll to zoom |
| `Enter` | Open selected market, run backtest, or refresh Alpaca / GPU |
| `m` | Switch between crypto and stocks |
| `t` / `d` | Cycle the bar interval or the current view's lookback |
| `c` / `z` | Toggle candlesticks or expand the chart |
| `e` | Toggle EMA 9 / 21 |
| `i` | Toggle Auto-Fibonacci retracement & Golden Pocket (`0.618–0.650`) |
| `v` | Cycle institutional overlays (`VWAP` → `VWAP+BB` → `VWAP+BB+VP` → `Off`) |
| `o` | Cycle Desk oscillator (`VOL` / `RSI` / `MACD` / `SQZ`) or Markets sort order |
| `g` | Toggle 2×2 Multi-Chart Matrix on the Desk |
| `w` | Cycle color theme (`Noir` Black & Silver → `Slate` → `Amber`) |
| `A` | Open the Price & RSI Alerts overlay |
| `p` | Expand local positions and closed trades (`↑↓`, `Home`, `End`) |
| `+` / `-` | Zoom in or out |
| `←` / `→` / `PgUp` / `PgDn` | Inspect individual bars (1 or 20 bars at a time) |
| `Home` / `End` | Oldest or newest loaded bar |
| `f` | Request a 24-bar AI forecast or hide the current one |
| `a` / `P` | Cycle backtest strategies / toggle Multi-Asset Portfolio mode |
| `r` | Reload history, reconnect L2/feed, or refresh Alpaca / GPU telemetry |
| `Space` | Pause or resume local paper automation on the Auto view (requires `--trade`) |
| `b` / `s` / `x` / `K` / `E` | Buy / Short / Close / Kill Switch / Exec target (requires `--trade`) |
| `/`, `:` or `Ctrl+K` | Open the command line |
| `?` / `Esc` | Show help or dismiss a panel and reset the chart |
| `q` or `Ctrl+C` | Quit |

In the command line use `Tab` for completion, `↑` and `↓` for session history, `Ctrl+U` to clear, `Enter` to submit and `Esc` to cancel.

| Command | Effect |
| --- | --- |
| `btc`, `eth`, `sol` | Select a streamed ticker in the active market |
| `stocks AAPL` / `crypto BTC` | Change market and ticker |
| `symbol AMD` | Request history in the current market, even outside its streamed watchlist |
| `tf 1h 30d` / `days 30d` | Set bar interval or lookback (Desk: 1–365d; Backtest: 30–2,000d) |
| `candles` / `line` | Choose a chart style |
| `ema`, `fib`, `vwap`, `bb`, `vp` | Toggle individual chart overlays (`on` / `off` optional) |
| `overlay all` / `overlay off` | Enable or disable all technical overlays at once |
| `osc vol\|rsi\|macd\|sqz` | Select the lower oscillator sub-pane |
| `grid on` / `grid off` | Toggle the 2×2 Multi-Chart Matrix |
| `theme noir\|slate\|amber` | Switch and persist the color theme |
| `sort sym\|chg\|price\|rsi\|sig` | Sort the Markets screener |
| `alert btc > 52000` / `alert rsi < 30` | Arm a price or RSI alert with bell notification (`alerts`, `alert reset`, `alert clear`) |
| `fc chronos3`, `fc timesfm`, `fc ensemble` | Request 24 forecast bars with the chosen GPU foundation model |
| `fc fomc volatility` / `fc off` | Pass an event note, applied by keyword, or hide projections |
| `backtest btc 90d adaptive` | Run a single-asset backtest (`adaptive`, `carry`, `ml`, `portfolio`, `portfolio_ml`) |
| `portfolio 90d` / `portfolio 90d ml` | Run a multi-asset cross-sectional portfolio backtest |
| `auto` / `auto on\|off` | Open the Auto view or pause/resume local paper entries (`--trade`) |
| `auto tf 5m` / `auto filter trend` / `auto risk 0.25` | Configure local paper signal candle, regime filter, or risk % (`--trade`, while paused) |
| `buy`, `short`, `close`, `kill`, `reset-kill` | Execution & kill switch with 2-step confirmation (only with `--trade`) |
| `exec local\|alpaca` / `size 500` | Choose where manual orders go, and the dollar size of Alpaca paper orders (`--trade`) |
| `desk`, `markets`, `depth`, `backtest`, `alpaca`, `gpu`, `auto` | Switch views |
| `risk` / `ledger` | Inspect local risk limits or full positions & closed trades |

## Plain-text snapshots

```sh
cargo run --locked -- --demo --snapshot --width 120 --height 30
cargo run --locked -- --demo --snapshot --command "fib on"
cargo run --locked -- --demo --snapshot --view depth
cargo run --locked -- --demo --snapshot --view gpu
cargo run --locked -- --demo --snapshot --command "portfolio 90d ml"
cargo run --locked -- --demo --snapshot --command "grid on"
```

## Verification

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
cargo build --locked --release
python -B terminal/tests/dashboard_smoke.py --release
```

The Python smoke test exercises the real FastAPI routes on a temporary loopback port with generated fixture bars, a temporary database, and disabled broker credentials and model downloads.

Built for [QuantiVision](https://www.quantivision.ca/).
