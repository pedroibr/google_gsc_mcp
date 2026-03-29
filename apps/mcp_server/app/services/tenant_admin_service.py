from __future__ import annotations

from collections.abc import Sequence
import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.internal_auth import InternalAuthService
from app.config import Settings
from app.core.asset_resolver import display_name_for_site_url, normalize_query, property_type_for_site_url
from app.db.models import (
    AssetDirectory,
    AuditLog,
    Tenant,
    TenantAssetPolicy,
    TenantStatus,
    WorkerCredential,
    WorkerCredentialStatus,
    WorkerType,
)


COUNTRY_CODE_RE = re.compile(r"^[A-Z]{3}$")


def parse_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def pick_default(explicit_default: str | None, site_urls: Sequence[str]) -> str | None:
    if explicit_default:
        return explicit_default
    if site_urls:
        return site_urls[0]
    return None


def normalize_country_codes(country_codes: Sequence[str]) -> list[str]:
    normalized = sorted({code.strip().upper() for code in country_codes if code.strip()})
    invalid = [code for code in normalized if not COUNTRY_CODE_RE.fullmatch(code)]
    if invalid:
        raise ValueError("default_country_codes must contain only ISO 3166-1 alpha-3 uppercase codes")
    return normalized


def list_tenants_payload(session: Session) -> list[dict[str, object]]:
    rows = session.scalars(select(Tenant).order_by(Tenant.slug)).all()
    return [
        {
            "id": tenant.id,
            "slug": tenant.slug,
            "display_name": tenant.display_name,
            "status": tenant.status.value,
            "default_site_url": tenant.default_site_url,
            "default_country_codes": list(tenant.default_country_codes or []),
        }
        for tenant in rows
    ]


def show_tenant_payload(session: Session, tenant_id: str) -> dict[str, object]:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise ValueError(f"Unknown tenant: {tenant_id}")

    policies = session.scalars(select(TenantAssetPolicy).where(TenantAssetPolicy.tenant_id == tenant_id)).all()
    assets = session.scalars(select(AssetDirectory).where(AssetDirectory.tenant_id == tenant_id)).all()
    workers = session.scalars(select(WorkerCredential).where(WorkerCredential.tenant_id == tenant_id)).all()

    return {
        "tenant": {
            "id": tenant.id,
            "slug": tenant.slug,
            "display_name": tenant.display_name,
            "status": tenant.status.value,
            "default_site_url": tenant.default_site_url,
            "default_country_codes": list(tenant.default_country_codes or []),
            "created_at": tenant.created_at,
            "updated_at": tenant.updated_at,
        },
        "site_policies": [
            {"site_url": row.site_url, "is_default": row.is_default, "label_snapshot": row.label_snapshot}
            for row in policies
        ],
        "asset_directory": [
            {
                "site_url": row.site_url,
                "display_name": row.display_name,
                "property_type": row.property_type,
                "permission_level": row.permission_level,
            }
            for row in assets
        ],
        "worker_credentials": [
            {
                "key_id": row.key_id,
                "worker_type": row.worker_type.value,
                "status": row.status.value,
                "last_used_at": row.last_used_at,
            }
            for row in workers
        ],
    }


def delete_tenant_and_related(session: Session, tenant_id: str) -> dict[str, str]:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise ValueError(f"Unknown tenant: {tenant_id}")

    session.execute(delete(TenantAssetPolicy).where(TenantAssetPolicy.tenant_id == tenant_id))
    session.execute(delete(WorkerCredential).where(WorkerCredential.tenant_id == tenant_id))
    session.execute(delete(AssetDirectory).where(AssetDirectory.tenant_id == tenant_id))
    session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
    session.execute(delete(Tenant).where(Tenant.id == tenant_id))
    session.commit()
    return {"deleted_tenant_id": tenant_id}


def upsert_worker_credential(
    session: Session,
    settings: Settings,
    *,
    worker_key_id: str,
    worker_secret: str,
    worker_type: WorkerType,
    tenant_id: str | None,
) -> WorkerCredential:
    auth_service = InternalAuthService(settings)
    credential = session.scalar(select(WorkerCredential).where(WorkerCredential.key_id == worker_key_id))
    if credential is None:
        credential = WorkerCredential(
            key_id=worker_key_id,
            worker_type=worker_type,
            tenant_id=tenant_id,
            secret_hash="",
            status=WorkerCredentialStatus.active,
        )
        session.add(credential)

    credential.worker_type = worker_type
    credential.tenant_id = tenant_id
    credential.secret_hash = auth_service.hash_secret(worker_secret, settings.worker_shared_secret_salt)
    credential.status = WorkerCredentialStatus.active
    return credential


def _replace_site_policies(
    session: Session,
    tenant_id: str,
    *,
    site_urls: Sequence[str],
    default_site_url: str | None,
) -> None:
    session.execute(delete(TenantAssetPolicy).where(TenantAssetPolicy.tenant_id == tenant_id))
    policies: list[TenantAssetPolicy] = []

    for site_url in site_urls:
        policies.append(
            TenantAssetPolicy(
                tenant_id=tenant_id,
                site_url=site_url,
                is_default=site_url == default_site_url,
                label_snapshot=display_name_for_site_url(site_url),
            )
        )

        existing = session.scalar(select(AssetDirectory).where(AssetDirectory.site_url == site_url))
        display_name = display_name_for_site_url(site_url)
        if existing is None:
            session.add(
                AssetDirectory(
                    site_url=site_url,
                    property_type=property_type_for_site_url(site_url),
                    permission_level=None,
                    display_name=display_name,
                    normalized_name=normalize_query(display_name),
                    tenant_id=tenant_id,
                    metadata_json={"siteUrl": site_url},
                )
            )
        else:
            existing.tenant_id = tenant_id
            existing.display_name = display_name
            existing.normalized_name = normalize_query(display_name)
            existing.property_type = property_type_for_site_url(site_url)
            existing.metadata_json = {**existing.metadata_json, "siteUrl": site_url}

    session.add_all(policies)


def upsert_client_tenant(
    session: Session,
    settings: Settings,
    *,
    tenant_id: str,
    tenant_slug: str,
    tenant_name: str,
    worker_key_id: str,
    worker_secret: str,
    allowed_site_urls: Sequence[str],
    default_site_url: str | None,
    default_country_codes: Sequence[str],
) -> dict[str, object]:
    normalized_site_urls = [site_url.strip() for site_url in allowed_site_urls if site_url.strip()]
    if not normalized_site_urls:
        raise ValueError("allowed_site_urls must contain at least one property")

    resolved_default = pick_default(default_site_url, normalized_site_urls)
    if resolved_default not in normalized_site_urls:
        raise ValueError("default_site_url must be included in allowed_site_urls")
    normalized_country_codes = normalize_country_codes(default_country_codes)

    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        tenant = Tenant(id=tenant_id, slug=tenant_slug, display_name=tenant_name, status=TenantStatus.active)
        session.add(tenant)

    tenant.slug = tenant_slug
    tenant.display_name = tenant_name
    tenant.default_site_url = resolved_default
    tenant.default_country_codes = normalized_country_codes

    _replace_site_policies(
        session,
        tenant_id,
        site_urls=normalized_site_urls,
        default_site_url=resolved_default,
    )

    credential = upsert_worker_credential(
        session,
        settings,
        worker_key_id=worker_key_id,
        worker_secret=worker_secret,
        worker_type=WorkerType.client,
        tenant_id=tenant_id,
    )
    session.commit()

    return {
        "tenant_id": tenant_id,
        "worker_key_id": credential.key_id,
        "allowed_site_urls": normalized_site_urls,
        "default_site_url": resolved_default,
        "default_country_codes": normalized_country_codes,
    }
