from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.core.asset_resolver import normalize_query, property_type_for_site_url
from app.db.models import AssetDirectory, Base
from app.db.session import normalize_database_url
from app.main import create_mcp_server
from app.services.platform_service import PlatformService


def _settings(database_url: str) -> Settings:
    return Settings(
        DATABASE_URL=database_url,
        ADMIN_UI_PASSWORD="admin-pass",
        ADMIN_SESSION_SECRET="admin-session-secret",
        CLIENT_TOKEN_SALT="client-token-salt",
        CREDENTIALS_ENCRYPTION_KEY="credentials-key",
        APP_BASE_URL="https://gsc.example.com",
        ADMIN_API_SHARED_SECRET="admin-secret",
    )


def _session_factory(settings: Settings) -> sessionmaker[Session]:
    engine = create_engine(normalize_database_url(settings.database_url), future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def test_source_secrets_are_encrypted_and_decryptable(tmp_path: Path) -> None:
    settings = _settings(f"sqlite+pysqlite:///{tmp_path / 'test.db'}")
    factory = _session_factory(settings)
    platform = PlatformService(settings)

    with factory() as session:
        source = platform.save_source(
            session,
            slug="agency-google",
            display_name="Agency Google",
            client_id="google-client-id",
            client_secret="google-client-secret",
            refresh_token="google-refresh-token",
            status="active",
        )

        assert source.encrypted_client_id != "google-client-id"
        assert source.encrypted_client_secret != "google-client-secret"
        assert source.encrypted_refresh_token != "google-refresh-token"

        credentials = platform.source_credentials(source)
        assert credentials.client_id == "google-client-id"
        assert credentials.client_secret == "google-client-secret"
        assert credentials.refresh_token == "google-refresh-token"


def test_mcp_urls_prefix_https_when_base_url_has_no_scheme(tmp_path: Path) -> None:
    settings = _settings(f"sqlite+pysqlite:///{tmp_path / 'test.db'}")
    settings.app_base_url = "googlegscmcp-production.up.railway.app/"
    platform = PlatformService(settings)

    urls = platform.build_mcp_urls("pedro-ibr", "gscpublic_token")

    assert urls["authenticated_url"] == "https://googlegscmcp-production.up.railway.app/mcp/gsc/clients/pedro-ibr"
    assert urls["public_url"] == "https://googlegscmcp-production.up.railway.app/mcp/gsc/public/gscpublic_token"


def test_admin_ui_default_radio_links_site_when_checkbox_is_not_selected(tmp_path: Path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    _set_env(monkeypatch, database_url)
    app, _ = create_mcp_server()
    client = TestClient(app)

    settings = get_settings()
    factory = _session_factory(settings)
    platform = PlatformService(settings)

    with factory() as session:
        source = platform.save_source(
            session,
            slug="agency-google",
            display_name="Agency Google",
            client_id="google-client-id",
            client_secret="google-client-secret",
            refresh_token="google-refresh-token",
            status="active",
        )
        platform.create_client(session, slug="luis", display_name="Luis SEO")
        _add_asset(session, "sc-domain:luis.com", source.id)
        _add_asset(session, "https://www.luis.com/", source.id)
        first = session.scalar(select(AssetDirectory).where(AssetDirectory.site_url == "sc-domain:luis.com"))
        assert first is not None

    login = client.post("/admin/login", data={"password": "admin-pass"}, follow_redirects=False)
    assert login.status_code == 303

    response = client.post(
        "/admin/clients/luis/properties",
        data={
            "site_urls": "sc-domain:luis.com",
            f"country_codes:{first.id}": "BRA",
            "default_site_url": "https://www.luis.com/",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    with factory() as session:
        linked = {asset.site_url for asset in platform.list_client_sites(session, "client_luis")}
        saved = platform.get_client(session, "luis")
        assert linked == {"sc-domain:luis.com", "https://www.luis.com/"}
        assert saved.default_site_url == "https://www.luis.com/"


def test_direct_mcp_auth_context_tools_and_session_context(tmp_path: Path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    _set_env(monkeypatch, database_url)
    app, _ = create_mcp_server()
    client = TestClient(app)

    settings = get_settings()
    factory = _session_factory(settings)
    platform = PlatformService(settings)

    with factory() as session:
        source = platform.save_source(
            session,
            slug="agency-google",
            display_name="Agency Google",
            client_id="google-client-id",
            client_secret="google-client-secret",
            refresh_token="google-refresh-token",
            status="active",
        )
        platform.create_client(session, slug="luis", display_name="Luis SEO")
        _add_asset(session, "sc-domain:luis.com", source.id)
        platform.set_client_sites(
            session,
            client_slug="luis",
            site_entries=[{"site_url": "sc-domain:luis.com", "country_codes": ["BRA"]}],
            default_site_url="sc-domain:luis.com",
        )
        bearer_token = platform.rotate_bearer_token(session, "luis")

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert response.status_code == 200
    tool_names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert "get_search_analytics" in tool_names
    assert "list_my_properties" not in tool_names
    assert "select_my_property" not in tool_names

    with factory() as session:
        _add_asset(session, "https://www.luis.com/", source.id)
        platform.set_client_sites(
            session,
            client_slug="luis",
            site_entries=[
                {"site_url": "sc-domain:luis.com", "country_codes": ["BRA"]},
                {"site_url": "https://www.luis.com/", "country_codes": ["PRT", "USA"]},
            ],
            default_site_url="sc-domain:luis.com",
        )

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}"},
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    assert response.status_code == 200
    tool_names = {tool["name"] for tool in response.json()["result"]["tools"]}
    assert "list_my_properties" in tool_names
    assert "select_my_property" in tool_names

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}", "mcp-session-id": "session-1"},
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "select_my_property", "arguments": {"query": "www.luis.com"}},
        },
    )
    assert response.status_code == 200
    payload = response.json()["result"]["content"][0]["text"]
    assert '"active_site_url": "https://www.luis.com/"' in payload
    assert '"active_country_codes": ["PRT", "USA"]' in payload

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}", "mcp-session-id": "session-1"},
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "get_active_context", "arguments": {}},
        },
    )
    assert response.status_code == 200
    payload = response.json()["result"]["content"][0]["text"]
    assert '"active_site_url": "https://www.luis.com/"' in payload

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}", "mcp-session-id": "session-1"},
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "clear_active_context", "arguments": {}},
        },
    )
    assert response.status_code == 200

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}", "mcp-session-id": "session-1"},
        json={
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "get_active_context", "arguments": {}},
        },
    )
    assert response.status_code == 200
    payload = response.json()["result"]["content"][0]["text"]
    assert '"active_site_url": "sc-domain:luis.com"' in payload


def test_direct_mcp_keeps_context_from_mcp_meta_session_key(tmp_path: Path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    _set_env(monkeypatch, database_url)
    app, _ = create_mcp_server()
    client = TestClient(app)

    settings = get_settings()
    factory = _session_factory(settings)
    platform = PlatformService(settings)
    with factory() as session:
        source = platform.save_source(
            session,
            slug="agency-google",
            display_name="Agency Google",
            client_id="google-client-id",
            client_secret="google-client-secret",
            refresh_token="google-refresh-token",
            status="active",
        )
        platform.create_client(session, slug="luis", display_name="Luis SEO")
        _add_asset(session, "sc-domain:luis.com", source.id)
        _add_asset(session, "https://www.luis.com/", source.id)
        platform.set_client_sites(
            session,
            client_slug="luis",
            site_entries=[
                {"site_url": "sc-domain:luis.com", "country_codes": ["BRA"]},
                {"site_url": "https://www.luis.com/", "country_codes": ["PRT"]},
            ],
            default_site_url="sc-domain:luis.com",
        )
        bearer_token = platform.rotate_bearer_token(session, "luis")

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "_meta": {"session_id": "meta-session-1"},
                "name": "select_my_property",
                "arguments": {"query": "www.luis.com"},
            },
        },
    )
    assert response.status_code == 200
    assert '"active_site_url": "https://www.luis.com/"' in response.json()["result"]["content"][0]["text"]

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}"},
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "_meta": {"session_id": "meta-session-1"},
                "name": "get_active_context",
                "arguments": {},
            },
        },
    )
    assert response.status_code == 200
    assert '"active_site_url": "https://www.luis.com/"' in response.json()["result"]["content"][0]["text"]


def test_direct_mcp_public_token_auth(tmp_path: Path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    _set_env(monkeypatch, database_url)
    app, _ = create_mcp_server()
    client = TestClient(app)

    settings = get_settings()
    factory = _session_factory(settings)
    platform = PlatformService(settings)
    with factory() as session:
        source = platform.save_source(
            session,
            slug="agency-google",
            display_name="Agency Google",
            client_id="google-client-id",
            client_secret="google-client-secret",
            refresh_token="google-refresh-token",
            status="active",
        )
        platform.create_client(session, slug="luis", display_name="Luis SEO")
        _add_asset(session, "sc-domain:luis.com", source.id)
        platform.set_client_sites(
            session,
            client_slug="luis",
            site_entries=[{"site_url": "sc-domain:luis.com", "country_codes": ["BRA"]}],
            default_site_url="sc-domain:luis.com",
        )
        public_token = platform.enable_public_token(session, "luis")

    response = client.post(
        f"/mcp/gsc/public/{public_token}",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert response.status_code == 200
    assert response.json()["result"]["tools"]


def test_direct_mcp_applies_active_asset_country_scope(tmp_path: Path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'test.db'}"
    _set_env(monkeypatch, database_url)
    captured_requests: list[dict] = []

    async def fake_query_search_analytics(self, site_url: str, request: dict) -> dict:
        captured_requests.append(request)
        return {"rows": []}

    monkeypatch.setattr("app.core.gsc_client.GSCClient.query_search_analytics", fake_query_search_analytics)
    app, _ = create_mcp_server()
    client = TestClient(app)

    settings = get_settings()
    factory = _session_factory(settings)
    platform = PlatformService(settings)
    with factory() as session:
        source = platform.save_source(
            session,
            slug="agency-google",
            display_name="Agency Google",
            client_id="google-client-id",
            client_secret="google-client-secret",
            refresh_token="google-refresh-token",
            status="active",
        )
        platform.create_client(session, slug="luis", display_name="Luis SEO")
        _add_asset(session, "sc-domain:luis.com", source.id)
        platform.set_client_sites(
            session,
            client_slug="luis",
            site_entries=[{"site_url": "sc-domain:luis.com", "country_codes": ["BRA", "PRT"]}],
            default_site_url="sc-domain:luis.com",
        )
        bearer_token = platform.rotate_bearer_token(session, "luis")

    response = client.post(
        "/mcp/gsc/clients/luis",
        headers={"Authorization": f"Bearer {bearer_token}"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "get_search_analytics", "arguments": {"dimensions": ["query"]}},
        },
    )

    assert response.status_code == 200
    assert captured_requests[0]["dimensionFilterGroups"] == [
        {
            "groupType": "and",
            "filters": [
                {
                    "dimension": "country",
                    "operator": "includingRegex",
                    "expression": "BRA|PRT",
                }
            ],
        }
    ]


def _set_env(monkeypatch, database_url: str) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("ADMIN_UI_PASSWORD", "admin-pass")
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "admin-session-secret")
    monkeypatch.setenv("CLIENT_TOKEN_SALT", "client-token-salt")
    monkeypatch.setenv("CREDENTIALS_ENCRYPTION_KEY", "credentials-key")
    monkeypatch.setenv("APP_BASE_URL", "https://gsc.example.com")
    monkeypatch.setenv("ADMIN_API_SHARED_SECRET", "admin-secret")
    get_settings.cache_clear()


def _add_asset(session: Session, site_url: str, source_id: int) -> None:
    session.add(
        AssetDirectory(
            site_url=site_url,
            property_type=property_type_for_site_url(site_url),
            permission_level="siteOwner",
            display_name=site_url.removeprefix("sc-domain:").removeprefix("https://"),
            normalized_name=normalize_query(site_url),
            source_id=source_id,
            metadata_json={"siteUrl": site_url},
        )
    )
    session.commit()
