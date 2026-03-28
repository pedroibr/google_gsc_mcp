from __future__ import annotations

from datetime import datetime, timezone
import json

from app.api.internal_auth import InternalAuthService, canonical_worker_message
from app.core.context import OperationalContext


def test_internal_auth_loads_client_context(seeded_db, settings):
    auth = InternalAuthService(settings)
    timestamp = datetime.now(timezone.utc).isoformat()
    body = {"method": "tools/call", "params": {"name": "get_property_details", "arguments": {}}}
    message = canonical_worker_message(
        request_name="get_property_details",
        payload={},
        tenant_id="tenant_luis",
        timestamp=timestamp,
        operational_context={"tenant_id": "tenant_luis", "active_site_url": "sc-domain:luis.com"},
    )

    signature = auth._build_signature(
        secret="client-secret",
        request_name="get_property_details",
        payload={},
        tenant_id="tenant_luis",
        timestamp=timestamp,
        operational_context=OperationalContext(tenant_id="tenant_luis", active_site_url="sc-domain:luis.com"),
    )
    assert json.loads(message)["tenant_id"] == "tenant_luis"

    context = auth.authenticate_request(
        seeded_db,
        {
            "authorization": "Bearer client-secret",
            "x-worker-type": "client",
            "x-worker-key-id": "client-key-1",
            "x-request-timestamp": timestamp,
            "x-context-signature": signature,
            "x-tenant-id": "tenant_luis",
            "x-resolved-context": json.dumps({"tenant_id": "tenant_luis", "active_site_url": "sc-domain:luis.com"}),
        },
        body,
    )

    assert context.operational_context is not None
    assert context.operational_context.active_site_url == "sc-domain:luis.com"
