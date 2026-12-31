# QuantiVision for the terminal

This read-only Rust client uses [Ratatui 0.30.2](https://ratatui.rs/) and the existing QuantiVision dashboard API. You can keep the React dashboard open alongside it. Navigation and ticker selection stay local to each terminal.

![The AAPL demo on the Desk, with candlesticks, EMA overlays, forecast bands, positions and risk limits](docs/desk.png)

## Start here

Run these commands from the repository root with Rust 1.88 or newer and Cargo. A UTF-8 terminal at 120 × 32 or larger shows the full Desk. The layout adapts down to 64 × 18. Use a font with Braille and box-drawing characters.

```sh
cargo run --locked -- --demo
```

**Demo mode is offline.** It uses fixed sample quotes, an illustrative forecast and an example report. No broker, GPU, Python packages or running server are needed. Try `↓` to select ETH, `c` to switch to candles, `e` to show moving averages and `←` to inspect a previous bar. Press `End` to return to the latest bar, `?` to see the keys and `q` to quit.

To reproduce the preview, run `cargo run --locked -- --demo --market stocks` at 128 × 34, then press `c` and `e`.

On Windows, build once with `cargo build --locked --release` and launch the demo directly from PowerShell with `.\target\release\quantivision.exe --demo`.

## Connect to the dashboard

Install the [Python dependencies](../README.md#quick-start) and start the backend in one shell. Binding to loopback keeps the server on your machine.

```sh
python -m uvicorn dashboard.nautilus_server:app --host 127.0.0.1 --port 8000
```

Start the client in another shell. The React development server is optional.

```sh
cargo run --locked --release
cargo run --locked --release -- --market stocks --symbol NVDA --timeframe 1h --days 30
```

The default API is `http://127.0.0.1:8000`. Change it with `--server` or `QV_SERVER`. An HTTPS base URL selects WSS automatically. Only connect to a trusted dashboard. The Rust client does not read the backend's credentials.

**Read-only scope.** The terminal can request history, forecasts, backtests and account snapshots. It has no order entry, rebalance, kill-switch or broker-flatten action. The server independently manages its own feeds, cache, model loading, simulation and persistence. The Desk displays that local simulation. Alpaca displays the separately configured account and identifies paper or live mode when connected.

## Keyboard

| Key | Action |
| --- | --- |
| `1`–`4` or `F1`–`F4` | Desk, Markets, Backtest, Alpaca |
| `Tab` / `Shift+Tab` | Next or previous view |
| `↑` / `↓` or `k` / `j` | Select a watchlist symbol or scroll the Alpaca tables |
| `Enter` | Open the selected market, run the configured backtest or refresh Alpaca |
| `m` | Switch between crypto and stocks |
| `t` / `d` | Cycle the bar interval or the current view's lookback |
| `c` / `z` | Toggle candlesticks or expand the chart |
| `e` | Toggle the 9- and 21-bar exponential moving averages (EMAs) |
| `p` | Expand local positions and closed trades. Use the arrows, `Home` and `End` to browse. |
| `+` / `-` | Zoom in or out |
| `←` / `→` | Inspect individual bars |
| `Page Up` / `Page Down` | Move 20 bars at a time |
| `Home` / `End` | Oldest or newest loaded bar |
| `f` | Request a forecast or hide the current one |
| `a` | Cycle backtest strategies |
| `r` | Reload Desk history, reconnect Markets or refresh Alpaca |
| `/`, `:` or `Ctrl+K` | Open the command line |
| `?` / `Esc` | Show help or dismiss a panel and reset the chart |
| `q` or `Ctrl+C` | Quit |

In the command line use `Tab` for the suggested completion, `↑` and `↓` for session history, `Ctrl+U` to clear, `Enter` to submit and `Esc` to cancel.

| Command | Effect |
| --- | --- |
| `btc`, `eth`, `sol` | Select a streamed ticker in the active market |
| `stocks AAPL` / `crypto BTC` | Change market and ticker |
| `symbol AMD` | Request history in the current market, even outside its streamed watchlist |
| `tf 1h 30d` / `days 30d` | Set the bar interval or lookback. The Desk accepts 1–365 days and Backtest accepts 30–2,000 days. |
| `candles` / `line` | Choose a chart style |
| `ema on` / `ema off` | Show or hide both moving averages |
| `fc chronos3`, `fc timesfm`, `fc ensemble` | Request 24 forecast bars with the chosen model |
| `fc fomc volatility` | Pass a scenario note to the current model. The backend applies a keyword-based adjustment. |
| `fc off` | Hide projections |
| `risk` | Inspect the local simulated ledger and limits |
| `ledger` | Inspect positions and the 50 most recent closed trades received from the server |
| `backtest btc 90d adaptive` | Run a single-asset backtest for the selected interval |
| `desk`, `markets`, `backtest`, `alpaca` | Open a view |

### Reading the data

- **Feed.** `● WS` indicates a dashboard connection. Ticker change is measured from the backend's initial reference price. Stream signals use 1-minute crypto bars or 5-minute stock bars. The Desk shows the chart interval separately. The server can update indicators during an unfinished candle. The Desk and Markets hide trade signals when the feed stalls, disconnects or sends old quotes.
- **History.** Supported intervals are `1m`, `5m`, `15m`, `1h`, `4h` and `1d`. The chart requests up to 3,000 bars. It replaces updates at the same timestamp and builds larger crypto bars from consecutive 1-minute data. Other stock intervals follow the history API's session boundaries. Times use UTC. If the server falls back to cached history, inspect the bar timestamp. `OLD` marks a quote older than two feed intervals, including outside market hours.
- **Moving averages.** The terminal uses the selected chart's closing prices, including bars outside the visible window. Each EMA starts with the mean of its first 9 or 21 bars. A dash means there are too few bars. Missing crypto intervals restart the calculation. Stock session breaks do not. The labels follow the cursor as you inspect earlier bars.
- **Forecast.** The three paths show the 10th, 50th and 90th percentiles. On a 15-minute chart, 24 projected bars span six hours. The display labels the statistical EWMA fallback and hides a forecast if its time origin no longer matches the chart. Use `r` and then `/fc` to fetch fresh data.
- **Backtest.** Choose `adaptive`, `carry` (crypto only) or `ml` for walk-forward validation. Use `--view backtest --days 180` to open the setup for 180 days. Press Enter to run it. The Desk and Backtest share the bar interval and keep separate lookbacks. The API accepts 30–2,000 days and 200–5,000 requested bars. Provider limits and cached data may change actual coverage. The results show bars processed where available. Connected requests set `allow_synthetic=false`.
- **Connectivity.** The last snapshot stays visible with a stale or offline warning during a disconnect. Reconnects back off to 20 seconds. No demo data is substituted. Alpaca reads occur only on opening or refreshing that tab.

## Plain-text snapshots

```sh
cargo run --locked -- --demo --snapshot --width 100 --height 28
cargo run --locked -- --demo --snapshot --command candles
cargo run --locked -- --demo --snapshot --command "ema on"
cargo run --locked -- --snapshot --view markets --market stocks
cargo run --locked -- --snapshot --command "fc ensemble"
```

## Verification

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
cargo build --locked
python -B terminal/tests/dashboard_smoke.py
```

The Python smoke test uses the real FastAPI routes on a temporary loopback port with generated fixture bars, a temporary database and disabled broker credentials and model downloads. It requires the repository's Python dependencies. To test the optimized binary, build with `cargo build --locked --release` and run `python -B terminal/tests/dashboard_smoke.py --release`.
