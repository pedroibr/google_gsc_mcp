from __future__ import annotations

from app.core.asset_resolver import AssetResolver


def test_search_properties_returns_ranked_candidates(seeded_db):
    resolver = AssetResolver()

    results = resolver.search_properties(seeded_db, "luis.com", limit=5)

    assert results
    assert results[0].site_url == "sc-domain:luis.com"


def test_select_context_from_query_resolves_unique_property(seeded_db):
    resolver = AssetResolver()

    result = resolver.select_context_from_query(
        seeded_db,
        query="www.luis.com",
        tenant_id="tenant_luis",
    )

    assert result["resolved"] is True
    assert result["context"]["active_site_url"] == "https://www.luis.com/"


def test_resolve_context_from_client_query_prefers_tenant(seeded_db):
    resolver = AssetResolver()

    result = resolver.resolve_context_from_client_query(seeded_db, query="Luis SEO")

    assert result["resolved"] is True
    assert result["match_type"] == "tenant"
    assert result["context"]["active_site_url"] == "sc-domain:luis.com"
