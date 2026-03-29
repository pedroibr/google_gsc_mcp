from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_mcp_server


def _build_client(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("WORKER_SHARED_SECRET_SALT", "salt")
    monkeypatch.setenv("ADMIN_API_SHARED_SECRET", "super-secret")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("GOOGLE_OAUTH_REFRESH_TOKEN", "refresh-token")
    get_settings.cache_clear()
    app, _ = create_mcp_server()
    return TestClient(app)


def test_upsert_and_show_tenant(tmp_path: Path, monkeypatch) -> None:
    client = _build_client(tmp_path, monkeypatch)
    response = client.post(
        "/api/v1/client-tenants/upsert",
        headers={"Authorization": "Bearer super-secret"},
        json={
            "tenant_id": "tenant_luis",
            "tenant_slug": "luis",
            "tenant_name": "Luis SEO",
            "worker_key_id": "worker-client-luis",
            "worker_secret": "worker-secret",
            "allowed_site_urls": ["sc-domain:luis.com", "https://www.luis.com/"],
            "default_site_url": "sc-domain:luis.com",
            "default_country_codes": ["prt", " bra ", "PRT"],
        },
    )

    assert response.status_code == 200
    assert response.json()["default_site_url"] == "sc-domain:luis.com"
    assert response.json()["default_country_codes"] == ["BRA", "PRT"]

    detail = client.get(
        "/api/v1/tenants/tenant_luis",
        headers={"Authorization": "Bearer super-secret"},
    )
    assert detail.status_code == 200
    assert detail.json()["tenant"]["default_site_url"] == "sc-domain:luis.com"
    assert detail.json()["tenant"]["default_country_codes"] == ["BRA", "PRT"]


def test_upsert_rejects_invalid_default(tmp_path: Path, monkeypatch) -> None:
    client = _build_client(tmp_path, monkeypatch)
    response = client.post(
        "/api/v1/client-tenants/upsert",
        headers={"Authorization": "Bearer super-secret"},
        json={
            "tenant_id": "tenant_luis",
            "tenant_slug": "luis",
            "tenant_name": "Luis SEO",
            "worker_key_id": "worker-client-luis",
            "worker_secret": "worker-secret",
            "allowed_site_urls": ["sc-domain:luis.com"],
            "default_site_url": "sc-domain:other.com",
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "default_site_url must be included in allowed_site_urls"


def test_upsert_rejects_invalid_country_codes(tmp_path: Path, monkeypatch) -> None:
    client = _build_client(tmp_path, monkeypatch)
    response = client.post(
        "/api/v1/client-tenants/upsert",
        headers={"Authorization": "Bearer super-secret"},
        json={
            "tenant_id": "tenant_luis",
            "tenant_slug": "luis",
            "tenant_name": "Luis SEO",
            "worker_key_id": "worker-client-luis",
            "worker_secret": "worker-secret",
            "allowed_site_urls": ["sc-domain:luis.com"],
            "default_site_url": "sc-domain:luis.com",
            "default_country_codes": ["BR", "PRT"],
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "default_country_codes must contain only ISO 3166-1 alpha-3 uppercase codes"
