//! Dashboard & direct market-data transport.
//! By default the client is strictly read-only; order/kill-switch REST endpoints
//! are only callable when opt-in `--trade` mode is enabled and confirmed.
use std::{collections::HashMap, time::Duration};

use anyhow::{Context, Result, bail, ensure};
use futures_util::StreamExt;
use reqwest::{
    Client, RequestBuilder, Url,
    header::{AUTHORIZATION, HeaderMap, HeaderValue},
};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, json};
use tokio::{
    sync::mpsc,
    task::JoinHandle,
    time::{sleep, timeout},
};
use tokio_tungstenite::{
    connect_async,
    tungstenite::{Message, client::IntoClientRequest, handshake::client::Request as Handshake},
};

use crate::model::*;

#[derive(Clone, Debug)]
pub enum Request {
    Feed(Market),
    Depth(String),
    History(ChartKey, bool),
    Forecast(ChartKey, String, String),
    Backtest(Backtest),
    Alpaca,
    BootStatus,
    Trade(TradeAction),
}

#[derive(Debug)]
pub enum Update {
    Feed(Snapshot),
    Disconnected(String),
    Depth(DepthState),
    History(Result<History>),
    Forecast(Result<Forecast>),
    Backtest(Result<Report>),
    Alpaca(Result<Broker>),
    Boot(Result<BootStatus>),
    TradeResult(Result<String>),
}

#[derive(Clone)]
struct Api {
    http: Client,
    base: Url,
    /// Sent with every dashboard request and feed. Never sent to Binance.
    auth: HeaderMap,
}

impl Api {
    fn new(server: &str, token: Option<&str>) -> Result<Self> {
        let mut base = Url::parse(server).context("Invalid server URL")?;
        ensure!(
            matches!(base.scheme(), "http" | "https")
                && base.host().is_some()
                && base.username().is_empty()
                && base.password().is_none()
                && base.query().is_none()
                && base.fragment().is_none(),
            "Use an HTTP(S) base URL without credentials, query or fragment"
        );
        if !base.path().ends_with('/') {
            base.path_segments_mut().expect("HTTP origin").push("");
        }
        let mut auth = HeaderMap::new();
        if let Some(token) = token.map(str::trim).filter(|t| !t.is_empty()) {
            let mut value = HeaderValue::from_str(&format!("Bearer {token}"))
                .context("The API token contains characters a header cannot carry")?;
            value.set_sensitive(true);
            auth.insert(AUTHORIZATION, value);
        }
        let http = Client::builder()
            .default_headers(auth.clone())
            .connect_timeout(Duration::from_secs(5))
            .timeout(Duration::from_secs(180))
            .redirect(reqwest::redirect::Policy::none())
            .build()?;
        Ok(Self { http, base, auth })
    }

    fn socket_url(&self, market: Market) -> Url {
        let mut url = self
            .base
            .join(&format!("ws/{}", market.name()))
            .expect("fixed WS path");
        let protocol = if self.base.scheme() == "https" {
            "wss"
        } else {
            "ws"
        };
        url.set_scheme(protocol).expect("HTTP to WS");
        url
    }

    fn feed_handshake(&self, market: Market) -> Result<Handshake> {
        let mut url = self.socket_url(market);
        url.query_pairs_mut().append_pair("stream", "delta");
        let mut request = url.as_str().into_client_request()?;
        request.headers_mut().extend(self.auth.clone());
        Ok(request)
    }

    async fn history(&self, key: ChartKey, refresh: bool) -> Result<History> {
        let mut url = self.base.join("api/candles/")?;
        url.path_segments_mut()
            .expect("HTTP origin")
            .pop_if_empty()
            .push(key.market.name())
            .push(&key.symbol);
        let request = self
            .http
            .get(url)
            .query(&[
                ("timeframe", key.interval.name),
                ("days", &key.days.to_string()),
                ("max_bars", "3000"),
                ("refresh", if refresh { "true" } else { "false" }),
                ("allow_synthetic", "false"),
            ])
            .timeout(Duration::from_secs(45));
        let history: History = response(request).await?;
        ensure!(
            history.symbol == key.symbol && history.timeframe == key.interval.name,
            "Wrong symbol or interval in candle response"
        );
        ensure!(!history.candles.is_empty(), "No chart history available");
        ensure!(
            history
                .candles
                .windows(2)
                .all(|w| w[0].timestamp < w[1].timestamp),
            "Candle times out of order"
        );
        Ok(history)
    }

    async fn forecast(&self, key: ChartKey, model: String, note: String) -> Result<Forecast> {
        #[derive(Deserialize)]
        struct Envelope {
            forecast: Forecast,
        }
        let request = self
            .http
            .post(self.base.join("api/forecast")?)
            .json(&json!({
                "market": key.market, "symbol": key.symbol, "timeframe": key.interval.name,
                "days": key.days, "horizon": 24, "model": model,
                "timesfm_version": "3.0",
                "context_note": note, "allow_synthetic": false,
            }));
        let Envelope { forecast } = response(request).await?;
        forecast.validate(&key).map_err(anyhow::Error::msg)?;
        Ok(forecast)
    }

    async fn backtest(&self, spec: Backtest) -> Result<Report> {
        #[derive(Deserialize)]
        struct Envelope {
            report: Report,
            mode: String,
        }
        let key = &spec.chart;
        if spec.strategy.is_portfolio() {
            let use_ml = spec.strategy == Strategy::PortfolioMl;
            let symbols = key.market.default_portfolio();
            let request = self
                .http
                .post(self.base.join("api/backtest/portfolio")?)
                .json(&json!({
                    "asset_class": key.market.asset(),
                    "symbols": symbols,
                    "timeframe": key.interval.name,
                    "capital": 100_000.0,
                    "bars": spec.bars().min(4000),
                    "days": key.days,
                    "top_k_long": 3,
                    "bottom_k_short": if key.market == Market::Crypto { 2 } else { 0 },
                    "rebalance_every_bars": if key.interval.secs >= 86400 {
                        if key.market == Market::Crypto { 7 } else { 21 }
                    } else { 12 },
                    "use_maker_rebalance": true,
                    "use_ml": use_ml,
                    "walk_forward": use_ml,
                    "allow_shorting": key.market == Market::Crypto,
                    "allow_synthetic": false,
                }));
            let Envelope { mut report, .. } = response(request).await?;
            if report.symbol.is_empty() {
                report.symbol = format!("{} SYMS", report.symbols.len().max(symbols.len()));
            }
            if report.timeframe.is_empty() {
                report.timeframe = key.interval.name.into();
            }
            return Ok(report);
        }
        let request = self
            .http
            .post(self.base.join("api/backtest")?)
            .json(&json!({
                "asset_class": key.market.asset(), "symbol": key.symbol,
                "timeframe": key.interval.name, "strategy": spec.strategy.name(),
                "bars": spec.bars(), "days": key.days, "allow_synthetic": false,
            }));
        let Envelope { report, mode } = response(request).await?;
        ensure!(
            report.symbol == key.symbol
                && report.timeframe == key.interval.name
                && mode == spec.strategy.name(),
            "Backtest response does not match the request"
        );
        Ok(report)
    }

    async fn alpaca(&self) -> Result<Broker> {
        let request = self
            .http
            .get(self.base.join("api/live/alpaca/state")?)
            .timeout(Duration::from_secs(40));
        response(request).await
    }

    async fn boot_status(&self) -> Result<BootStatus> {
        let request = self
            .http
            .get(self.base.join("api/boot/status")?)
            .timeout(Duration::from_secs(10));
        response(request).await
    }

    async fn trade(&self, action: TradeAction) -> Result<String> {
        match action {
            TradeAction::Automation { market, change } => {
                let mut body = json!({"market": market.name()});
                match &change {
                    PaperChange::Entries(enabled) => body["enabled"] = json!(enabled),
                    PaperChange::Filter(mode) => body["strategy"] = json!(mode),
                    PaperChange::Interval(tf) => body["timeframe"] = json!(tf),
                    PaperChange::RiskBps(bps) => body["risk_pct"] = json!(f64::from(*bps) / 100.),
                }
                let request = self
                    .http
                    .post(self.base.join("api/automation")?)
                    .json(&body)
                    .timeout(Duration::from_secs(10));
                let confirmation: Value = response(request).await?;
                ensure!(
                    confirmation["ok"] == true && confirmation["market"] == market.name(),
                    "Could not verify the paper settings response"
                );
                Ok(format!(
                    "Local sim · {} · {change} · confirmed",
                    market.name()
                ))
            }
            TradeAction::Open {
                market,
                symbol,
                side,
                alpaca_usd,
            } => {
                let mut body = json!({
                    "market": market.name(),
                    "symbol": symbol,
                    "side": side,
                    "execution_mode": "local",
                });
                let mut target = "Local Sim".to_owned();
                if let Some(usd) = alpaca_usd {
                    body["execution_mode"] = json!("alpaca_paper");
                    body["notional_usd"] = json!(usd);
                    target = format!("Alpaca Paper · ${usd}");
                }
                let request = self
                    .http
                    .post(self.base.join("api/trade/manual")?)
                    .json(&body)
                    .timeout(Duration::from_secs(20));
                let _: Value = response(request).await?;
                Ok(format!("Submitted {side} {symbol} ({target})"))
            }
            TradeAction::Close {
                market,
                symbol,
                alpaca_paper,
            } => {
                let mut url = self.base.join("api/positions/")?;
                url.path_segments_mut()
                    .expect("HTTP origin")
                    .pop_if_empty()
                    .push(market.name())
                    .push(&symbol)
                    .push("close");
                let request = self
                    .http
                    .post(url)
                    .query(&[(
                        "execution_mode",
                        if alpaca_paper {
                            "alpaca_paper"
                        } else {
                            "local"
                        },
                    )])
                    .timeout(Duration::from_secs(20));
                let _: Value = response(request).await?;
                Ok(format!("Closed {symbol} position"))
            }
            TradeAction::KillSwitch { market, trigger } => {
                let request = self
                    .http
                    .post(self.base.join("api/kill-switch")?)
                    .json(&json!({
                        "market": market.name(),
                        "action": if trigger { "trigger" } else { "reset" },
                        "reason": "QuantiVision Rust Terminal Kill Switch",
                    }))
                    .timeout(Duration::from_secs(15));
                let _: Value = response(request).await?;
                Ok(if trigger {
                    format!("Kill switch triggered ({})", market.name())
                } else {
                    format!("Kill switch reset ({})", market.name())
                })
            }
        }
    }

    async fn execute(&self, request: Request, sender: Sender) {
        let update = match request {
            Request::Feed(market) => return self.stream(market, sender).await,
            Request::Depth(symbol) => return self.stream_depth(symbol, sender).await,
            Request::History(key, refresh) => {
                // Coalesce rapid watchlist navigation before it starts a data fetch.
                if !refresh {
                    sleep(Duration::from_millis(180)).await;
                }
                Update::History(self.history(key, refresh).await)
            }
            Request::Forecast(key, model, note) => {
                Update::Forecast(self.forecast(key, model, note).await)
            }
            Request::Backtest(spec) => Update::Backtest(self.backtest(spec).await),
            Request::Alpaca => Update::Alpaca(self.alpaca().await),
            Request::BootStatus => Update::Boot(self.boot_status().await),
            Request::Trade(action) => Update::TradeResult(self.trade(action).await),
        };
        sender.send(update).await;
    }

    /// Native Rust sub-100ms Binance L2 Orderbook (@depth20@100ms) + Trade Tape (@aggTrade) stream.
    async fn stream_depth(&self, symbol: String, sender: Sender) {
        let lower = symbol.to_ascii_lowercase();
        let urls = [
            format!(
                "wss://data-stream.binance.vision/stream?streams={lower}@depth20@100ms/{lower}@aggTrade"
            ),
            format!(
                "wss://stream.binance.com:9443/stream?streams={lower}@depth20@100ms/{lower}@aggTrade"
            ),
        ];
        let mut state = DepthState {
            symbol: symbol.clone(),
            ..DepthState::default()
        };
        let mut idx = 0usize;
        let mut delay = 2u64;
        loop {
            let url = &urls[idx % urls.len()];
            idx += 1;
            let res: Result<()> = async {
                let (mut socket, _) =
                    timeout(Duration::from_secs(6), connect_async(url.as_str())).await??;
                state.connected = true;
                state.error = None;
                delay = 2;
                let mut last_emit = tokio::time::Instant::now() - Duration::from_secs(1);
                loop {
                    let msg = timeout(Duration::from_secs(12), socket.next())
                        .await
                        .context("L2 stream timed out")?
                        .context("L2 stream closed")??;
                    if let Message::Text(raw) = msg {
                        let Ok(val) = serde_json::from_str::<Value>(raw.as_str()) else {
                            continue;
                        };
                        let stream = val["stream"].as_str().unwrap_or("");
                        let data = &val["data"];
                        if stream.contains("depth") {
                            let parse_levels = |arr: Option<&Vec<Value>>| -> Vec<BookLevel> {
                                arr.into_iter()
                                    .flatten()
                                    .filter_map(|row| {
                                        let p = row.get(0)?.as_str()?.parse::<f64>().ok()?;
                                        let q = row.get(1)?.as_str()?.parse::<f64>().ok()?;
                                        (p > 0.0 && q > 0.0)
                                            .then_some(BookLevel { price: p, qty: q })
                                    })
                                    .collect()
                            };
                            let bids = parse_levels(data["bids"].as_array());
                            let asks = parse_levels(data["asks"].as_array());
                            if !bids.is_empty() && !asks.is_empty() {
                                state.bids = bids;
                                state.asks = asks;
                                state.recompute_ofi();
                            }
                        } else if stream.contains("aggTrade")
                            && let (Some(p), Some(q)) = (
                                data["p"].as_str().and_then(|s| s.parse::<f64>().ok()),
                                data["q"].as_str().and_then(|s| s.parse::<f64>().ok()),
                            )
                        {
                            state.tape.insert(
                                0,
                                TapeTrade {
                                    price: p,
                                    qty: q,
                                    buyer_is_maker: data["m"].as_bool().unwrap_or(false),
                                    ts_ms: data["T"].as_i64().unwrap_or(0),
                                },
                            );
                            state.tape.truncate(40);
                        }
                        if last_emit.elapsed() >= Duration::from_millis(120) {
                            last_emit = tokio::time::Instant::now();
                            if !sender.send(Update::Depth(state.clone())).await {
                                return Ok(());
                            }
                        }
                    } else if matches!(msg, Message::Close(_)) {
                        bail!("L2 stream closed");
                    }
                }
            }
            .await;
            let Err(err) = res else { break };
            state.connected = false;
            state.error = Some(format!("{err} · retry {delay}s"));
            if !sender.send(Update::Depth(state.clone())).await {
                break;
            }
            sleep(Duration::from_secs(delay)).await;
            delay = (delay * 2).min(16);
        }
    }

    async fn stream(&self, market: Market, sender: Sender) {
        let mut delay = 1;
        loop {
            let result = async {
                let (mut socket, _) = timeout(
                    Duration::from_secs(5),
                    connect_async(self.feed_handshake(market)?),
                )
                .await??;
                let mut initialized = false;
                loop {
                    let msg = timeout(Duration::from_secs(10), socket.next())
                        .await
                        .context("Feed timed out")?
                        .context("Feed closed")??;
                    match msg {
                        Message::Text(data) => {
                            let mut snapshot: Snapshot = serde_json::from_str(data.as_str())
                                .context("Invalid dashboard snapshot")?;
                            ensure!(snapshot.market_type == market, "Unexpected market on feed");
                            ensure!(
                                initialized || !snapshot.delta,
                                "Missing initial feed snapshot"
                            );
                            initialized = true;
                            for quote in snapshot.coins.values_mut() {
                                quote.normalize_candles();
                            }
                            if !sender.send(Update::Feed(snapshot)).await {
                                return Ok(());
                            }
                            delay = 1;
                        }
                        Message::Close(_) => bail!("Feed closed"),
                        _ => {} // Tungstenite responds to ping frames on the next read.
                    }
                }
            }
            .await;
            let Err(err): Result<()> = result else { break };
            if !sender
                .send(Update::Disconnected(format!("{err} · retry in {delay}s")))
                .await
            {
                break;
            }
            sleep(Duration::from_secs(delay)).await;
            delay = (delay * 2).min(20);
        }
    }
}

async fn response<T: DeserializeOwned>(request: RequestBuilder) -> Result<T> {
    let mut reply = request.send().await?;
    let status = reply.status();
    let mut bytes = Vec::new();
    while let Some(chunk) = reply.chunk().await? {
        ensure!(
            bytes.len() + chunk.len() <= 24 * 1024 * 1024,
            "Response too large"
        );
        bytes.extend_from_slice(&chunk);
    }
    if !status.is_success() {
        let body = serde_json::from_slice::<Value>(&bytes).unwrap_or_default();
        let detail = body["detail"]
            .as_str()
            .unwrap_or("Dashboard request failed");
        bail!("{status} · {detail}");
    }
    Ok(serde_json::from_slice(&bytes)?)
}

// Keep one worker per request kind. Generation numbers also discard responses
// already queued before a market, timeframe, or symbol change.
type Kind = std::mem::Discriminant<Request>;
type Envelope = (Kind, u64, Update);

struct Sender {
    tx: mpsc::Sender<Envelope>,
    kind: Kind,
    generation: u64,
}

impl Sender {
    async fn send(&self, update: Update) -> bool {
        self.tx
            .send((self.kind, self.generation, update))
            .await
            .is_ok()
    }
}

pub struct Network {
    api: Api,
    tx: mpsc::Sender<Envelope>,
    rx: mpsc::Receiver<Envelope>,
    tasks: HashMap<Kind, (u64, JoinHandle<()>)>,
    generation: u64,
}

impl Network {
    pub fn new(server: &str, token: Option<&str>) -> Result<Self> {
        let (tx, rx) = mpsc::channel(16);
        Ok(Self {
            api: Api::new(server, token)?,
            tx,
            rx,
            tasks: HashMap::new(),
            generation: 0,
        })
    }

    pub fn submit(&mut self, request: Request) {
        let kind = std::mem::discriminant(&request);
        if let Some((_, old)) = self.tasks.remove(&kind) {
            old.abort();
        }
        self.generation += 1;
        let sender = Sender {
            tx: self.tx.clone(),
            kind,
            generation: self.generation,
        };
        let api = self.api.clone();
        let task = tokio::spawn(async move { api.execute(request, sender).await });
        self.tasks.insert(kind, (self.generation, task));
    }

    pub fn cancel_depth(&mut self) {
        let kind = std::mem::discriminant(&Request::Depth(String::new()));
        if let Some((_, old)) = self.tasks.remove(&kind) {
            old.abort();
        }
    }

    pub async fn next(&mut self) -> Update {
        loop {
            let (kind, id, update) = self.rx.recv().await.expect("network owns a sender");
            if self
                .tasks
                .get(&kind)
                .is_some_and(|(current, _)| *current == id)
            {
                return update;
            }
        }
    }
}

impl Drop for Network {
    fn drop(&mut self) {
        for (_, task) in self.tasks.values() {
            task.abort();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use futures_util::SinkExt;
    use tokio::net::TcpListener;

    #[test]
    fn websocket_scheme_and_proxy_path_follow_base_url() {
        let api = Api::new("https://example.com/terminal", None).unwrap();
        assert_eq!(
            api.socket_url(Market::Stocks).as_str(),
            "wss://example.com/terminal/ws/stocks"
        );
        assert!(Api::new("file:///bad", None).is_err());
        assert!(Api::new("https://example.com/?key=test", None).is_err());
        assert!(Api::new("https://user:password@example.com/", None).is_err());
    }

    #[test]
    fn token_goes_to_the_dashboard_feed_and_is_not_printed() {
        let api = Api::new("http://127.0.0.1:8000", Some(" secret ")).unwrap();
        let handshake = api.feed_handshake(Market::Crypto).unwrap();
        assert_eq!(handshake.uri().query(), Some("stream=delta"));
        assert_eq!(handshake.headers()[AUTHORIZATION], "Bearer secret");
        assert!(!format!("{:?}", handshake.headers()).contains("secret"));
        for token in [None, Some(""), Some("  ")] {
            let api = Api::new("http://127.0.0.1:8000", token).unwrap();
            assert!(
                !api.feed_handshake(Market::Crypto)
                    .unwrap()
                    .headers()
                    .contains_key(AUTHORIZATION)
            );
        }
        assert!(Api::new("http://127.0.0.1:8000", Some("line\nbreak")).is_err());
    }

    #[tokio::test]
    async fn broker_orders_carry_their_dollar_size_and_the_token() {
        use tokio::io::{AsyncReadExt, AsyncWriteExt};

        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let base = format!("http://{}", listener.local_addr().unwrap());
        let server = tokio::spawn(async move {
            let (mut stream, _) = listener.accept().await.unwrap();
            let mut received = String::new();
            let mut buffer = [0; 4096];
            while !received.ends_with('}') {
                let n = stream.read(&mut buffer).await.unwrap();
                received.push_str(std::str::from_utf8(&buffer[..n]).unwrap());
            }
            let reply = "HTTP/1.1 200 OK\r\ncontent-length: 2\r\nconnection: close\r\n\r\n{}";
            stream.write_all(reply.as_bytes()).await.unwrap();
            received
        });
        let api = Api::new(&base, Some("secret")).unwrap();
        let notice = api
            .trade(TradeAction::Open {
                market: Market::Stocks,
                symbol: "AAPL".into(),
                side: "LONG",
                alpaca_usd: Some(750),
            })
            .await
            .unwrap();
        assert!(notice.contains("$750"));
        let received = server.await.unwrap();
        assert!(received.contains("authorization: Bearer secret"));
        let body: Value = serde_json::from_str(received.split("\r\n\r\n").nth(1).unwrap()).unwrap();
        assert_eq!(body["notional_usd"], 750);
        assert_eq!(body["execution_mode"], "alpaca_paper");
    }

    #[tokio::test]
    async fn delayed_messages_from_replaced_jobs_are_discarded() {
        let mut network = Network::new("http://localhost", None).unwrap();
        let kind = std::mem::discriminant(&Request::Feed(Market::Crypto));
        network.tasks.insert(kind, (2, tokio::spawn(async {})));
        for (generation, msg) in [(1, "old"), (2, "current")] {
            network
                .tx
                .send((kind, generation, Update::Disconnected(msg.into())))
                .await
                .unwrap();
        }
        assert!(matches!(network.next().await,Update::Disconnected(s) if s=="current"));
    }

    #[tokio::test]
    async fn websocket_reconnects_after_server_close() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let mut network =
            Network::new(&format!("http://{}", listener.local_addr().unwrap()), None).unwrap();
        let server = tokio::spawn(async move {
            for capital in [999.0, 1000.0] {
                let (stream, _) = listener.accept().await.unwrap();
                let mut socket = tokio_tungstenite::accept_async(stream).await.unwrap();
                let value = json!({
                    "market_type":"crypto", "capital":capital, "total_pnl":0, "gross_exposure":0,
                    "drawdown_pct":0,"max_drawdown_limit_pct":10, "daily_pnl_pct":0,
                    "max_daily_loss_limit_pct":3, "kill_switch_active":false,"kill_switch_reason":"",
                    "auto_trade_enabled":false,"coins":{}, "trades":[],
                });
                socket.send(Message::text(value.to_string())).await.unwrap();
                socket.close(None).await.unwrap();
            }
        });
        network.submit(Request::Feed(Market::Crypto));
        timeout(Duration::from_secs(8), async {
            assert!(matches!(network.next().await,Update::Feed(s) if s.capital==999.0));
            assert!(matches!(network.next().await, Update::Disconnected(_)));
            assert!(matches!(network.next().await,Update::Feed(s) if s.capital==1000.0));
            server.await.unwrap();
        })
        .await
        .unwrap();
    }
}
