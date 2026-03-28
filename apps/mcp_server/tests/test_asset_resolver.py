from __future__ import annotations

from app.core.asset_resolver import AssetResolver, normalize_query
from app.db.models import Tenant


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


def test_normalize_query_treats_spaces_hyphens_and_accents_as_equivalent():
    assert normalize_query("Luis-Alves") == "luis alves"
    assert normalize_query("Luís Alves") == "luis alves"


def test_resolve_context_from_client_query_matches_hyphenated_tenant_name(seeded_db):
    resolver = AssetResolver()
    tenant = seeded_db.get(Tenant, "tenant_luis")
    tenant.display_name = "Luis-SEO"
    seeded_db.commit()

    result = resolver.resolve_context_from_client_query(seeded_db, query="Luis SEO")

    assert result["resolved"] is True
    assert result["match_type"] == "tenant"
    assert result["tenant"]["display_name"] == "Luis-SEO"
