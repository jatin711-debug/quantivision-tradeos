"""
A paper account for perpetual futures: real prices and funding, simulated fills.

Orders fill at Binance's current bid or ask and pay the taker fee. Positions
pay or collect every funding payment that Binance settles while they are open.
The account lives in one JSON file. It has no API key and no way to send an
order, so it cannot touch real money.

Fills are somewhat kinder than reality: size beyond the best quote is free.
"""

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Collection, Dict, List, Optional

import pandas as pd

from nautilus_engine.backtest.metrics import performance_stats
from nautilus_engine.config import CRYPTO_FUTURES_COSTS, AssetClassType
from nautilus_engine.data.binance_futures import BinanceFuturesData
from nautilus_engine.live.binance_executor import BinanceTestnetClient
from nautilus_engine.live.broker import BrokerError, Holding, OrderIntent, Quote, SymbolRules

DAYS_PER_YEAR = 365.0
MIN_DAYS_FOR_SHARPE = 90            # Anything shorter says next to nothing


def public_binance_futures() -> BinanceTestnetClient:
    """Quotes and order filters of the real exchange. Without keys it can read public data only."""
    return BinanceTestnetClient(api_key="", api_secret="", testnet=False)


class PaperPerpsAccount:
    """Implements `broker.BrokerClient` on a local file."""

    broker = "paper"
    mode = "binance-perpetuals"
    asset_class = AssetClassType.CRYPTO
    supports_shorting = True
    supports_reversal = True
    is_configured = True
    is_real_money = False

    def __init__(
        self,
        path: Path,
        starting_capital: float = 100_000.0,
        data: Optional[BinanceFuturesData] = None,
        venue: Optional[BinanceTestnetClient] = None,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self.path = Path(path)
        self.data = data or BinanceFuturesData()
        self.venue = venue or public_binance_futures()
        self.now = clock
        self._quotes: Dict[str, Quote] = {}
        self._state = self._load() if self.exists else self._new(starting_capital)

    @property
    def exists(self) -> bool:
        return self.path.exists()

    # ------------------------------------------------------------------
    # Account state
    # ------------------------------------------------------------------

    def get_account(self) -> Dict[str, Any]:
        """Bring the account up to date with the market, then report it."""
        self._settle()
        return {
            "connected": True,
            "mode": "paper",
            "venue": "binance_futures",
            "equity": round(self.equity, 2),
            "funding": round(self._state["funding"], 2),
            "fees": round(self._state["fees"], 2),
        }

    @property
    def equity(self) -> float:
        return self._state["cash"] + sum(h.qty * h.price for h in self.holdings().values())

    def holdings(self) -> Dict[str, Holding]:
        return {
            symbol: Holding(symbol, position["qty"], position["price"])
            for symbol, position in self._state["positions"].items()
        }

    def record_day(self) -> None:
        """Add today's equity to the history. The first record of a day stands, to keep them a day apart."""
        history = self._state["history"]
        now = self.now()
        if not history or history[-1]["time"][:10] != f"{now:%Y-%m-%d}":
            history.append({"time": now.isoformat(), "equity": round(self.equity, 2)})
            self._save()

    def report(self) -> Dict[str, Any]:
        """Results since the account was opened, and what it holds."""
        state, equity = self._state, self.equity
        days = len(state["history"])
        stats = performance_stats(
            [*(day["equity"] for day in state["history"]), equity], state["starting_capital"], DAYS_PER_YEAR,
        )
        return {
            "opened": state["opened"],
            "days_recorded": days,
            "starting_capital": state["starting_capital"],
            "equity": round(equity, 2),
            "return_pct": stats.total_return_pct,
            "worst_loss_pct": stats.max_drawdown_pct,
            "sharpe_ratio": stats.sharpe_ratio if days >= MIN_DAYS_FOR_SHARPE else None,
            "funding": round(state["funding"], 2),
            "fees": round(state["fees"], 2),
            "traded": round(state["traded"], 2),
            "positions": {symbol: round(h.qty * h.price / equity, 4) for symbol, h in self.holdings().items()},
        }

    # ------------------------------------------------------------------
    # Market access
    # ------------------------------------------------------------------

    def quotes(self, symbols: List[str]) -> Dict[str, Quote]:
        self._quotes = self.venue.quotes(symbols)
        return self._quotes

    def symbol_rules(self, symbols: List[str]) -> Dict[str, SymbolRules]:
        return self.venue.symbol_rules(symbols)

    def offline_symbol_rules(self, symbols: List[str]) -> Dict[str, SymbolRules]:
        return self.venue.offline_symbol_rules(symbols)

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    def cancel_open_orders(self, symbols: Collection[str]) -> None:
        """Every order fills at once, so none is ever open."""

    def place(self, order: OrderIntent) -> str:
        """Fill at the latest quote. Limit orders are refused: whether they fill cannot be known."""
        if order.limit_price is not None:
            raise BrokerError("The paper account fills market orders only")
        quote = self._quotes.get(order.symbol)
        if quote is None:
            raise BrokerError(f"No quote for {order.symbol}")
        buying = order.side == "buy"
        self._fill(order.symbol, float(order.qty) * (1 if buying else -1), quote.ask if buying else quote.bid)
        self._save()
        return f"paper-{self._state['orders']}"

    def _fill(self, symbol: str, qty: float, price: float, fee_rate: float = CRYPTO_FUTURES_COSTS.taker_fee) -> None:
        state = self._state
        value, fee = abs(qty) * price, abs(qty) * price * fee_rate
        state["cash"] -= qty * price + fee
        state["fees"] += fee
        state["traded"] += value
        state["orders"] += 1

        position = state["positions"].setdefault(symbol, {"qty": 0.0, "funded_until": self.now().isoformat()})
        # Ten decimals are finer than any lot size, and hide the noise of adding floats
        position["qty"] = round(position["qty"] + qty, 10)
        position["price"] = price
        if position["qty"] == 0.0:
            del state["positions"][symbol]

    def _settle(self) -> None:
        """
        Funding since the last run, new prices, and markets that have closed.

        Everything is fetched before anything changes, so that a failed request
        leaves the account as it was.
        """
        positions = self._state["positions"]
        if not positions:
            return
        listed = self.data.perpetuals()
        closed = [s for s in positions if s not in listed or not listed[s].is_trading]
        payments = {s: self.data.funding(s, pd.Timestamp(p["funded_until"])) for s, p in positions.items()}
        quotes = self.venue.quotes([s for s in positions if s not in closed])
        # Binance settles a closing market at its last price
        final_prices = {s: float(self.data.daily_candles(s, 1)["close"].iloc[-1]) for s in closed}

        for symbol, paid in payments.items():
            position = positions[symbol]
            if len(paid):
                marks = paid["mark_price"].fillna(position["price"])
                received = -position["qty"] * float((marks * paid["rate"]).sum())
                self._state["cash"] += received
                self._state["funding"] += received
                position["funded_until"] = paid.index[-1].isoformat()
        for symbol, quote in quotes.items():
            positions[symbol]["price"] = quote.mid
        for symbol, price in final_prices.items():
            self._fill(symbol, -positions[symbol]["qty"], price, fee_rate=0.0)
        self._save()

    # ------------------------------------------------------------------
    # File
    # ------------------------------------------------------------------

    def _new(self, starting_capital: float) -> Dict[str, Any]:
        if not (math.isfinite(starting_capital) and starting_capital > 0):
            raise ValueError("The starting capital must be above zero")
        return {
            "opened": self.now().isoformat(),
            "starting_capital": starting_capital,
            "cash": starting_capital,
            "fees": 0.0,
            "funding": 0.0,
            "traded": 0.0,
            "orders": 0,
            "positions": {},
            "history": [],
        }

    def _load(self) -> Dict[str, Any]:
        try:
            state = json.loads(self.path.read_text())
            missing = self._new(1.0).keys() - state.keys()
        except (ValueError, AttributeError) as exc:
            raise BrokerError(f"Cannot read the paper account {self.path}: {exc}") from exc
        if missing:
            raise BrokerError(f"Cannot read the paper account {self.path}: no {', '.join(sorted(missing))}")
        return state

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(self._state, indent=2))
        os.replace(temporary, self.path)
