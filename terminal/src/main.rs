mod api;
mod app;
mod demo;
mod model;
mod prompt;
#[cfg(test)]
mod tests;
mod ui;

use std::{
    io::{self, IsTerminal},
    time::Duration,
};

use anyhow::{Context, Result, ensure};
use clap::Parser;
use crossterm::event::{Event, EventStream};
use futures_util::StreamExt;
use ratatui::{DefaultTerminal, Terminal, backend::TestBackend};
use tokio::time::timeout;

use api::Network;
use app::{App, Load, View};
use model::{ChartKey, Interval, Market};

#[derive(Parser)]
#[command(
    version,
    about,
    after_help = "Inside the terminal, press ? for keys and commands. Press q to exit."
)]
struct Args {
    /// Use fixed examples offline. No HTTP or WebSocket connections.
    #[arg(long)]
    demo: bool,
    /// Base URL of the QuantiVision FastAPI dashboard.
    #[arg(long, env = "QV_SERVER", default_value = "http://127.0.0.1:8000")]
    server: String,
    #[arg(long, value_enum, default_value = "crypto")]
    market: Market,
    /// Ticker to select, for example BTC or AAPL.
    #[arg(long)]
    symbol: Option<String>,
    #[arg(long, default_value = "15m")]
    timeframe: Interval,
    /// Lookback in days. Charts use 1–365 (default 7), Backtest uses 30–2000 (default 90).
    #[arg(long)]
    days: Option<String>,
    #[arg(long, value_enum, default_value = "desk")]
    view: View,
    /// Print one frame without taking over the terminal.
    #[arg(long)]
    snapshot: bool,
    /// Apply one terminal command before printing a snapshot.
    #[arg(long, requires = "snapshot")]
    command: Option<String>,
    /// Snapshot width in columns.
    #[arg(long, default_value_t = 132, value_parser = clap::value_parser!(u16).range(20..=400))]
    width: u16,
    /// Snapshot height in lines.
    #[arg(long, default_value_t = 38, value_parser = clap::value_parser!(u16).range(5..=150))]
    height: u16,
}

impl Args {
    fn initial_app(&self) -> Result<App> {
        let days = self
            .days
            .as_deref()
            .map(|s| self.view.parse_days(s))
            .transpose()
            .map_err(anyhow::Error::msg)?;
        let key = ChartKey {
            market: self.market,
            symbol: self
                .market
                .symbol(
                    self.symbol
                        .as_deref()
                        .unwrap_or(self.market.default_symbol()),
                )
                .map_err(anyhow::Error::msg)?,
            interval: self.timeframe,
            days: days.filter(|_| self.view != View::Backtest).unwrap_or(7),
        };
        let mut app = App::new(key, self.view, self.demo);
        if self.view == View::Backtest
            && let Some(days) = days
        {
            app.lab.chart.days = days;
        }
        Ok(app)
    }
}

#[tokio::main]
async fn main() -> Result<()> {
    let args = Args::parse();
    let mut app = args.initial_app()?;
    let mut network = if args.demo {
        None
    } else {
        Some(Network::new(&args.server)?)
    };
    if args.snapshot {
        if let Some(net) = network.as_mut() {
            load_snapshot(&mut app, net).await?;
        }
        if let Some(command) = args.command {
            app.execute(&command).map_err(anyhow::Error::msg)?;
            if let Some(net) = network.as_mut() {
                load_snapshot(&mut app, net).await?;
            }
        }
        println!("{}", snapshot(&app, args.width, args.height)?);
        return Ok(());
    }
    ensure!(
        io::stdin().is_terminal() && io::stdout().is_terminal(),
        "Interactive mode needs a terminal. Use --snapshot for plain text."
    );
    let mut terminal = ratatui::try_init()?;
    let result = run(&mut terminal, &mut app, network).await;
    ratatui::restore();
    result
}

fn submit(app: &mut App, network: &mut Network) {
    for request in app.requests.drain(..) {
        network.submit(request);
    }
}

async fn load_snapshot(app: &mut App, network: &mut Network) -> Result<()> {
    timeout(Duration::from_secs(185), async {
        loop {
            submit(app, network);
            if app.view != View::Alpaca
                && let Some(err) = &app.feed_error
            {
                anyhow::bail!("Dashboard unavailable: {err}");
            }
            let ready = match app.view {
                View::Alpaca => !matches!(app.broker, Load::Loading),
                View::Backtest => app.feed.is_some() && !matches!(app.report, Load::Loading),
                View::Desk => {
                    app.feed.is_some()
                        && !app.loading_history
                        && !matches!(app.forecast, Load::Loading)
                }
                View::Markets => app.feed.is_some(),
            };
            if ready {
                return Ok(());
            }
            app.apply(network.next().await);
        }
    })
    .await
    .context("Timed out waiting for dashboard data")?
}

fn snapshot(app: &App, width: u16, height: u16) -> Result<String> {
    let mut terminal = Terminal::new(TestBackend::new(width, height))?;
    terminal.draw(|frame| ui::render(frame, app))?;
    Ok(terminal
        .backend()
        .buffer()
        .content
        .chunks(width as usize)
        .map(|cells| {
            cells
                .iter()
                .map(|c| c.symbol())
                .collect::<String>()
                .trim_end()
                .to_owned()
        })
        .collect::<Vec<_>>()
        .join("\n"))
}

async fn run(
    terminal: &mut DefaultTerminal,
    app: &mut App,
    mut network: Option<Network>,
) -> Result<()> {
    let mut events = EventStream::new();
    let mut clock = tokio::time::interval(Duration::from_secs(1));
    while !app.quit {
        if let Some(net) = &mut network {
            submit(app, net);
        }
        terminal.draw(|frame| ui::render(frame, app))?;
        tokio::select! {
            event = events.next() => match event {
                Some(Ok(Event::Key(key))) => app.handle(key),
                Some(Err(err)) => return Err(err.into()),
                None => break,
                _ => {}
            },
            update = async { network.as_mut().unwrap().next().await }, if network.is_some() => app.apply(update),
            _ = clock.tick(), if !app.demo => {}
        }
    }
    Ok(())
}
