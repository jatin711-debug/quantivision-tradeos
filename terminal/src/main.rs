mod api;
mod app;
mod demo;
mod model;
mod prompt;
#[cfg(test)]
mod tests;
mod ui;

use std::{
    io::{self, IsTerminal, Write},
    time::Duration,
};

use anyhow::{Context, Result, ensure};
use clap::{Parser, ValueEnum};
use crossterm::{
    event::{DisableMouseCapture, EnableMouseCapture, Event, EventStream},
    execute,
};
use futures_util::StreamExt;
use ratatui::{DefaultTerminal, Terminal, backend::TestBackend, layout::Rect};
use tokio::time::timeout;

use api::Network;
use app::{App, Load, View};
use model::{ChartKey, Interval, Market, ThemeKind};

#[derive(Clone, Copy, Debug, ValueEnum)]
enum CliTheme {
    Noir,
    Slate,
    Amber,
}

impl From<CliTheme> for ThemeKind {
    fn from(value: CliTheme) -> Self {
        match value {
            CliTheme::Noir => ThemeKind::Noir,
            CliTheme::Slate => ThemeKind::Slate,
            CliTheme::Amber => ThemeKind::Amber,
        }
    }
}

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
    /// Opt in to manual trades, local automation settings and halts with confirmation.
    #[arg(long)]
    trade: bool,
    /// Color theme: noir (black & silver), slate (dark), or amber (Bloomberg).
    #[arg(long, value_enum)]
    theme: Option<CliTheme>,
    /// Base URL of the QuantiVision FastAPI dashboard.
    #[arg(long, env = "QV_SERVER", default_value = "http://127.0.0.1:8000")]
    server: String,
    /// API token, when the dashboard sets DASHBOARD_API_TOKEN.
    #[arg(long, env = "QV_API_TOKEN", hide_env_values = true)]
    token: Option<String>,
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
        let mut app = App::new(key, self.view, self.demo).with_trade(self.trade);
        if let Some(theme) = self.theme {
            app = app.with_theme(theme.into());
        }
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
        Some(Network::new(&args.server, args.token.as_deref())?)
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
    if !args.demo {
        app.load_user_config();
        if let Some(theme) = args.theme {
            app.theme = theme.into();
        }
        // Fetch GPU/boot telemetry in the background so the header VRAM pill populates live.
        app.inspect_boot();
    }
    ensure!(
        io::stdin().is_terminal() && io::stdout().is_terminal(),
        "Interactive mode needs a terminal. Use --snapshot for plain text."
    );
    let mut terminal = ratatui::try_init()?;
    let _ = execute!(io::stdout(), EnableMouseCapture);
    let result = run(&mut terminal, &mut app, network).await;
    let _ = execute!(io::stdout(), DisableMouseCapture);
    ratatui::restore();
    result
}

fn submit(app: &mut App, network: &mut Network) {
    if app.view != View::Depth {
        network.cancel_depth();
    }
    for request in app.requests.drain(..) {
        network.submit(request);
    }
}

async fn load_snapshot(app: &mut App, network: &mut Network) -> Result<()> {
    timeout(Duration::from_secs(185), async {
        loop {
            // Never dial external Binance WS during offline/headless --snapshot.
            app.requests
                .retain(|r| !matches!(r, api::Request::Depth(_)));
            submit(app, network);
            if !matches!(app.view, View::Alpaca | View::Gpu)
                && let Some(err) = &app.feed_error
            {
                anyhow::bail!("Dashboard unavailable: {err}");
            }
            let ready = match app.view {
                View::Alpaca => !matches!(app.broker, Load::Loading),
                View::Gpu => !matches!(app.boot, Load::Loading),
                View::Backtest => app.feed.is_some() && !matches!(app.report, Load::Loading),
                View::Desk => {
                    app.feed.is_some()
                        && !app.loading_history
                        && !matches!(app.forecast, Load::Loading)
                }
                View::Markets | View::Depth | View::Automation => app.feed.is_some(),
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
    let mut last_size = Rect::default();
    while !app.quit {
        if let Some(net) = &mut network {
            submit(app, net);
        }
        if app.take_bell() {
            let _ = io::stdout().write_all(b"\x07");
            let _ = io::stdout().flush();
        }
        terminal.draw(|frame| {
            last_size = frame.area();
            ui::render(frame, app);
        })?;
        tokio::select! {
            event = events.next() => match event {
                Some(Ok(Event::Key(key))) => app.handle(key),
                Some(Ok(Event::Mouse(mouse))) => app.handle_mouse(mouse, last_size),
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
