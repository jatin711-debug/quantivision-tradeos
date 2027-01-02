"""Request bodies of the dashboard API."""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

Market = Literal["crypto", "stocks"]
AssetClass = Literal["crypto", "equities"]
Broker = Literal["alpaca", "binance"]
ExecutionMode = Literal["local", "alpaca_paper"]
ChartTimeframe = Literal["1m", "5m", "15m", "1h", "4h", "1d"]


class BacktestRequest(BaseModel):
    asset_class: AssetClass = "crypto"
    symbol: str = "BTCUSDT"
    timeframe: str = "15m"
    strategy: Literal["adaptive", "carry_trend", "ml_walkforward"] = "adaptive"
    capital: float = Field(default=100_000.0, gt=100.0)
    bars: int = Field(default=1500, ge=200, le=5000)
    days: int = Field(default=730, ge=30, le=2000)
    folds: int = Field(default=3, ge=2, le=6)
    use_maker_entries: bool = True
    allow_shorting: bool = True
    allow_synthetic: bool = False


class PortfolioBacktestRequest(BaseModel):
    asset_class: AssetClass = "equities"
    symbols: List[str] = Field(
        default_factory=lambda: ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AMD", "JPM", "V", "SPY", "QQQ"]
    )
    timeframe: str = "1d"
    capital: float = Field(default=100_000.0, gt=100.0)
    bars: int = Field(default=1000, ge=200, le=4000)
    days: int = Field(default=730, ge=90, le=2000)
    top_k_long: int = Field(default=3, ge=1, le=10)
    bottom_k_short: int = Field(default=2, ge=0, le=10)
    rebalance_every_bars: int = Field(default=21, ge=1, le=60)
    use_maker_rebalance: bool = False
    use_ml: bool = False
    walk_forward: bool = False
    ml_blend_weight: float = Field(default=0.45, ge=0.0, le=1.0)
    folds: int = Field(default=3, ge=2, le=5)
    allow_shorting: bool = False
    allow_synthetic: bool = False


class ForecastRequest(BaseModel):
    market: Market = "crypto"
    symbol: str = "BTCUSDT"
    timeframe: ChartTimeframe = "15m"
    days: int = Field(default=14, ge=1, le=365)
    horizon: int = Field(default=24, ge=4, le=64)
    model: Literal["chronos3", "timesfm", "ensemble"] = "chronos3"
    chronos_size: Optional[Literal["tiny", "mini", "small", "base", "large"]] = None
    timesfm_version: Literal["3.0"] = "3.0"
    context_note: str = Field(default="", max_length=400)
    allow_synthetic: bool = False


class LiveRebalanceRequest(BaseModel):
    """A dry run unless `dry_run` is false. Real orders never use simulated data."""

    broker: Broker = "alpaca"
    symbols: Optional[List[str]] = Field(default=None, min_length=2)     # None: the broker's default basket
    timeframe: str = "1d"
    top_k_long: int = Field(default=3, ge=1, le=10)
    bottom_k_short: int = Field(default=0, ge=0, le=10)
    allow_shorting: bool = False
    use_ml: bool = True
    dry_run: bool = True
    allow_synthetic: bool = False
    liquidate_unlisted: bool = False


class KillSwitchRequest(BaseModel):
    market: Literal["crypto", "stocks", "all"] = "crypto"
    action: Literal["trigger", "reset"] = "trigger"
    reason: str = "Manual Dashboard Kill Switch"


class ManualTradeRequest(BaseModel):
    market: Market = "crypto"
    symbol: str
    side: Literal["LONG", "SHORT"]
    execution_mode: ExecutionMode = "local"
    notional_usd: Optional[float] = Field(default=None, gt=1.0, le=50_000.0)
