"""Helpers shared by the test modules."""
from urllib.parse import urljoin

from fastapi.testclient import TestClient


class LocalClient(TestClient):
    """
    A browser or terminal connecting from `address` to `host`.

    The defaults describe this computer, which the API accepts without a token.
    """

    def __init__(self, app, *, address="127.0.0.1", host="127.0.0.1:8000", headers=None):
        super().__init__(app, base_url=f"http://{host}", client=(address, 50_000), headers=headers or {})
        self._feed_url = f"ws://{host}"

    def websocket_connect(self, url, subprotocols=None, **kwargs):
        # Starlette always dials ws://testserver unless the URL is absolute
        return super().websocket_connect(urljoin(self._feed_url, url), subprotocols, **kwargs)


def local_client(app, **options) -> LocalClient:
    return LocalClient(app, **options)
