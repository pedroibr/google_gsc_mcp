from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from typing import Any
from urllib.parse import quote

import httpx

from app.config import Settings


@dataclass(slots=True)
class OAuthToken:
    access_token: str
    expires_at: datetime


@dataclass(slots=True)
class GSCCredentials:
    client_id: str
    client_secret: str
    refresh_token: str


class GSCApiError(RuntimeError):
    def __init__(
        self,
        *,
        operation: str,
        method: str,
        url: str,
        message: str,
        error_type: str,
        status_code: int | None = None,
        response_body: str | None = None,
    ) -> None:
        super().__init__(message)
        self.operation = operation
        self.method = method
        self.url = url
        self.message = message
        self.error_type = error_type
        self.status_code = status_code
        self.response_body = response_body

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "error_type": self.error_type,
            "operation": self.operation,
            "method": self.method,
            "url": self.url,
            "message": self.message,
            "status_code": self.status_code,
        }
        if self.response_body:
            payload["response_body"] = self.response_body
        return payload


class GSCClient:
    WEBMASTERS_BASE_URL = "https://www.googleapis.com/webmasters/v3"
    SEARCH_CONSOLE_BASE_URL = "https://searchconsole.googleapis.com/v1"
    TOKEN_URL = "https://oauth2.googleapis.com/token"

    def __init__(self, settings: Settings, credentials: GSCCredentials | None = None):
        self._settings = settings
        self._credentials = credentials
        self._token: OAuthToken | None = None

    async def list_sites(self) -> dict[str, Any]:
        return await self._request_json(
            "GET",
            f"{self.WEBMASTERS_BASE_URL}/sites",
            operation="list_sites",
        )

    async def get_site(self, site_url: str) -> dict[str, Any]:
        encoded = quote(site_url, safe="")
        return await self._request_json(
            "GET",
            f"{self.WEBMASTERS_BASE_URL}/sites/{encoded}",
            operation="get_site",
        )

    async def query_search_analytics(self, site_url: str, request: dict[str, Any]) -> dict[str, Any]:
        encoded = quote(site_url, safe="")
        return await self._request_json(
            "POST",
            f"{self.WEBMASTERS_BASE_URL}/sites/{encoded}/searchAnalytics/query",
            operation="query_search_analytics",
            json_body=request,
        )

    async def inspect_url(
        self,
        *,
        site_url: str,
        inspection_url: str,
        language_code: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "siteUrl": site_url,
            "inspectionUrl": inspection_url,
        }
        if language_code:
            body["languageCode"] = language_code
        return await self._request_json(
            "POST",
            f"{self.SEARCH_CONSOLE_BASE_URL}/urlInspection/index:inspect",
            operation="inspect_url",
            json_body=body,
        )

    async def list_sitemaps(self, site_url: str, *, sitemap_index: str | None = None) -> dict[str, Any]:
        encoded = quote(site_url, safe="")
        url = f"{self.WEBMASTERS_BASE_URL}/sites/{encoded}/sitemaps"
        if sitemap_index:
            url = f"{url}?sitemapIndex={quote(sitemap_index, safe='')}"
        return await self._request_json(
            "GET",
            url,
            operation="list_sitemaps",
        )

    async def _request_json(
        self,
        method: str,
        url: str,
        *,
        operation: str,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "authorization": f"Bearer {await self._get_access_token()}",
            "accept": "application/json",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                response = await client.request(method, url, headers=headers, json=json_body)
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as exc:
                raise self._build_http_error(exc.response, method=method, url=url, operation=operation) from exc
            except httpx.TimeoutException as exc:
                raise GSCApiError(
                    operation=operation,
                    method=method,
                    url=url,
                    message=f"Google Search Console request timed out during {operation}",
                    error_type="timeout",
                ) from exc
            except httpx.HTTPError as exc:
                raise GSCApiError(
                    operation=operation,
                    method=method,
                    url=url,
                    message=f"Google Search Console request failed during {operation}: {exc.__class__.__name__}",
                    error_type="network_error",
                ) from exc
            except ValueError as exc:
                raise GSCApiError(
                    operation=operation,
                    method=method,
                    url=url,
                    message=f"Google Search Console returned invalid JSON during {operation}",
                    error_type="invalid_response",
                ) from exc

    async def _get_access_token(self) -> str:
        if self._token is not None and self._token.expires_at > datetime.now(timezone.utc) + timedelta(minutes=1):
            return self._token.access_token

        credentials = self._credentials or GSCCredentials(
            client_id=self._settings.google_oauth_client_id,
            client_secret=self._settings.google_oauth_client_secret,
            refresh_token=self._settings.google_oauth_refresh_token,
        )
        required = (credentials.client_id, credentials.client_secret, credentials.refresh_token)
        if any(not item.strip() for item in required):
            raise GSCApiError(
                operation="refresh_access_token",
                method="POST",
                url=self.TOKEN_URL,
                message="Missing Google OAuth credentials",
                error_type="configuration_error",
            )

        payload = {
            "client_id": credentials.client_id,
            "client_secret": credentials.client_secret,
            "refresh_token": credentials.refresh_token,
            "grant_type": "refresh_token",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                response = await client.post(self.TOKEN_URL, data=payload)
                response.raise_for_status()
                data = response.json()
            except httpx.HTTPStatusError as exc:
                raise self._build_http_error(
                    exc.response,
                    method="POST",
                    url=self.TOKEN_URL,
                    operation="refresh_access_token",
                ) from exc
            except httpx.HTTPError as exc:
                raise GSCApiError(
                    operation="refresh_access_token",
                    method="POST",
                    url=self.TOKEN_URL,
                    message=f"Failed to refresh Google OAuth token: {exc.__class__.__name__}",
                    error_type="network_error",
                ) from exc

        access_token = str(data.get("access_token", "")).strip()
        expires_in = int(data.get("expires_in", 3600))
        if not access_token:
            raise GSCApiError(
                operation="refresh_access_token",
                method="POST",
                url=self.TOKEN_URL,
                message="Google OAuth token refresh succeeded without returning access_token",
                error_type="invalid_response",
                response_body=json.dumps(data),
            )
        self._token = OAuthToken(
            access_token=access_token,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=expires_in),
        )
        return access_token

    def _build_http_error(
        self,
        response: httpx.Response,
        *,
        method: str,
        url: str,
        operation: str,
    ) -> GSCApiError:
        try:
            payload = response.json()
            response_body = json.dumps(payload)
            message = payload.get("error", {}).get("message")
            if not message and isinstance(payload.get("error"), str):
                message = payload["error"]
        except ValueError:
            payload = None
            response_body = response.text or None
            message = None

        return GSCApiError(
            operation=operation,
            method=method,
            url=url,
            message=message or f"Google Search Console request failed during {operation}",
            error_type="http_error",
            status_code=response.status_code,
            response_body=response_body,
        )
