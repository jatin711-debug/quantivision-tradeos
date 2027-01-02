"""
Access control for the HTTP API and the WebSocket feeds.

The API can close positions and send broker orders, so who may call it matters
even on a laptop: any web page open in the browser can reach localhost.

- Browser requests must come from an allowed origin or from the dashboard itself.
- With a token configured, every API call and feed must present it.
- Without one, only this computer may connect, and only under a loopback host
  name. Checking the name stops DNS rebinding, where a hostile site points its
  own domain at 127.0.0.1.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import ipaddress
import logging
from typing import Collection, Optional
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

# Vite's development and preview servers
DEVELOPMENT_ORIGINS = frozenset(
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 4173)
)
# Everything else the app serves is the static dashboard, which holds no data
PROTECTED_PREFIXES = ("/api", "/ws", "/docs", "/redoc", "/openapi.json")

# Browsers cannot set headers on a WebSocket, so they send the token as a subprotocol
FEED_PROTOCOL = "quantivision"
TOKEN_PROTOCOL_PREFIX = "token."


class AccessControl:
    """ASGI middleware applying the rules above."""

    def __init__(self, app: ASGIApp, token: str = "", allowed_origins: Collection[str] = ()):
        self.app = app
        self.token = token
        self.allowed_origins = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            refusal = self._refusal(scope)
            if refusal is not None:
                logger.warning("Refused %s from %s: %s", scope["path"], scope.get("client"), refusal[1])
                await self._refuse(scope, receive, send, *refusal)
                return
        await self.app(scope, receive, send)

    def _refusal(self, scope: Scope) -> Optional[tuple]:
        """(status, reason) when the request must not go through."""
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        origin = headers.get("origin")
        if origin and origin not in self.allowed_origins and urlsplit(origin).netloc != host:
            return 403, "This origin is not allowed. Add it to DASHBOARD_ALLOWED_ORIGINS"
        if self.token:
            protected = scope["type"] == "websocket" or scope["path"].startswith(PROTECTED_PREFIXES)
            if protected and not self._has_token(scope, headers):
                return 401, "Missing or wrong API token"
            return None
        if not (_is_loopback_client(scope) and _is_loopback_host(host)):
            return 403, "Only this computer can connect. Set DASHBOARD_API_TOKEN to allow others"
        return None

    def _has_token(self, scope: Scope, headers: Headers) -> bool:
        scheme, _, credential = headers.get("authorization", "").partition(" ")
        offered = credential.strip() if scheme.lower() == "bearer" else ""
        if not offered and scope["type"] == "websocket":
            offered = _token_from_protocols(scope.get("subprotocols", []))
        return hmac.compare_digest(offered.encode(), self.token.encode())

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send, status: int, reason: str) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008, "reason": reason})
        else:
            await JSONResponse({"detail": reason}, status_code=status)(scope, receive, send)


def parse_origins(value: str) -> frozenset:
    """Origins from a comma-separated setting, plus the development servers."""
    return DEVELOPMENT_ORIGINS | {o.strip().rstrip("/") for o in value.split(",") if o.strip()}


def _token_from_protocols(protocols: Collection[str]) -> str:
    for protocol in protocols:
        if protocol.startswith(TOKEN_PROTOCOL_PREFIX):
            encoded = protocol[len(TOKEN_PROTOCOL_PREFIX):]
            try:
                return base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
            except (binascii.Error, UnicodeDecodeError):
                return ""
    return ""


def _is_loopback_client(scope: Scope) -> bool:
    client = scope.get("client")
    return bool(client) and _is_loopback_address(client[0])


def _is_loopback_host(host: str) -> bool:
    name = urlsplit(f"//{host}").hostname or ""
    return name == "localhost" or _is_loopback_address(name)


def _is_loopback_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return (mapped or address).is_loopback
