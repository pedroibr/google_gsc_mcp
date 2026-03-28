from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import sessionmaker

from app.core.asset_resolver import AssetResolver
from app.core.audit import AuditService
from app.core.gsc_client import GSCClient
from app.core.policy import PolicyService


@dataclass(slots=True)
class ToolServices:
    session_factory: sessionmaker
    policy_service: PolicyService
    asset_resolver: AssetResolver
    gsc_client: GSCClient
    audit_service: AuditService
