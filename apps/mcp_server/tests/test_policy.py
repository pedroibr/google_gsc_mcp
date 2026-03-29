from __future__ import annotations

import pytest

from app.core.context import ExecutionProfile, OperationalContext, WorkerRequestContext
from app.core.policy import PolicyService


def test_client_policy_uses_default_site(seeded_db):
    service = PolicyService()

    resolved = service.resolve_context_for_request(
        seeded_db,
        WorkerRequestContext(
            worker_key_id="client-key-1",
            worker_type="client",
            execution_profile=ExecutionProfile.client_scoped,
            tenant_id="tenant_luis",
        ),
    )

    assert resolved.active_site_url == "sc-domain:luis.com"


def test_policy_exposes_default_country_codes(seeded_db):
    service = PolicyService()

    policy = service.get_policy(seeded_db, "tenant_luis")

    assert policy.default_country_codes == ["BRA", "PRT"]


def test_policy_rejects_site_outside_allowlist(seeded_db):
    service = PolicyService()

    with pytest.raises(PermissionError):
        service.resolve_context_for_request(
            seeded_db,
            WorkerRequestContext(
                worker_key_id="client-key-1",
                worker_type="client",
                execution_profile=ExecutionProfile.client_scoped,
                tenant_id="tenant_luis",
                operational_context=OperationalContext(
                    tenant_id="tenant_luis",
                    active_site_url="sc-domain:other.com",
                ),
            ),
        )
