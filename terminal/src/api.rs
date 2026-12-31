//! Dashboard transport. The client never sends application messages on the
//! WebSocket. Selecting a ticker must not change the shared dashboard state.
use std::{collections::HashMap, time::Duration};

use anyhow::{Context, Result, bail, ensure};
use futures_util::StreamExt;
use reqwest::{Client, RequestBuilder, Url};
use serde::{Deserialize, de::DeserializeOwned};
use serde_json::{Value, json};
use tokio::{
    sync::mpsc,
    task::JoinHandle,
    time::{sleep, timeout},
};
use tokio_tungstenite::{connect_async, tungstenite::Message};

use crate::model::*;

#[derive(Clone, Debug)]
pub enum Request {
    Feed(Market),
    History(ChartKey, bool),
    Forecast(ChartKey, String, String),
    Backtest(Backtest),
    Alpaca,
}

#[derive(Debug)]
pub enum Update {
    Feed(Snapshot),
    Disconnected(String),
    History(Result<History>),
    Forecast(Result<Forecast>),
    Backtest(Result<Report>),
    Alpaca(Result<Broker>),
}

#[derive(Clone)]
struct Api {
    http: Client,
    base: Url,
}

impl Api {
    fn new(server: &str) -> Result<Self> {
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
        let http = Client::builder()
            .connect_timeout(Duration::from_secs(5))
            .timeout(Duration::from_secs(180))
            .redirect(reqwest::redirect::Policy::none())
            .build()?;
        Ok(Self { http, base })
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

    async fn execute(&self, request: Request, sender: Sender) {
        let update = match request {
            Request::Feed(market) => return self.stream(market, sender).await,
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
        };
        sender.send(update).await;
    }

    async fn stream(&self, market: Market, sender: Sender) {
        let url = self.socket_url(market);
        let mut delay = 1;
        loop {
            let result = async {
                let (mut socket, _) =
                    timeout(Duration::from_secs(5), connect_async(url.as_str())).await??;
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
    pub fn new(server: &str) -> Result<Self> {
        let (tx, rx) = mpsc::channel(8);
        Ok(Self {
            api: Api::new(server)?,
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
        let api = Api::new("https://example.com/terminal").unwrap();
        assert_eq!(
            api.socket_url(Market::Stocks).as_str(),
            "wss://example.com/terminal/ws/stocks"
        );
        assert!(Api::new("file:///bad").is_err());
        assert!(Api::new("https://example.com/?key=test").is_err());
        assert!(Api::new("https://user:password@example.com/").is_err());
    }

    #[tokio::test]
    async fn delayed_messages_from_replaced_jobs_are_discarded() {
        let mut network = Network::new("http://localhost").unwrap();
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
            Network::new(&format!("http://{}", listener.local_addr().unwrap())).unwrap();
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
