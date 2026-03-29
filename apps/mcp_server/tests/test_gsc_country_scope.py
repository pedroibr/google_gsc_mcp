from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app.core.policy import PolicyService
from app.tools.gsc_tools import (
    _get_advanced_search_analytics,
    _get_search_analytics,
    _get_search_by_page_query,
    _resolve_effective_country_codes,
)


class FakeGSCClient:
    def __init__(self) -> None:
        self.requests: list[tuple[str, dict]] = []

    async def query_search_analytics(self, site_url: str, request: dict) -> dict:
        self.requests.append((site_url, request))
        return {"rows": []}


def test_resolve_effective_country_codes_uses_tenant_default(seeded_db):
    services = SimpleNamespace(policy_service=PolicyService())

    resolved = _resolve_effective_country_codes(
        seeded_db,
        services,
        tenant_id="tenant_luis",
        explicit_country_codes=None,
        use_global_country_scope=False,
        filters=[],
    )

    assert resolved == ["BRA", "PRT"]


def test_resolve_effective_country_codes_honors_global_override(seeded_db):
    services = SimpleNamespace(policy_service=PolicyService())

    resolved = _resolve_effective_country_codes(
        seeded_db,
        services,
        tenant_id="tenant_luis",
        explicit_country_codes=None,
        use_global_country_scope=True,
        filters=[],
    )

    assert resolved == []


def test_resolve_effective_country_codes_honors_explicit_override(seeded_db):
    services = SimpleNamespace(policy_service=PolicyService())

    resolved = _resolve_effective_country_codes(
        seeded_db,
        services,
        tenant_id="tenant_luis",
        explicit_country_codes=["bra", "aus"],
        use_global_country_scope=False,
        filters=[],
    )

    assert resolved == ["AUS", "BRA"]


def test_get_search_analytics_applies_default_country_filter() -> None:
    fake_client = FakeGSCClient()
    services = SimpleNamespace(gsc_client=fake_client)

    asyncio.run(
        _get_search_analytics(
            services,
            "sc-domain:luis.com",
            days=28,
            dimensions=["query"],
            row_limit=20,
            effective_country_codes=["BRA", "PRT"],
        )
    )

    (_, request) = fake_client.requests[0]
    assert request["dimensionFilterGroups"] == [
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


def test_get_advanced_search_analytics_merges_country_filter_with_existing_filters() -> None:
    fake_client = FakeGSCClient()
    services = SimpleNamespace(gsc_client=fake_client)

    asyncio.run(
        _get_advanced_search_analytics(
            services,
            "sc-domain:luis.com",
            start_date="2026-03-01",
            end_date="2026-03-28",
            dimensions=["query"],
            row_limit=100,
            start_row=0,
            filters=[{"dimension": "page", "operator": "equals", "expression": "https://www.luis.com/"}],
            aggregation_type=None,
            data_state="all",
            effective_country_codes=["BRA", "PRT"],
        )
    )

    (_, request) = fake_client.requests[0]
    assert request["dimensionFilterGroups"] == [
        {
            "groupType": "and",
            "filters": [
                {"dimension": "page", "operator": "equals", "expression": "https://www.luis.com/"},
                {
                    "dimension": "country",
                    "operator": "includingRegex",
                    "expression": "BRA|PRT",
                },
            ],
        }
    ]


def test_get_search_by_page_query_combines_page_and_country_filters() -> None:
    fake_client = FakeGSCClient()
    services = SimpleNamespace(gsc_client=fake_client)

    asyncio.run(
        _get_search_by_page_query(
            services,
            "sc-domain:luis.com",
            page_url="https://www.luis.com/",
            days=28,
            row_limit=20,
            effective_country_codes=["BRA"],
        )
    )

    (_, request) = fake_client.requests[0]
    assert request["dimensionFilterGroups"] == [
        {
            "groupType": "and",
            "filters": [
                {"dimension": "page", "operator": "equals", "expression": "https://www.luis.com/"},
                {"dimension": "country", "operator": "equals", "expression": "BRA"},
            ],
        }
    ]
