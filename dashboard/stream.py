"""Incremental dashboard frames. The initial snapshot is also the recovery point."""
from __future__ import annotations

import asyncio
import json


class FeedCursor:
    """Per-connection baseline. Never share a client's candle cursor with another."""

    def __init__(self):
        self.previous = None

    def encode(self, payload: dict) -> dict:
        old, self.previous = self.previous, payload
        if old is None or old["market_type"] != payload["market_type"]:
            return payload
        delta = {**payload, "delta": True, "coins": {},
                 "removed_symbols": sorted(old["coins"].keys() - payload["coins"].keys())}
        for field in ("trades", "equity_curve", "decisions"):
            if payload[field] == old[field]:
                del delta[field]
                delta[f"keep_{field}"] = True
        for sym, quote in payload["coins"].items():
            previous = old["coins"].get(sym)
            if not previous or not previous["candles"] or not quote["candles"]:
                if quote != previous:
                    delta["coins"][sym] = quote
                continue
            # Bars are chronological and immutable once closed. A single
            # broadcast can include both a final close and a new partial.
            anchor = previous["candles"][-1]
            bars = quote["candles"]
            i = len(bars) - 1
            while i >= 0 and bars[i]["timestamp"] > anchor["timestamp"]:
                i -= 1
            if i < 0 or bars[i]["timestamp"] != anchor["timestamp"] or previous["stream_id"] != quote["stream_id"]:
                delta["coins"][sym] = quote
                continue
            if bars[i] == anchor:
                i += 1
            if i == len(bars) and all(quote[k] == v for k, v in previous.items() if k != "candles"):
                continue
            delta["coins"][sym] = {**quote, "candles": bars[i:], "candles_delta": True}
        return delta


class FeedClient:
    """Serialize broadcasts and direct replies to prevent interleaving deltas."""

    def __init__(self, websocket):
        self.socket = websocket
        self.cursor = FeedCursor() if websocket.query_params.get("stream") == "delta" else None
        self.lock = asyncio.Lock()

    async def send(self, build_payload):
        async with self.lock:
            payload = build_payload()
            if self.cursor is not None:
                payload = self.cursor.encode(payload)
            await asyncio.wait_for(
                self.socket.send_text(json.dumps(payload, separators=(",", ":"), allow_nan=False)),
                timeout=4,
            )
