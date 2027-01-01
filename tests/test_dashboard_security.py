"""Who may call the dashboard API."""
from __future__ import annotations

import base64

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from helpers import local_client
from starlette.websockets import WebSocketDisconnect

from dashboard.security import PROTECTED_PREFIXES, AccessControl, parse_origins

TOKEN = "correct horse battery staple"
BEARER = {"Authorization": f"Bearer {TOKEN}"}


def make_app(token="", origins=""):
    app = FastAPI()
    allowed = parse_origins(origins)
    app.add_middleware(AccessControl, token=token, allowed_origins=allowed)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(allowed),
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization"],
    )

    @app.post("/api/order")
    def order():
        return {"ok": True}

    @app.get("/")
    def page():
        return "dashboard"

    @app.websocket("/ws/crypto")
    async def feed(ws: WebSocket):
        offered = ws.scope["subprotocols"]
        await ws.accept(subprotocol="quantivision" if "quantivision" in offered else None)
        await ws.send_json({"ok": True})

    return app


def feed_opens(client, **kwargs) -> bool:
    try:
        with client.websocket_connect("/ws/crypto", **kwargs) as ws:
            return ws.receive_json() == {"ok": True}
    except WebSocketDisconnect as exc:
        assert exc.code == 1008
        return False


@pytest.mark.parametrize(
    "address, host, allowed",
    [
        ("127.0.0.1", "localhost:8000", True),
        ("::1", "[::1]:8000", True),
        ("::ffff:127.0.0.1", "127.0.0.1:8000", True),
        ("192.168.1.20", "192.168.1.5:8000", False),      # Another machine on the network
        ("127.0.0.1", "attacker.example:8000", False),    # DNS rebinding
        ("127.0.0.1", "localhost.attacker.example", False),
    ],
)
def test_without_a_token_only_this_computer_connects(address, host, allowed):
    client = local_client(make_app(), address=address, host=host)
    assert client.post("/api/order").status_code == (200 if allowed else 403)
    assert feed_opens(client) is allowed


@pytest.mark.parametrize(
    "origin, allowed",
    [
        (None, True),                                # Terminal and scripts
        ("http://127.0.0.1:8000", True),             # Dashboard served by the API
        ("http://localhost:5173", True),             # Vite
        ("https://desk.example", True),              # Configured
        ("http://localhost:9999", False),
        ("https://attacker.example", False),
        ("null", False),
    ],
)
def test_browser_pages_need_an_allowed_origin(origin, allowed):
    headers = {"Origin": origin} if origin else {}
    client = local_client(make_app(origins="https://desk.example/"), headers=headers)
    assert client.post("/api/order").status_code == (200 if allowed else 403)
    assert feed_opens(client) is allowed


def test_a_token_opens_the_api_to_other_machines_and_locks_it_for_everyone_else():
    app = make_app(token=TOKEN)
    remote = {"address": "192.168.1.20", "host": "desk.lan:8000"}
    assert local_client(app, headers=BEARER, **remote).post("/api/order").status_code == 200
    for client in (local_client(app), local_client(app, **remote),
                   local_client(app, headers={"Authorization": "Bearer wrong"}),
                   local_client(app, headers={"Authorization": f"Basic {TOKEN}"})):
        assert client.post("/api/order").status_code == 401
        assert not feed_opens(client)
        assert client.get("/").status_code == 200       # The page itself holds no data


def test_feed_token_by_header_or_subprotocol():
    client = local_client(make_app(token=TOKEN))
    encoded = base64.urlsafe_b64encode(TOKEN.encode()).decode().rstrip("=")
    assert feed_opens(client, headers=dict(BEARER))
    assert feed_opens(client, subprotocols=["quantivision", f"token.{encoded}"])
    for protocols in (["quantivision"], ["quantivision", "token.%%%"], ["quantivision", "token.AAAA"]):
        assert not feed_opens(client, subprotocols=protocols)


def test_a_token_does_not_excuse_a_foreign_origin():
    client = local_client(make_app(token=TOKEN), headers={**BEARER, "Origin": "https://attacker.example"})
    assert client.post("/api/order").status_code == 403


def test_preflight_passes_without_a_token_and_refusals_are_readable_by_the_page():
    client = local_client(make_app(token=TOKEN), headers={"Origin": "http://localhost:5173"})
    preflight = client.options("/api/order", headers={
        "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization"})
    assert preflight.status_code == 200
    refused = client.post("/api/order")
    assert refused.status_code == 401
    assert refused.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_every_endpoint_of_the_real_app_is_protected():
    """Feeds are always protected. HTTP endpoints are by prefix, so each one must have it."""
    from dashboard.nautilus_server import app

    paths = list(app.openapi()["paths"])
    assert "/api/live/emergency-flatten" in paths
    assert [path for path in paths if not path.startswith(PROTECTED_PREFIXES)] == []


def test_the_real_app_refuses_foreign_pages_and_serves_the_dashboard():
    from dashboard.nautilus_server import FRONTEND_BUILD, app

    hostile = local_client(app, headers={"Origin": "https://attacker.example"})
    assert hostile.post("/api/live/emergency-flatten").status_code == 403
    assert hostile.post("/api/kill-switch", json={"action": "trigger"}).status_code == 403
    if FRONTEND_BUILD.is_dir():
        assert "<div id=\"root\">" in local_client(app).get("/").text
