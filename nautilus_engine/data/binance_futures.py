"""
Public market data of Binance USDT-M perpetual futures. No API key is used.

Unlike the spot candles in `catalog`, these carry the share of volume bought by
market orders, and funding comes from Binance itself with its mark price.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

BASE_URL = "https://fapi.binance.com/fapi/v1"
# Perpetuals on stocks and metals are traded like those on coins
PERPETUAL_TYPES = frozenset({"PERPETUAL", "TRADIFI_PERPETUAL"})
QUOTE_ASSET = "USDT"
TRADING = "TRADING"

FUNDING_PAGE = 1000
CONNECTIONS = 8
DEFAULT_WEIGHT_LIMIT = 2400         # Request weight per minute and address, until Binance states its own
WEIGHT_MARGIN = 0.75                # Share of it to use. Other programs may run on the same address


class BinanceDataError(RuntimeError):
    """Binance did not deliver. Nothing should be traded on what is missing."""


@dataclass(frozen=True)
class Perpetual:
    symbol: str
    status: str
    listed: pd.Timestamp

    @property
    def is_trading(self) -> bool:
        return self.status == TRADING


class BinanceFuturesData:
    """Safe to call from up to `CONNECTIONS` threads. Waits rather than exceed the rate limit."""

    def __init__(self, base_url: str = BASE_URL, timeout: float = 15.0):
        self.base_url = base_url
        self.timeout = timeout
        self._weight_limit = DEFAULT_WEIGHT_LIMIT
        self._session = requests.Session()
        retry = Retry(total=3, backoff_factor=0.5, status_forcelist=(500, 502, 503, 504), raise_on_status=False)
        self._session.mount("https://", HTTPAdapter(pool_maxsize=CONNECTIONS, max_retries=retry))

    def perpetuals(self) -> Dict[str, Perpetual]:
        """Every USDT perpetual that Binance lists, closed ones included while it still names them."""
        info = self._get("exchangeInfo")
        for limit in info.get("rateLimits", []):
            if limit["rateLimitType"] == "REQUEST_WEIGHT" and limit["interval"] == "MINUTE":
                self._weight_limit = int(limit["limit"])
        return {
            row["symbol"]: Perpetual(row["symbol"], row["status"], _time(row["onboardDate"]))
            for row in info["symbols"]
            if row["contractType"] in PERPETUAL_TYPES and row["quoteAsset"] == QUOTE_ASSET
        }

    def daily_candles(self, symbol: str, days: int) -> pd.DataFrame:
        """
        The last `days` daily candles, today's unfinished one included.

        `volume` and `taker_buy` are in USDT. `taker_buy` is the part bought by market orders.
        """
        rows = self._get("klines", symbol=symbol, interval="1d", limit=days)
        return pd.DataFrame(
            {
                "close": [float(row[4]) for row in rows],
                "volume": [float(row[7]) for row in rows],
                "taker_buy": [float(row[10]) for row in rows],
            },
            index=pd.DatetimeIndex([_time(row[0]) for row in rows], tz="UTC"),
        )

    def funding(self, symbol: str, after: pd.Timestamp) -> pd.DataFrame:
        """
        Payments made later than `after`, oldest first.

        `rate` is the fraction of the position that longs pay shorts, and
        `mark_price` the price that values the position. NaN if Binance omits it.
        """
        rows: List[Dict[str, Any]] = []
        start = int(after.timestamp() * 1000) + 1
        while True:
            page = self._get("fundingRate", symbol=symbol, startTime=start, limit=FUNDING_PAGE)
            rows.extend(page)
            if len(page) < FUNDING_PAGE:
                break
            start = int(page[-1]["fundingTime"]) + 1
        return pd.DataFrame(
            {
                "rate": [float(row["fundingRate"]) for row in rows],
                "mark_price": [float(row.get("markPrice") or "nan") for row in rows],
            },
            index=pd.DatetimeIndex([_time(row["fundingTime"]) for row in rows], tz="UTC"),
            dtype=float,
        )

    def _get(self, path: str, **params: Any) -> Any:
        try:
            resp = self._session.get(f"{self.base_url}/{path}", params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise BinanceDataError(f"Binance futures did not answer {path} ({type(exc).__name__})") from None
        if resp.status_code == 451:
            raise BinanceDataError("Binance futures are not available from this computer's location (HTTP 451)")
        if resp.status_code in (418, 429):
            raise BinanceDataError("Binance asks for fewer requests. Wait a few minutes and run again")
        if not resp.ok:
            raise BinanceDataError(f"Binance futures answered {resp.status_code} on {path} {params.get('symbol', '')}".strip())
        self._respect_limit(resp.headers.get("X-MBX-USED-WEIGHT-1M"))
        return resp.json()

    def _respect_limit(self, used: Optional[str]) -> None:
        """Binance counts per clock minute, so wait for the next one when this one is nearly used up."""
        if used is not None and int(used) >= WEIGHT_MARGIN * self._weight_limit:
            time.sleep(61.0 - time.time() % 60.0)


def _time(milliseconds: int) -> pd.Timestamp:
    return pd.Timestamp(int(milliseconds), unit="ms", tz="UTC")
