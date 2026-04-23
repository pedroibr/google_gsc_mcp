from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.asset_resolver import display_name_for_site_url, normalize_query, property_type_for_site_url
from app.core.gsc_client import GSCCredentials, GSCClient
from app.core.secrets import decrypt_secret, encrypt_secret, hash_token, issue_token, verify_token
from app.db.models import (
    AssetDirectory,
    ClientSessionContext,
    Source,
    SourceStatus,
    Tenant,
    TenantAssetPolicy,
    TenantStatus,
)
from app.services.tenant_admin_service import normalize_country_codes


def normalize_slug(value: str) -> str:
    normalized = normalize_query(value).replace(" ", "-")
    if not normalized:
        raise ValueError("Slug is required")
    return normalized[:128]


def normalize_base_url(value: str) -> str:
    base = value.strip().rstrip("/")
    if not base:
        return ""
    if base.startswith(("http://", "https://")):
        return base
    return f"https://{base}"


class PlatformService:
    def __init__(self, settings: Settings):
        self.settings = settings

    def list_clients(self, session: Session) -> list[Tenant]:
        return list(session.scalars(select(Tenant).order_by(Tenant.slug)).all())

    def get_client(self, session: Session, client_slug: str) -> Tenant:
        client = session.scalar(select(Tenant).where(Tenant.slug == client_slug))
        if client is None:
            raise ValueError("Unknown client")
        return client

    def create_client(self, session: Session, *, slug: str, display_name: str, description: str | None = None) -> Tenant:
        client = Tenant(
            id=f"client_{normalize_slug(slug)}",
            slug=normalize_slug(slug),
            display_name=display_name.strip() or slug.strip(),
            description=description.strip() if description else None,
            status=TenantStatus.active,
            default_country_codes=[],
        )
        session.add(client)
        session.commit()
        return client

    def update_client(
        self,
        session: Session,
        client_slug: str,
        *,
        display_name: str,
        description: str | None,
        status: str,
        default_site_url: str | None,
    ) -> Tenant:
        client = self.get_client(session, client_slug)
        client.display_name = display_name.strip() or client.display_name
        client.description = description.strip() if description else None
        client.status = TenantStatus(status)
        if default_site_url:
            allowed = self.list_client_sites(session, client.id)
            if default_site_url not in {item.site_url for item in allowed}:
                raise ValueError("Default site must be linked to this client")
        client.default_site_url = default_site_url or None
        session.add(client)
        session.commit()
        return client

    def delete_client(self, session: Session, client_slug: str) -> None:
        client = self.get_client(session, client_slug)
        session.execute(delete(TenantAssetPolicy).where(TenantAssetPolicy.tenant_id == client.id))
        session.execute(delete(ClientSessionContext).where(ClientSessionContext.tenant_id == client.id))
        assets = session.scalars(select(AssetDirectory).where(AssetDirectory.tenant_id == client.id)).all()
        for asset in assets:
            asset.tenant_id = None
        session.delete(client)
        session.commit()

    def rotate_bearer_token(self, session: Session, client_slug: str) -> str:
        client = self.get_client(session, client_slug)
        token = issue_token("gscmcp")
        client.bearer_token_hash = hash_token(token, self.settings.client_token_salt)
        session.add(client)
        session.commit()
        return token

    def enable_public_token(self, session: Session, client_slug: str) -> str:
        client = self.get_client(session, client_slug)
        token = issue_token("gscpublic")
        client.public_enabled = True
        client.public_token_hash = hash_token(token, self.settings.client_token_salt)
        session.add(client)
        session.commit()
        return token

    def disable_public_token(self, session: Session, client_slug: str) -> None:
        client = self.get_client(session, client_slug)
        client.public_enabled = False
        client.public_token_hash = None
        session.add(client)
        session.commit()

    def authenticate_bearer(self, session: Session, client_slug: str, token: str) -> Tenant:
        client = self.get_client(session, client_slug)
        if client.status != TenantStatus.active:
            raise PermissionError("Client is disabled")
        if not verify_token(token, client.bearer_token_hash, self.settings.client_token_salt):
            raise PermissionError("Invalid bearer token")
        client.last_used_at = datetime.now(timezone.utc)
        session.add(client)
        session.commit()
        return client

    def authenticate_public(self, session: Session, public_token: str) -> Tenant:
        token_hash = hash_token(public_token, self.settings.client_token_salt)
        client = session.scalar(
            select(Tenant).where(
                Tenant.public_enabled.is_(True),
                Tenant.public_token_hash == token_hash,
            )
        )
        if client is None:
            raise PermissionError("Invalid public token")
        if client.status != TenantStatus.active:
            raise PermissionError("Client is disabled")
        client.last_used_at = datetime.now(timezone.utc)
        client.last_public_used_at = datetime.now(timezone.utc)
        session.add(client)
        session.commit()
        return client

    def list_sources(self, session: Session) -> list[Source]:
        return list(session.scalars(select(Source).order_by(Source.slug)).all())

    def get_source(self, session: Session, source_slug: str) -> Source:
        source = session.scalar(select(Source).where(Source.slug == source_slug))
        if source is None:
            raise ValueError("Unknown source")
        return source

    def save_source(
        self,
        session: Session,
        *,
        slug: str,
        display_name: str,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        status: str,
        existing_slug: str | None = None,
    ) -> Source:
        source = self.get_source(session, existing_slug) if existing_slug else None
        if source is None:
            required = [client_id, client_secret, refresh_token]
            if any(not value.strip() for value in required):
                raise ValueError("Google client id, client secret, and refresh token are required")
            source = Source(
                slug=normalize_slug(slug),
                display_name=display_name.strip() or slug.strip(),
                encrypted_client_id="",
                encrypted_client_secret="",
                encrypted_refresh_token="",
            )
            session.add(source)
        source.slug = normalize_slug(slug)
        source.display_name = display_name.strip() or source.display_name
        source.status = SourceStatus(status)
        if client_id.strip():
            source.encrypted_client_id = encrypt_secret(client_id.strip(), self.settings.credentials_encryption_key)
        if client_secret.strip():
            source.encrypted_client_secret = encrypt_secret(client_secret.strip(), self.settings.credentials_encryption_key)
        if refresh_token.strip():
            source.encrypted_refresh_token = encrypt_secret(refresh_token.strip(), self.settings.credentials_encryption_key)
        session.commit()
        return source

    def delete_source(self, session: Session, source_slug: str) -> None:
        source = self.get_source(session, source_slug)
        assets = session.scalars(select(AssetDirectory).where(AssetDirectory.source_id == source.id)).all()
        for asset in assets:
            asset.source_id = None
        policies = session.scalars(select(TenantAssetPolicy).where(TenantAssetPolicy.source_id == source.id)).all()
        for policy in policies:
            policy.source_id = None
        session.delete(source)
        session.commit()

    def source_credentials(self, source: Source) -> GSCCredentials:
        return GSCCredentials(
            client_id=decrypt_secret(source.encrypted_client_id, self.settings.credentials_encryption_key),
            client_secret=decrypt_secret(source.encrypted_client_secret, self.settings.credentials_encryption_key),
            refresh_token=decrypt_secret(source.encrypted_refresh_token, self.settings.credentials_encryption_key),
        )

    async def sync_source(self, session: Session, source_slug: str) -> dict[str, object]:
        source = self.get_source(session, source_slug)
        client = GSCClient(self.settings, self.source_credentials(source))
        synced = 0
        try:
            response = await client.list_sites()
            for site in response.get("siteEntry", []):
                site_url = str(site.get("siteUrl", "")).strip()
                if not site_url:
                    continue
                self.upsert_asset(
                    session,
                    source_id=source.id,
                    site_url=site_url,
                    permission_level=str(site.get("permissionLevel") or "").strip() or None,
                    metadata={"site": site},
                )
                synced += 1
            source.last_synced_at = datetime.now(timezone.utc)
            source.last_sync_error = None
            session.add(source)
            session.commit()
            return {"status": "ok", "synced_properties": synced}
        except Exception as exc:
            source.last_sync_error = str(exc)
            session.add(source)
            session.commit()
            raise

    def upsert_asset(
        self,
        session: Session,
        *,
        source_id: int | None,
        site_url: str,
        permission_level: str | None,
        metadata: dict,
    ) -> AssetDirectory:
        display_name = display_name_for_site_url(site_url)
        payload = {
            "siteUrl": site_url,
            "permissionLevel": permission_level,
            **metadata,
        }
        asset = session.scalar(select(AssetDirectory).where(AssetDirectory.site_url == site_url))
        if asset is None:
            asset = AssetDirectory(
                site_url=site_url,
                property_type=property_type_for_site_url(site_url),
                permission_level=permission_level,
                display_name=display_name,
                normalized_name=normalize_query(display_name),
                source_id=source_id,
                metadata_json=payload,
            )
            session.add(asset)
        else:
            asset.property_type = property_type_for_site_url(site_url)
            asset.permission_level = permission_level
            asset.display_name = display_name
            asset.normalized_name = normalize_query(display_name)
            asset.source_id = source_id
            asset.metadata_json = {**(asset.metadata_json or {}), **payload}
        return asset

    def list_assets(self, session: Session) -> list[AssetDirectory]:
        return list(session.scalars(select(AssetDirectory).order_by(AssetDirectory.display_name)).all())

    def list_client_sites(self, session: Session, tenant_id: str) -> list[AssetDirectory]:
        return list(
            session.scalars(
                select(AssetDirectory)
                .where(AssetDirectory.tenant_id == tenant_id)
                .order_by(AssetDirectory.display_name)
            ).all()
        )

    def list_client_policies(self, session: Session, tenant_id: str) -> list[TenantAssetPolicy]:
        return list(
            session.scalars(
                select(TenantAssetPolicy)
                .where(TenantAssetPolicy.tenant_id == tenant_id)
                .order_by(TenantAssetPolicy.label_snapshot)
            ).all()
        )

    def set_client_sites(
        self,
        session: Session,
        *,
        client_slug: str,
        site_entries: list[dict[str, object]],
        default_site_url: str | None,
    ) -> None:
        client = self.get_client(session, client_slug)
        normalized_entries: list[dict[str, object]] = []
        seen: set[str] = set()
        for entry in site_entries:
            site_url = str(entry.get("site_url") or "").strip()
            if not site_url or site_url in seen:
                continue
            seen.add(site_url)
            normalized_entries.append(
                {
                    "site_url": site_url,
                    "country_codes": normalize_country_codes([str(code) for code in (entry.get("country_codes") or [])]),
                }
            )
        if default_site_url and default_site_url not in seen:
            raise ValueError("Default site must be selected")
        if not default_site_url and normalized_entries:
            default_site_url = str(normalized_entries[0]["site_url"])

        session.execute(delete(TenantAssetPolicy).where(TenantAssetPolicy.tenant_id == client.id))
        for asset in session.scalars(select(AssetDirectory).where(AssetDirectory.tenant_id == client.id)).all():
            if asset.site_url not in seen:
                asset.tenant_id = None

        for entry in normalized_entries:
            site_url = str(entry["site_url"])
            asset = session.scalar(select(AssetDirectory).where(AssetDirectory.site_url == site_url))
            if asset is None:
                continue
            asset.tenant_id = client.id
            session.add(
                TenantAssetPolicy(
                    tenant_id=client.id,
                    site_url=asset.site_url,
                    source_id=asset.source_id,
                    country_codes=list(entry["country_codes"]),
                    is_default=asset.site_url == default_site_url,
                    label_snapshot=asset.display_name,
                )
            )
        client.default_site_url = default_site_url
        client.default_country_codes = []
        session.add(client)
        session.commit()

    def build_mcp_urls(self, client_slug: str, public_token: str | None = None) -> dict[str, str]:
        base = normalize_base_url(self.settings.app_base_url)
        if not base:
            return {"authenticated_url": "", "public_url": ""}
        return {
            "authenticated_url": f"{base}/mcp/gsc/clients/{client_slug}",
            "public_url": f"{base}/mcp/gsc/public/{public_token}" if public_token else "",
        }
