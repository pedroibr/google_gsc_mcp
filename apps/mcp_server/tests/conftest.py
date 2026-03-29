from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.internal_auth import InternalAuthService
from app.config import Settings
from app.db.models import (
    AssetDirectory,
    Base,
    Tenant,
    TenantAssetPolicy,
    TenantStatus,
    WorkerCredential,
    WorkerCredentialStatus,
    WorkerType,
)


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        WORKER_SHARED_SECRET_SALT="test-salt",
        GOOGLE_OAUTH_CLIENT_ID="client-id",
        GOOGLE_OAUTH_CLIENT_SECRET="client-secret",
        GOOGLE_OAUTH_REFRESH_TOKEN="refresh-token",
        ADMIN_API_SHARED_SECRET="admin-secret",
    )


@pytest.fixture()
def session_factory(settings: Settings) -> sessionmaker[Session]:
    engine = create_engine(settings.database_url, future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


@pytest.fixture()
def session(session_factory: sessionmaker[Session]) -> Session:
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def seeded_db(session: Session, settings: Settings) -> Session:
    tenant = Tenant(
        id="tenant_luis",
        slug="luis",
        display_name="Luis SEO",
        status=TenantStatus.active,
        default_site_url="sc-domain:luis.com",
        default_country_codes=["BRA", "PRT"],
    )
    session.add(tenant)
    session.add_all(
        [
            TenantAssetPolicy(
                tenant_id=tenant.id,
                site_url="sc-domain:luis.com",
                is_default=True,
                label_snapshot="luis.com",
            ),
            TenantAssetPolicy(
                tenant_id=tenant.id,
                site_url="https://www.luis.com/",
                is_default=False,
                label_snapshot="www.luis.com",
            ),
        ]
    )
    session.add_all(
        [
            AssetDirectory(
                site_url="sc-domain:luis.com",
                property_type="domain",
                permission_level="siteOwner",
                display_name="luis.com",
                normalized_name="luis.com",
                tenant_id=tenant.id,
                metadata_json={"siteUrl": "sc-domain:luis.com"},
            ),
            AssetDirectory(
                site_url="https://www.luis.com/",
                property_type="url_prefix",
                permission_level="siteFullUser",
                display_name="www.luis.com",
                normalized_name="www.luis.com",
                tenant_id=tenant.id,
                metadata_json={"siteUrl": "https://www.luis.com/"},
            ),
            AssetDirectory(
                site_url="sc-domain:luisbrand.com",
                property_type="domain",
                permission_level="siteFullUser",
                display_name="luis brand",
                normalized_name="luis brand",
                tenant_id="tenant_brand",
                metadata_json={"siteUrl": "sc-domain:luisbrand.com"},
            ),
        ]
    )
    auth_service = InternalAuthService(settings)
    session.add(
        WorkerCredential(
            worker_type=WorkerType.client,
            tenant_id=tenant.id,
            key_id="client-key-1",
            secret_hash=auth_service.hash_secret("client-secret", settings.worker_shared_secret_salt),
            status=WorkerCredentialStatus.active,
        )
    )
    session.add(
        WorkerCredential(
            worker_type=WorkerType.admin,
            tenant_id=None,
            key_id="admin-key-1",
            secret_hash=auth_service.hash_secret("admin-secret", settings.worker_shared_secret_salt),
            status=WorkerCredentialStatus.active,
        )
    )
    session.commit()
    return session
