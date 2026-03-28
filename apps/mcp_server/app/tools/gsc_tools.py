from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.core.context import get_request_context
from app.tools.error_handling import build_failure_summary
from app.tools.services import ToolServices


def register_gsc_tools(mcp, services: ToolServices) -> None:
    @mcp.tool()
    async def get_property_details() -> dict:
        return await _run_with_context(mcp, services, "get_property_details", _get_property_details)

    @mcp.tool()
    async def get_search_analytics(
        days: int = 28,
        dimensions: list[str] | None = None,
        row_limit: int = 20,
    ) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_search_analytics",
            _get_search_analytics,
            days=days,
            dimensions=dimensions or ["query"],
            row_limit=row_limit,
        )

    @mcp.tool()
    async def get_advanced_search_analytics(
        start_date: str,
        end_date: str,
        dimensions: list[str] | None = None,
        row_limit: int = 100,
        start_row: int = 0,
        filters: list[dict[str, str]] | None = None,
        aggregation_type: str | None = None,
        data_state: str = "all",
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
            filters=filters or [],
            aggregation_type=aggregation_type,
            data_state=data_state,
        )

    @mcp.tool()
    async def get_performance_overview(days: int = 28) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_performance_overview",
            _get_performance_overview,
            days=days,
        )

    @mcp.tool()
    async def compare_search_periods(
        period1_start: str,
        period1_end: str,
        period2_start: str,
        period2_end: str,
        dimensions: list[str] | None = None,
        row_limit: int = 10,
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
        )

    @mcp.tool()
    async def get_search_by_page_query(page_url: str, days: int = 28, row_limit: int = 20) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_search_by_page_query",
            _get_search_by_page_query,
            page_url=page_url,
            days=days,
            row_limit=row_limit,
        )

    @mcp.tool()
    async def inspect_url(page_url: str, language_code: str | None = None) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "inspect_url",
            _inspect_url,
            page_url=page_url,
            language_code=language_code,
        )

    @mcp.tool()
    async def batch_url_inspection(urls: list[str], language_code: str | None = None) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "batch_url_inspection",
            _batch_url_inspection,
            urls=urls,
            language_code=language_code,
        )

    @mcp.tool()
    async def check_indexing_issues(urls: list[str]) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "check_indexing_issues",
            _check_indexing_issues,
            urls=urls,
        )

    @mcp.tool()
    async def get_sitemaps() -> dict:
        return await _run_with_context(mcp, services, "get_sitemaps", _get_sitemaps)

    @mcp.tool()
    async def get_sitemap_details(sitemap_url: str) -> dict:
        return await _run_with_context(
            mcp,
            services,
            "get_sitemap_details",
            _get_sitemap_details,
            sitemap_url=sitemap_url,
        )


async def _run_with_context(mcp, services: ToolServices, tool_name: str, handler, **kwargs) -> dict:
    request_context = get_request_context(mcp)
    session = services.session_factory()
    try:
        context = services.policy_service.resolve_context_for_request(session, request_context)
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
    response = await services.gsc_client.query_search_analytics(site_url, request)
    rows = response.get("rows", [])
    return {
        "site_url": site_url,
        "start_date": request["startDate"],
        "end_date": request["endDate"],
        "dimensions": dimensions,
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
) -> dict:
    request: dict[str, Any] = {
        "startDate": start_date,
        "endDate": end_date,
        "dimensions": dimensions,
        "rowLimit": max(1, min(row_limit, 25000)),
        "startRow": max(0, start_row),
        "dataState": data_state,
    }
    if filters:
        request["dimensionFilterGroups"] = [{"groupType": "and", "filters": filters}]
    if aggregation_type:
        request["aggregationType"] = aggregation_type
    response = await services.gsc_client.query_search_analytics(site_url, request)
    rows = response.get("rows", [])
    return {
        "site_url": site_url,
        "request": request,
        "rows": rows,
        "response_aggregation_type": response.get("responseAggregationType"),
        "totals": _summarize_rows(rows),
    }


async def _get_performance_overview(services: ToolServices, site_url: str, *, days: int) -> dict:
    dimensions = ["query"]
    analytics = await _get_search_analytics(services, site_url, days=days, dimensions=dimensions, row_limit=10)
    page_breakdown = await _get_search_analytics(services, site_url, days=days, dimensions=["page"], row_limit=10)
    return {
        "site_url": site_url,
        "window_days": days,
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
        "rows": comparison[:row_limit],
    }


async def _get_search_by_page_query(
    services: ToolServices,
    site_url: str,
    *,
    page_url: str,
    days: int,
    row_limit: int,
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
                "filters": [{"dimension": "page", "operator": "equals", "expression": page_url}],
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


async def _get_sitemaps(services: ToolServices, site_url: str) -> dict:
    sitemaps = await services.gsc_client.list_sitemaps(site_url)
    return {"site_url": site_url, "sitemaps": sitemaps.get("sitemap", [])}


async def _get_sitemap_details(services: ToolServices, site_url: str, *, sitemap_url: str) -> dict:
    details = await services.gsc_client.get_sitemap(site_url=site_url, sitemap_url=sitemap_url)
    return {"site_url": site_url, "sitemap_url": sitemap_url, "details": details}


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
