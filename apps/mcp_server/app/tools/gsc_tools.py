from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.context import get_request_context
from app.tools.error_handling import build_failure_summary
from app.tools.services import ToolServices
from app.services.tenant_admin_service import normalize_country_codes


ANALYTICS_COUNTRY_TOOLS = {
    "get_search_analytics",
    "get_advanced_search_analytics",
    "get_performance_overview",
    "compare_search_periods",
    "get_search_by_page_query",
}


class SearchAnalyticsDimensionFilter(BaseModel):
    dimension: str = Field(
        description="Search Console dimension to filter on, for example 'query', 'page', 'country', 'device', or 'searchAppearance'."
    )
    operator: str = Field(
        description="Filter operator, for example 'equals', 'notEquals', 'contains', 'notContains', 'includingRegex', or 'excludingRegex'."
    )
    expression: str = Field(description="Filter value or regex expression to match against the chosen dimension.")


def register_gsc_tools(mcp, services: ToolServices) -> None:
    @mcp.tool(description="Return Search Console property metadata for the active property in the current MCP session.")
    async def get_property_details() -> dict:
        return await _run_with_context(mcp, services, "get_property_details", _get_property_details)

    @mcp.tool(
        description="Return a compact Search Console performance slice for the active property over the last N days, grouped by the requested dimensions. By default, this uses the tenant's default country filter when one is configured."
    )
    async def get_search_analytics(
        days: Annotated[int, Field(description="How many trailing days to query, counting back from today.", ge=1, le=365)] = 28,
        dimensions: Annotated[
            list[str] | None,
            Field(description="Search Console dimensions to group by, for example ['query'], ['page'], or ['query', 'page']."),
        ] = None,
        row_limit: Annotated[int, Field(description="Maximum number of result rows to return.", ge=1, le=500)] = 20,
        country_codes: Annotated[
            list[str] | None,
            Field(description="Optional ISO 3166-1 alpha-3 country codes to override the tenant default, for example ['BRA', 'PRT']."),
        ] = None,
        use_global_country_scope: Annotated[
            bool,
            Field(description="Set to true to ignore the tenant's default country filter and query global Search Console data."),
        ] = False,
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_search_analytics",
            _get_search_analytics,
            days=days,
            dimensions=dimensions or ["query"],
            row_limit=row_limit,
            country_codes=country_codes,
            use_global_country_scope=use_global_country_scope,
        )

    @mcp.tool(
        description="Run an advanced Search Console Search Analytics query for the active property with an explicit date range, dimensions, pagination, and optional filters. By default, this uses the tenant's default country filter when one is configured."
    )
    async def get_advanced_search_analytics(
        start_date: Annotated[str, Field(description="Inclusive start date in YYYY-MM-DD format.")],
        end_date: Annotated[str, Field(description="Inclusive end date in YYYY-MM-DD format.")],
        dimensions: Annotated[
            list[str] | None,
            Field(description="Search Console dimensions to group by, for example ['query'], ['page'], or ['country']."),
        ] = None,
        row_limit: Annotated[int, Field(description="Maximum number of rows to return from Search Console.", ge=1, le=25000)] = 100,
        start_row: Annotated[int, Field(description="Pagination offset for Search Console rows.", ge=0)] = 0,
        filters: Annotated[
            list[SearchAnalyticsDimensionFilter] | None,
            Field(
                description="Optional Search Console dimension filters. Each filter includes 'dimension', 'operator', and 'expression'."
            ),
        ] = None,
        aggregation_type: Annotated[
            str | None,
            Field(description="Optional Search Console aggregation type, for example 'auto' or 'byPage'."),
        ] = None,
        data_state: Annotated[
            str,
            Field(description="Search Console data state, usually 'all' or 'final'."),
        ] = "all",
        country_codes: Annotated[
            list[str] | None,
            Field(description="Optional ISO 3166-1 alpha-3 country codes to override the tenant default, for example ['BRA', 'PRT']."),
        ] = None,
        use_global_country_scope: Annotated[
            bool,
            Field(description="Set to true to ignore the tenant's default country filter and query global Search Console data."),
        ] = False,
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_advanced_search_analytics",
            _get_advanced_search_analytics,
            start_date=start_date,
            end_date=end_date,
            dimensions=dimensions or ["query"],
            row_limit=row_limit,
            start_row=start_row,
            filters=[filter_item.model_dump() for filter_item in (filters or [])],
            aggregation_type=aggregation_type,
            data_state=data_state,
            country_codes=country_codes,
            use_global_country_scope=use_global_country_scope,
        )

    @mcp.tool(
        description="Return a high-level performance summary for the active property, including top queries and top pages for the requested trailing window. By default, this uses the tenant's default country filter when one is configured."
    )
    async def get_performance_overview(
        days: Annotated[int, Field(description="How many trailing days to summarize, counting back from today.", ge=1, le=365)] = 28,
        country_codes: Annotated[
            list[str] | None,
            Field(description="Optional ISO 3166-1 alpha-3 country codes to override the tenant default, for example ['BRA', 'PRT']."),
        ] = None,
        use_global_country_scope: Annotated[
            bool,
            Field(description="Set to true to ignore the tenant's default country filter and query global Search Console data."),
        ] = False,
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_performance_overview",
            _get_performance_overview,
            days=days,
            country_codes=country_codes,
            use_global_country_scope=use_global_country_scope,
        )

    @mcp.tool(
        description="Compare two explicit Search Console date ranges for the active property using the same dimensions and row limit. By default, this uses the tenant's default country filter when one is configured."
    )
    async def compare_search_periods(
        period1_start: Annotated[str, Field(description="Inclusive start date for the first comparison window in YYYY-MM-DD format.")],
        period1_end: Annotated[str, Field(description="Inclusive end date for the first comparison window in YYYY-MM-DD format.")],
        period2_start: Annotated[str, Field(description="Inclusive start date for the second comparison window in YYYY-MM-DD format.")],
        period2_end: Annotated[str, Field(description="Inclusive end date for the second comparison window in YYYY-MM-DD format.")],
        dimensions: Annotated[
            list[str] | None,
            Field(description="Search Console dimensions to group by in both windows, such as ['query'] or ['page']."),
        ] = None,
        row_limit: Annotated[int, Field(description="Maximum number of rows to compare per window.", ge=1, le=500)] = 10,
        country_codes: Annotated[
            list[str] | None,
            Field(description="Optional ISO 3166-1 alpha-3 country codes to override the tenant default, for example ['BRA', 'PRT']."),
        ] = None,
        use_global_country_scope: Annotated[
            bool,
            Field(description="Set to true to ignore the tenant's default country filter and query global Search Console data."),
        ] = False,
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "compare_search_periods",
            _compare_search_periods,
            period1_start=period1_start,
            period1_end=period1_end,
            period2_start=period2_start,
            period2_end=period2_end,
            dimensions=dimensions or ["query"],
            row_limit=row_limit,
            country_codes=country_codes,
            use_global_country_scope=use_global_country_scope,
        )

    @mcp.tool(
        description="Return search queries that drove impressions and clicks to a specific page inside the active property over the trailing window. By default, this uses the tenant's default country filter when one is configured."
    )
    async def get_search_by_page_query(
        page_url: Annotated[str, Field(description="Exact page URL to analyze within the active property.")],
        days: Annotated[int, Field(description="How many trailing days to query, counting back from today.", ge=1, le=365)] = 28,
        row_limit: Annotated[int, Field(description="Maximum number of query rows to return.", ge=1, le=500)] = 20,
        country_codes: Annotated[
            list[str] | None,
            Field(description="Optional ISO 3166-1 alpha-3 country codes to override the tenant default, for example ['BRA', 'PRT']."),
        ] = None,
        use_global_country_scope: Annotated[
            bool,
            Field(description="Set to true to ignore the tenant's default country filter and query global Search Console data."),
        ] = False,
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_search_by_page_query",
            _get_search_by_page_query,
            page_url=page_url,
            days=days,
            row_limit=row_limit,
            country_codes=country_codes,
            use_global_country_scope=use_global_country_scope,
        )

    @mcp.tool(
        description="Run a live URL Inspection request for a single page URL in the active property."
    )
    async def inspect_url(
        page_url: Annotated[str, Field(description="Exact URL to inspect with the Search Console URL Inspection API.")],
        language_code: Annotated[
            str | None,
            Field(description="Optional BCP-47 language code to localize inspection messages, for example 'en-US'."),
        ] = None,
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "inspect_url",
            _inspect_url,
            page_url=page_url,
            language_code=language_code,
        )

    @mcp.tool(
        description="Run live URL Inspection requests for up to 10 URLs in the active property and return the results as a batch."
    )
    async def batch_url_inspection(
        urls: Annotated[list[str], Field(description="List of exact URLs to inspect. The tool evaluates up to 10 URLs per call.")],
        language_code: Annotated[
            str | None,
            Field(description="Optional BCP-47 language code to localize inspection messages, for example 'en-US'."),
        ] = None,
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "batch_url_inspection",
            _batch_url_inspection,
            urls=urls,
            language_code=language_code,
        )

    @mcp.tool(
        description="Inspect up to 10 URLs in the active property and return only the ones whose coverage state is not fully indexed."
    )
    async def check_indexing_issues(
        urls: Annotated[list[str], Field(description="List of exact URLs to inspect for indexing problems. The tool evaluates up to 10 URLs per call.")]
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "check_indexing_issues",
            _check_indexing_issues,
            urls=urls,
        )

    @mcp.tool(
        description="Return the Search Console sitemap summary for the active property. This does not parse raw XML or infer CMS post/page types."
    )
    async def get_sitemaps(
        sitemap_index: Annotated[
            str | None,
            Field(description="Optional sitemap index URL. When provided, Search Console returns the sitemap entries included inside that index."),
        ] = None
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_sitemaps",
            _get_sitemaps,
            sitemap_index=sitemap_index,
        )


async def _run_with_context(mcp, services: ToolServices, tool_name: str, handler, **kwargs) -> dict:
    request_context = get_request_context(mcp)
    session = services.session_factory()
    try:
        context = services.policy_service.resolve_context_for_request(session, request_context)
        if tool_name in ANALYTICS_COUNTRY_TOOLS:
            explicit_country_codes = kwargs.pop("country_codes", None)
            use_global_country_scope = bool(kwargs.pop("use_global_country_scope", False))
            effective_country_codes = _resolve_effective_country_codes(
                session,
                services,
                tenant_id=context.tenant_id,
                explicit_country_codes=explicit_country_codes,
                use_global_country_scope=use_global_country_scope,
                filters=kwargs.get("filters", []),
            )
            kwargs["effective_country_codes"] = effective_country_codes
        result = await handler(services, context.active_site_url or "", **kwargs)
        services.audit_service.record(session, request_context, tool_name, result, resolved_context=context)
        return result
    except Exception as exc:
        services.audit_service.record(
            session,
            request_context,
            tool_name,
            build_failure_summary(exc, step=tool_name),
            status="error",
            resolved_context=request_context.operational_context,
        )
        raise
    finally:
        session.close()


async def _get_property_details(services: ToolServices, site_url: str) -> dict:
    details = await services.gsc_client.get_site(site_url)
    return {"site_url": site_url, "details": details}


async def _get_search_analytics(
    services: ToolServices,
    site_url: str,
    *,
    days: int,
    dimensions: list[str],
    row_limit: int,
    effective_country_codes: list[str],
) -> dict:
    end_date = date.today()
    start_date = end_date - timedelta(days=days)
    request = {
        "startDate": start_date.isoformat(),
        "endDate": end_date.isoformat(),
        "dimensions": dimensions,
        "rowLimit": max(1, min(row_limit, 500)),
        "dataState": "all",
    }
    _apply_country_filter_to_request(request, effective_country_codes)
    response = await services.gsc_client.query_search_analytics(site_url, request)
    rows = response.get("rows", [])
    return {
        "site_url": site_url,
        "start_date": request["startDate"],
        "end_date": request["endDate"],
        "dimensions": dimensions,
        "applied_country_codes": effective_country_codes,
        "rows": rows,
        "totals": _summarize_rows(rows),
    }


async def _get_advanced_search_analytics(
    services: ToolServices,
    site_url: str,
    *,
    start_date: str,
    end_date: str,
    dimensions: list[str],
    row_limit: int,
    start_row: int,
    filters: list[dict[str, str]],
    aggregation_type: str | None,
    data_state: str,
    effective_country_codes: list[str],
) -> dict:
    request: dict[str, Any] = {
        "startDate": start_date,
        "endDate": end_date,
        "dimensions": dimensions,
        "rowLimit": max(1, min(row_limit, 25000)),
        "startRow": max(0, start_row),
        "dataState": data_state,
    }
    merged_filters = _merge_country_filter(filters, effective_country_codes)
    if merged_filters:
        request["dimensionFilterGroups"] = [{"groupType": "and", "filters": merged_filters}]
    if aggregation_type:
        request["aggregationType"] = aggregation_type
    response = await services.gsc_client.query_search_analytics(site_url, request)
    rows = response.get("rows", [])
    return {
        "site_url": site_url,
        "request": request,
        "applied_country_codes": effective_country_codes,
        "rows": rows,
        "response_aggregation_type": response.get("responseAggregationType"),
        "totals": _summarize_rows(rows),
    }


async def _get_performance_overview(
    services: ToolServices,
    site_url: str,
    *,
    days: int,
    effective_country_codes: list[str],
) -> dict:
    dimensions = ["query"]
    analytics = await _get_search_analytics(
        services,
        site_url,
        days=days,
        dimensions=dimensions,
        row_limit=10,
        effective_country_codes=effective_country_codes,
    )
    page_breakdown = await _get_search_analytics(
        services,
        site_url,
        days=days,
        dimensions=["page"],
        row_limit=10,
        effective_country_codes=effective_country_codes,
    )
    return {
        "site_url": site_url,
        "window_days": days,
        "applied_country_codes": effective_country_codes,
        "summary": analytics["totals"],
        "top_queries": analytics["rows"],
        "top_pages": page_breakdown["rows"],
    }


async def _compare_search_periods(
    services: ToolServices,
    site_url: str,
    *,
    period1_start: str,
    period1_end: str,
    period2_start: str,
    period2_end: str,
    dimensions: list[str],
    row_limit: int,
    effective_country_codes: list[str],
) -> dict:
    first = await _get_advanced_search_analytics(
        services,
        site_url,
        start_date=period1_start,
        end_date=period1_end,
        dimensions=dimensions,
        row_limit=max(1000, row_limit),
        start_row=0,
        filters=[],
        aggregation_type=None,
        data_state="all",
        effective_country_codes=effective_country_codes,
    )
    second = await _get_advanced_search_analytics(
        services,
        site_url,
        start_date=period2_start,
        end_date=period2_end,
        dimensions=dimensions,
        row_limit=max(1000, row_limit),
        start_row=0,
        filters=[],
        aggregation_type=None,
        data_state="all",
        effective_country_codes=effective_country_codes,
    )
    first_rows = {tuple(row.get("keys", [])): row for row in first["rows"]}
    second_rows = {tuple(row.get("keys", [])): row for row in second["rows"]}
    comparison = []
    for key in set(first_rows) | set(second_rows):
        left = first_rows.get(key, {})
        right = second_rows.get(key, {})
        comparison.append(
            {
                "keys": list(key),
                "period1_clicks": left.get("clicks", 0),
                "period2_clicks": right.get("clicks", 0),
                "click_delta": right.get("clicks", 0) - left.get("clicks", 0),
                "period1_impressions": left.get("impressions", 0),
                "period2_impressions": right.get("impressions", 0),
                "impression_delta": right.get("impressions", 0) - left.get("impressions", 0),
                "period1_ctr": left.get("ctr", 0),
                "period2_ctr": right.get("ctr", 0),
                "ctr_delta": right.get("ctr", 0) - left.get("ctr", 0),
                "period1_position": left.get("position", 0),
                "period2_position": right.get("position", 0),
                "position_delta": left.get("position", 0) - right.get("position", 0),
            }
        )
    comparison.sort(key=lambda item: abs(item["click_delta"]), reverse=True)
    return {
        "site_url": site_url,
        "dimensions": dimensions,
        "period1": {"start": period1_start, "end": period1_end},
        "period2": {"start": period2_start, "end": period2_end},
        "applied_country_codes": effective_country_codes,
        "rows": comparison[:row_limit],
    }


async def _get_search_by_page_query(
    services: ToolServices,
    site_url: str,
    *,
    page_url: str,
    days: int,
    row_limit: int,
    effective_country_codes: list[str],
) -> dict:
    end_date = date.today()
    start_date = end_date - timedelta(days=days)
    request = {
        "startDate": start_date.isoformat(),
        "endDate": end_date.isoformat(),
        "dimensions": ["query"],
        "dimensionFilterGroups": [
            {
                "groupType": "and",
                "filters": _merge_country_filter(
                    [{"dimension": "page", "operator": "equals", "expression": page_url}],
                    effective_country_codes,
                ),
            }
        ],
        "rowLimit": max(1, min(row_limit, 500)),
        "dataState": "all",
    }
    response = await services.gsc_client.query_search_analytics(site_url, request)
    rows = response.get("rows", [])
    return {
        "site_url": site_url,
        "page_url": page_url,
        "start_date": request["startDate"],
        "end_date": request["endDate"],
        "applied_country_codes": effective_country_codes,
        "rows": rows,
        "totals": _summarize_rows(rows),
    }


async def _inspect_url(
    services: ToolServices,
    site_url: str,
    *,
    page_url: str,
    language_code: str | None,
) -> dict:
    inspection = await services.gsc_client.inspect_url(
        site_url=site_url,
        inspection_url=page_url,
        language_code=language_code,
    )
    return {"site_url": site_url, "page_url": page_url, "inspection": inspection}


async def _batch_url_inspection(
    services: ToolServices,
    site_url: str,
    *,
    urls: list[str],
    language_code: str | None,
) -> dict:
    results = []
    for page_url in urls[:10]:
        results.append(await _inspect_url(services, site_url, page_url=page_url, language_code=language_code))
    return {"site_url": site_url, "results": results}


async def _check_indexing_issues(services: ToolServices, site_url: str, *, urls: list[str]) -> dict:
    inspection = await _batch_url_inspection(services, site_url, urls=urls, language_code=None)
    issues = []
    for result in inspection["results"]:
        status = (
            result.get("inspection", {})
            .get("inspectionResult", {})
            .get("indexStatusResult", {})
            .get("coverageState")
        )
        if status and "Submitted and indexed" not in status:
            issues.append({"page_url": result["page_url"], "coverage_state": status, "inspection": result["inspection"]})
    return {"site_url": site_url, "issues": issues, "checked_count": len(inspection["results"])}


async def _get_sitemaps(services: ToolServices, site_url: str, *, sitemap_index: str | None = None) -> dict:
    sitemaps = await services.gsc_client.list_sitemaps(site_url, sitemap_index=sitemap_index)
    return {
        "site_url": site_url,
        "sitemap_index": sitemap_index,
        "note": "This endpoint returns the Search Console sitemap summary, not the raw sitemap XML structure or CMS post-type taxonomy.",
        "sitemaps": sitemaps.get("sitemap", []),
    }


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, float]:
    clicks = sum(float(row.get("clicks", 0)) for row in rows)
    impressions = sum(float(row.get("impressions", 0)) for row in rows)
    ctr = (clicks / impressions) if impressions else 0.0
    avg_position = (sum(float(row.get("position", 0)) for row in rows) / len(rows)) if rows else 0.0
    return {
        "clicks": clicks,
        "impressions": impressions,
        "ctr": ctr,
        "avg_position": avg_position,
    }


def _resolve_effective_country_codes(
    session: Session,
    services: ToolServices,
    *,
    tenant_id: str | None,
    explicit_country_codes: list[str] | None,
    use_global_country_scope: bool,
    filters: list[dict[str, str]] | None,
) -> list[str]:
    if use_global_country_scope:
        return []
    if explicit_country_codes:
        return normalize_country_codes(explicit_country_codes)
    if filters and any(filter_item.get("dimension") == "country" for filter_item in filters):
        return []
    if not tenant_id:
        return []
    policy = services.policy_service.get_policy(session, tenant_id)
    return list(policy.default_country_codes or [])


def _merge_country_filter(filters: list[dict[str, str]], country_codes: list[str]) -> list[dict[str, str]]:
    merged_filters = [dict(item) for item in filters]
    if not country_codes or any(item.get("dimension") == "country" for item in merged_filters):
        return merged_filters

    if len(country_codes) == 1:
        merged_filters.append(
            {
                "dimension": "country",
                "operator": "equals",
                "expression": country_codes[0],
            }
        )
    else:
        merged_filters.append(
            {
                "dimension": "country",
                "operator": "includingRegex",
                "expression": "|".join(country_codes),
            }
        )
    return merged_filters


def _apply_country_filter_to_request(request: dict[str, Any], country_codes: list[str]) -> None:
    filters = _merge_country_filter([], country_codes)
    if filters:
        request["dimensionFilterGroups"] = [{"groupType": "and", "filters": filters}]
