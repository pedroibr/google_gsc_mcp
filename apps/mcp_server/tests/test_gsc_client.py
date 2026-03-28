from __future__ import annotations

import asyncio
import httpx

from app.core.gsc_client import GSCApiError, GSCClient


class FakeResponse:
    def __init__(self, *, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", "https://example.com")
            response = httpx.Response(self.status_code, request=request, json=self._payload)
            raise httpx.HTTPStatusError("boom", request=request, response=response)

    def json(self) -> dict:
        return self._payload


class FakeAsyncClient:
    def __init__(self, responses):
        self._responses = list(responses)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, *args, **kwargs):
        return self._responses.pop(0)

    async def request(self, *args, **kwargs):
        return self._responses.pop(0)


def test_gsc_client_refreshes_and_queries(settings, monkeypatch):
    client = GSCClient(settings)
    monkeypatch.setattr(client, "_get_access_token", lambda: asyncio.sleep(0, result="access"))
    monkeypatch.setattr(
        "app.core.gsc_client.httpx.AsyncClient",
        lambda *args, **kwargs: FakeAsyncClient(
            [FakeResponse(status_code=200, payload={"siteEntry": [{"siteUrl": "sc-domain:luis.com"}]})]
        ),
    )

    result = asyncio.run(client.list_sites())

    assert result["siteEntry"][0]["siteUrl"] == "sc-domain:luis.com"


def test_gsc_client_wraps_http_errors(settings, monkeypatch):
    client = GSCClient(settings)
    monkeypatch.setattr(client, "_get_access_token", lambda: asyncio.sleep(0, result="access"))
    monkeypatch.setattr(
        "app.core.gsc_client.httpx.AsyncClient",
        lambda *args, **kwargs: FakeAsyncClient(
            [FakeResponse(status_code=403, payload={"error": {"message": "forbidden"}})]
        ),
    )

    try:
        asyncio.run(client.list_sites())
    except GSCApiError as exc:
        assert exc.status_code == 403
        assert exc.error_type == "http_error"
    else:
        raise AssertionError("Expected GSCApiError")
