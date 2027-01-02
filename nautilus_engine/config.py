"""
Unified Configuration for the NautilusTrader Hybrid Engine.

Centralizes market profiles (Crypto & US Equities), institutional risk guardrails,
execution cost assumptions, and data/model storage paths.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv()


class AssetClassType(str, Enum):
    CRYPTO = "crypto"
    EQUITIES = "equities"


class TradingMode(str, Enum):
    BACKTEST = "backtest"
    PAPER = "paper"
    TESTNET = "testnet"
    LIVE = "live"


@dataclass(frozen=True)
class RiskGuardrailConfig:
    """Hard pre-trade and portfolio-level risk guardrails."""

    max_daily_loss_pct: float = 0.03          # Halt new entries if daily loss >= 3%
    max_drawdown_pct: float = 0.10            # Kill-switch flatten if peak-to-trough DD >= 10%
    max_position_notional_pct: float = 0.20   # Max 20% equity per single position
    max_total_exposure_pct: float = 1.00      # Max 100% gross exposure (no hidden 4x leverage)
    target_annual_vol: float = 0.18           # Volatility targeting for position sizing
    risk_per_trade_pct: float = 0.01          # 1% equity risked to initial stop loss
    max_orders_per_minute: int = 10           # Anti-runaway throttle
    cooldown_bars_after_loss: int = 3         # Mandatory cooldown bars after stopped-out trade
    max_consecutive_losses: int = 4           # Pause strategy after N consecutive losses
    min_reward_to_cost_ratio: float = 2.5     # Expected TP gain must exceed >= 2.5x round-trip cost

    @classmethod
    def from_env(cls) -> "RiskGuardrailConfig":
        """Limits from the environment (.env), falling back to the defaults above."""
        return cls(
            max_daily_loss_pct=float(os.getenv("MAX_DAILY_LOSS_PCT", cls.max_daily_loss_pct)),
            max_drawdown_pct=float(os.getenv("MAX_DRAWDOWN_PCT", cls.max_drawdown_pct)),
            max_position_notional_pct=float(os.getenv("MAX_POSITION_NOTIONAL_PCT", cls.max_position_notional_pct)),
            max_total_exposure_pct=float(os.getenv("MAX_TOTAL_EXPOSURE_PCT", cls.max_total_exposure_pct)),
            max_orders_per_minute=int(os.getenv("MAX_ORDERS_PER_MINUTE", cls.max_orders_per_minute)),
        )


@dataclass(frozen=True)
class ExecutionCostProfile:
    """Realistic venue fee, spread, and latency model parameters."""

    maker_fee: float
    taker_fee: float
    half_spread_bps: float
    slippage_prob: float = 0.35
    fill_limit_prob: float = 0.75
    base_latency_nanos: int = 25_000_000      # 25 ms one-way retail network latency
    insert_latency_nanos: int = 5_000_000     # 5 ms matching engine insert
    cancel_latency_nanos: int = 5_000_000     # 5 ms cancel

    @property
    def order_arrival_nanos(self) -> int:
        """Delay between submitting an order and the venue acting on it."""
        return self.base_latency_nanos + self.insert_latency_nanos


# Institutional realistic defaults per asset class
CRYPTO_SPOT_COSTS = ExecutionCostProfile(
    maker_fee=0.0010,      # 10 bps Binance regular spot maker (VIP0)
    taker_fee=0.0010,      # 10 bps Binance regular spot taker
    half_spread_bps=1.5,   # ~3 bps full spread on liquid majors
    base_latency_nanos=30_000_000,
)

CRYPTO_FUTURES_COSTS = ExecutionCostProfile(
    maker_fee=0.0002,      # 2 bps Binance USDT-M maker
    taker_fee=0.0005,      # 5 bps Binance USDT-M taker
    half_spread_bps=1.0,
    base_latency_nanos=25_000_000,
)

US_EQUITIES_COSTS = ExecutionCostProfile(
    maker_fee=0.0000,      # Commission-free Alpaca/IBKR retail tier
    taker_fee=0.00005,     # ~0.5 bps effective SEC/TAF + routing cost
    half_spread_bps=2.0,   # ~4 bps full spread for liquid US large caps
    base_latency_nanos=35_000_000,
)


@dataclass
class BacktestSettings:
    """Settings for deterministic NautilusTrader backtests."""

    initial_capital: float = 100_000.0
    asset_class: AssetClassType = AssetClassType.CRYPTO
    bar_timeframe: str = "15m"                # e.g. '1m', '5m', '15m', '1h', '1d'
    use_futures_fees: bool = True             # Crypto perps/futures have 5x lower fees than spot
    allow_shorting: bool = True
    use_maker_entries: bool = False           # Market/IOC by default for conservative backtest fills
    cost_profile: Optional[ExecutionCostProfile] = None
    trials: int = 1                           # Variants tried so far. Raises the bar for the Sharpe ratio
    # Backtests obey the same configured limits as paper and live trading.
    risk: RiskGuardrailConfig = field(default_factory=lambda: get_settings().risk)

    def trades_perpetuals(self, asset_class: Optional[AssetClassType] = None) -> bool:
        """Perpetual futures pay or receive funding. Spot and equities do not."""
        return (asset_class or self.asset_class) == AssetClassType.CRYPTO and self.use_futures_fees

    def resolved_cost_profile(self, asset_class: Optional[AssetClassType] = None) -> ExecutionCostProfile:
        if self.cost_profile is not None:
            return self.cost_profile
        if (asset_class or self.asset_class) == AssetClassType.EQUITIES:
            return US_EQUITIES_COSTS
        return CRYPTO_FUTURES_COSTS if self.use_futures_fees else CRYPTO_SPOT_COSTS


@dataclass
class EngineSettings:
    """Top-level environment & runtime configuration."""

    trading_mode: TradingMode = field(
        default_factory=lambda: TradingMode(os.getenv("TRADING_MODE", "paper").lower())
    )
    catalog_path: Path = field(
        default_factory=lambda: Path(os.getenv("DATA_CATALOG_PATH", "./data_catalog"))
    )
    model_store_path: Path = field(
        default_factory=lambda: Path(os.getenv("MODEL_STORE_PATH", "./models/saved"))
    )
    database_path: Path = field(
        default_factory=lambda: Path(os.getenv("DATABASE_PATH", "./nautilus_trading.db"))
    )
    # Equity peaks and daily baselines of live broker accounts
    live_state_path: Path = field(
        default_factory=lambda: Path(os.getenv("LIVE_STATE_PATH", "./live_risk_state.json"))
    )
    # Cash, positions and daily results of the crypto pair's paper account
    paper_pair_path: Path = field(
        default_factory=lambda: Path(os.getenv("PAPER_PAIR_PATH", "./paper_pair_account.json"))
    )

    # Dashboard API access, see dashboard/security.py
    dashboard_api_token: str = field(default_factory=lambda: os.getenv("DASHBOARD_API_TOKEN", "").strip())
    dashboard_allowed_origins: str = field(
        default_factory=lambda: os.getenv("DASHBOARD_ALLOWED_ORIGINS", "")
    )
    dashboard_host: str = field(default_factory=lambda: os.getenv("HOST", "") or "127.0.0.1")
    dashboard_port: int = field(default_factory=lambda: int(os.getenv("PORT", "") or 8000))

    # Venue API credentials (optional for paper / public data)
    binance_api_key: str = field(default_factory=lambda: os.getenv("BINANCE_API_KEY", ""))
    binance_api_secret: str = field(default_factory=lambda: os.getenv("BINANCE_API_SECRET", ""))
    binance_testnet: bool = field(
        default_factory=lambda: os.getenv("BINANCE_TESTNET", "true").lower() == "true"
    )
    alpaca_api_key: str = field(
        default_factory=lambda: (
            os.getenv("ALPACA_RAW_KEY")
            or os.getenv("ALPACA_PAPER_KEY_ID")
            or os.getenv("ALPACA_API_KEY", "")
        )
    )
    alpaca_api_secret: str = field(
        default_factory=lambda: (
            os.getenv("ALPACA_RAW_SECRET")
            or os.getenv("ALPACA_PAPER_SECRET_KEY")
            or os.getenv("ALPACA_API_SECRET", "")
        )
    )
    alpaca_paper: bool = field(
        default_factory=lambda: os.getenv("ALPACA_PAPER", "true").lower() == "true"
    )
    alpaca_data_feed: str = field(default_factory=lambda: os.getenv("ALPACA_DATA_FEED", "iex"))
    finnhub_api_key: str = field(default_factory=lambda: os.getenv("FINNHUB_API_KEY", ""))

    default_crypto_symbols: List[str] = field(
        default_factory=lambda: ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    )
    default_equity_symbols: List[str] = field(
        default_factory=lambda: ["AAPL", "NVDA", "MSFT", "SPY", "TSLA"]
    )

    risk: RiskGuardrailConfig = field(default_factory=RiskGuardrailConfig.from_env)

    def require_live_mode(self, venue: str) -> None:
        """Real-money venues need an explicit TRADING_MODE=live on top of their own flag."""
        if self.trading_mode is not TradingMode.LIVE:
            raise PermissionError(
                f"{venue} is a real-money venue. Set TRADING_MODE=live to allow it "
                f"(currently '{self.trading_mode.value}')."
            )

    def ensure_dirs(self) -> None:
        self.catalog_path.mkdir(parents=True, exist_ok=True)
        self.model_store_path.mkdir(parents=True, exist_ok=True)


_SETTINGS_SINGLETON: Optional[EngineSettings] = None


def get_settings() -> EngineSettings:
    global _SETTINGS_SINGLETON
    if _SETTINGS_SINGLETON is None:
        _SETTINGS_SINGLETON = EngineSettings()
        _SETTINGS_SINGLETON.ensure_dirs()
    return _SETTINGS_SINGLETON
