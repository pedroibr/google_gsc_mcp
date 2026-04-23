from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from starlette.responses import JSONResponse, Response

from app.config import Settings
from app.core.asset_resolver import AssetResolver
from app.core.audit import AuditService
from app.core.context import OperationalContext
from app.core.gsc_client import GSCClient
from app.core.policy import PolicyService
from app.db.models import AssetDirectory, ClientSessionContext, Source, SourceStatus, Tenant, TenantAssetPolicy
from app.services.platform_service import PlatformService
from app.services.tenant_admin_service import normalize_country_codes
from app.tools import gsc_tools
from app.tools.services import ToolServices


PROTOCOL_VERSION = "2024-11-05"
ANALYTICS_COUNTRY_TOOLS = {
    "get_search_analytics",
    "get_advanced_search_analytics",
    "get_performance_overview",
    "compare_search_periods",
    "get_search_by_page_query",
}


def create_direct_mcp_router(settings: Settings, session_factory: sessionmaker[Session]) -> APIRouter:
    router = APIRouter(prefix="/mcp/gsc")
    platform = PlatformService(settings)
    resolver = AssetResolver()

    @router.post("/clients/{client_slug}")
    async def client_mcp(
        request: Request,
        client_slug: str,
        authorization: str | None = Header(default=None),
    ) -> Response:
        token = extract_bearer(authorization)
        if not token:
            return JSONResponse({"detail": "Missing bearer token"}, status_code=401)
        with session_factory() as session:
            try:
                client = platform.authenticate_bearer(session, client_slug, token)
                body = await request.json()
                payload = await handle_mcp_body(
                    request,
                    body,
                    session,
                    settings,
                    session_factory,
                    platform,
                    resolver,
                    client,
                    auth_mode="bearer",
                )
                return mcp_response(request, payload)
            except PermissionError as exc:
                return JSONResponse({"detail": str(exc)}, status_code=401)
            except Exception as exc:
                return JSONResponse({"detail": str(exc)}, status_code=400)

    @router.post("/public/{public_token}")
    async def public_mcp(request: Request, public_token: str) -> Response:
        with session_factory() as session:
            try:
                client = platform.authenticate_public(session, public_token)
                body = await request.json()
                payload = await handle_mcp_body(
                    request,
                    body,
                    session,
                    settings,
                    session_factory,
                    platform,
                    resolver,
                    client,
                    auth_mode="public",
                )
                return mcp_response(request, payload)
            except PermissionError as exc:
                return JSONResponse({"detail": str(exc)}, status_code=401)
            except Exception as exc:
                return JSONResponse({"detail": str(exc)}, status_code=400)

    @router.get("/clients/{client_slug}")
    async def client_get() -> Response:
        return Response("Method Not Allowed", status_code=405, headers={"Allow": "POST"})

    @router.get("/public/{public_token}")
    async def public_get() -> Response:
        return Response("Method Not Allowed", status_code=405, headers={"Allow": "POST"})

    return router


async def handle_mcp_body(
    request: Request,
    body: dict[str, Any],
    session: Session,
    settings: Settings,
    session_factory: sessionmaker[Session],
    platform: PlatformService,
    resolver: AssetResolver,
    client: Tenant,
    auth_mode: str,
) -> dict[str, Any]:
    request_id = body.get("id")
    method = body.get("method")
    if method == "initialize":
        return result(
            request_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "gsc-mcp", "version": "0.2.0"},
                "instructions": "Use the GSC tools exposed for this client.",
            },
        )
    if method == "tools/list":
        sites = platform.list_client_sites(session, client.id)
        return result(request_id, {"tools": visible_tools(len(sites) > 1)})
    if method == "tools/call":
        params = body.get("params") or {}
        if not isinstance(params, dict):
            return error(request_id, -32602, "params must be an object")
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return error(request_id, -32602, "arguments must be an object")
        session_key_value = extract_session_key(request, body, arguments, auth_mode, client.slug)
        try:
            value = await execute_tool(
                session,
                settings,
                session_factory,
                platform,
                resolver,
                client,
                tool_name,
                arguments,
                session_key_value,
            )
            return result(request_id, text_tool_result(value))
        except Exception as exc:
            return error(request_id, -32000, str(exc))
    return error(request_id, -32601, f"Method not found: {method}")


async def execute_tool(
    session: Session,
    settings: Settings,
    session_factory: sessionmaker[Session],
    platform: PlatformService,
    resolver: AssetResolver,
    client: Tenant,
    tool_name: str,
    args: dict[str, Any],
    session_key_value: str,
) -> dict[str, Any]:
    sites = platform.list_client_sites(session, client.id)
    multi_site = len(sites) > 1

    if tool_name == "get_active_context":
        context = resolve_active_context(session, platform, client, session_key_value)
        return context.model_dump()

    if tool_name in {"list_my_properties", "select_my_property", "clear_active_context"} and not multi_site:
        raise PermissionError("Context switching tools are available only when this client has more than one GSC asset")

    if tool_name == "list_my_properties":
        policies = {row.site_url: row for row in platform.list_client_policies(session, client.id)}
        return {
            "client_slug": client.slug,
            "properties": [
                {
                    "site_url": item.site_url,
                    "display_name": item.display_name,
                    "property_type": item.property_type,
                    "permission_level": item.permission_level,
                    "source_id": item.source_id,
                    "country_codes": list((policies.get(item.site_url).country_codes if policies.get(item.site_url) else []) or []),
                    "is_default": item.site_url == client.default_site_url,
                }
                for item in sites
            ],
        }

    if tool_name == "select_my_property":
        query = str(args.get("query") or "").strip()
        if not query:
            raise ValueError("query is required")
        resolved = resolver.select_context_from_query(session, query=query, tenant_id=client.id)
        if resolved.get("resolved") and resolved.get("context"):
            context = OperationalContext.model_validate(resolved["context"])
            hydrate_context_from_policy(session, client.id, context)
            save_client_context(session, client.id, session_key_value, context)
            resolved["context"] = context.model_dump()
        return resolved

    if tool_name == "clear_active_context":
        clear_client_context(session, client.id, session_key_value)
        return {"cleared": True}

    context = resolve_active_context(session, platform, client, session_key_value)
    services = build_services_for_context(settings, session_factory, session, context)

    if tool_name == "get_property_details":
        return await gsc_tools._get_property_details(services, context.active_site_url or "")
    if tool_name == "get_search_analytics":
        return await gsc_tools._get_search_analytics(
            services,
            context.active_site_url or "",
            days=int(args.get("days") or 28),
            dimensions=list(args.get("dimensions") or ["query"]),
            row_limit=int(args.get("row_limit") or 20),
            effective_country_codes=effective_country_codes(args, context),
        )
    if tool_name == "get_advanced_search_analytics":
        filters = list(args.get("filters") or [])
        return await gsc_tools._get_advanced_search_analytics(
            services,
            context.active_site_url or "",
            start_date=str(args["start_date"]),
            end_date=str(args["end_date"]),
            dimensions=list(args.get("dimensions") or ["query"]),
            row_limit=int(args.get("row_limit") or 100),
            start_row=int(args.get("start_row") or 0),
            filters=filters,
            aggregation_type=str(args.get("aggregation_type")) if args.get("aggregation_type") else None,
            data_state=str(args.get("data_state") or "all"),
            effective_country_codes=effective_country_codes(args, context, filters=filters),
        )
    if tool_name == "get_performance_overview":
        return await gsc_tools._get_performance_overview(
            services,
            context.active_site_url or "",
            days=int(args.get("days") or 28),
            effective_country_codes=effective_country_codes(args, context),
        )
    if tool_name == "compare_search_periods":
        return await gsc_tools._compare_search_periods(
            services,
            context.active_site_url or "",
            period1_start=str(args["period1_start"]),
            period1_end=str(args["period1_end"]),
            period2_start=str(args["period2_start"]),
            period2_end=str(args["period2_end"]),
            dimensions=list(args.get("dimensions") or ["query"]),
            row_limit=int(args.get("row_limit") or 10),
            effective_country_codes=effective_country_codes(args, context),
        )
    if tool_name == "get_search_by_page_query":
        return await gsc_tools._get_search_by_page_query(
            services,
            context.active_site_url or "",
            page_url=str(args["page_url"]),
            days=int(args.get("days") or 28),
            row_limit=int(args.get("row_limit") or 20),
            effective_country_codes=effective_country_codes(args, context),
        )
    if tool_name == "inspect_url":
        return await gsc_tools._inspect_url(
            services,
            context.active_site_url or "",
            page_url=str(args["page_url"]),
            language_code=str(args.get("language_code")) if args.get("language_code") else None,
        )
    if tool_name == "batch_url_inspection":
        return await gsc_tools._batch_url_inspection(
            services,
            context.active_site_url or "",
            urls=list(args.get("urls") or []),
            language_code=str(args.get("language_code")) if args.get("language_code") else None,
        )
    if tool_name == "check_indexing_issues":
        return await gsc_tools._check_indexing_issues(
            services,
            context.active_site_url or "",
            urls=list(args.get("urls") or []),
        )
    if tool_name == "get_sitemaps":
        return await gsc_tools._get_sitemaps(
            services,
            context.active_site_url or "",
            sitemap_index=str(args.get("sitemap_index")) if args.get("sitemap_index") else None,
        )
    raise ValueError(f"Unknown tool: {tool_name}")


def build_services_for_context(
    settings: Settings,
    session_factory: sessionmaker[Session],
    session: Session,
    context: OperationalContext,
) -> ToolServices:
    if context.source_id is None:
        raise PermissionError("Active property has no source configured")
    source = session.get(Source, context.source_id)
    if source is None:
        raise PermissionError("Active source no longer exists")
    if source.status != SourceStatus.active:
        raise PermissionError("Active source is disabled")
    platform = PlatformService(settings)
    return ToolServices(
        session_factory=session_factory,
        policy_service=PolicyService(),
        asset_resolver=AssetResolver(),
        gsc_client=GSCClient(settings, platform.source_credentials(source)),
        audit_service=AuditService(),
    )


def resolve_active_context(
    session: Session,
    platform: PlatformService,
    client: Tenant,
    session_key_value: str,
) -> OperationalContext:
    sites = platform.list_client_sites(session, client.id)
    if not sites:
        raise PermissionError("No GSC assets are linked to this client")
    allowed_urls = {item.site_url for item in sites}
    stored = load_client_context(session, client.id, session_key_value) if len(sites) > 1 else None
    active_site_url = stored.active_site_url if stored and stored.active_site_url in allowed_urls else None
    if not active_site_url:
        active_site_url = client.default_site_url if client.default_site_url in allowed_urls else sites[0].site_url
    context = OperationalContext(
        tenant_id=client.id,
        active_site_url=active_site_url,
        source_id=source_id_for_site(session, client.id, active_site_url),
        resolved_from_site_url=active_site_url,
    )
    hydrate_context_from_policy(session, client.id, context)
    return context


def hydrate_context_from_policy(session: Session, tenant_id: str, context: OperationalContext) -> None:
    if not context.active_site_url:
        return
    policy = session.scalar(
        select(TenantAssetPolicy).where(
            TenantAssetPolicy.tenant_id == tenant_id,
            TenantAssetPolicy.site_url == context.active_site_url,
        )
    )
    context.tenant_id = tenant_id
    context.active_country_codes = list(policy.country_codes or []) if policy is not None else []
    context.source_id = policy.source_id if policy is not None and policy.source_id is not None else context.source_id
    if context.source_id is None:
        context.source_id = source_id_for_site(session, tenant_id, context.active_site_url)


def source_id_for_site(session: Session, tenant_id: str, site_url: str | None) -> int | None:
    if not site_url:
        return None
    asset = session.scalar(
        select(AssetDirectory).where(
            AssetDirectory.tenant_id == tenant_id,
            AssetDirectory.site_url == site_url,
        )
    )
    return asset.source_id if asset is not None else None


def load_client_context(session: Session, tenant_id: str, session_key_value: str) -> OperationalContext | None:
    row = session.scalar(
        select(ClientSessionContext).where(
            ClientSessionContext.tenant_id == tenant_id,
            ClientSessionContext.session_key == session_key_value,
        )
    )
    if row is None:
        return None
    return OperationalContext.model_validate(row.context_json)


def save_client_context(session: Session, tenant_id: str, session_key_value: str, context: OperationalContext) -> None:
    row = session.scalar(
        select(ClientSessionContext).where(
            ClientSessionContext.tenant_id == tenant_id,
            ClientSessionContext.session_key == session_key_value,
        )
    )
    if row is None:
        row = ClientSessionContext(tenant_id=tenant_id, session_key=session_key_value, context_json=context.model_dump())
        session.add(row)
    else:
        row.context_json = context.model_dump()
    session.commit()


def clear_client_context(session: Session, tenant_id: str, session_key_value: str) -> None:
    row = session.scalar(
        select(ClientSessionContext).where(
            ClientSessionContext.tenant_id == tenant_id,
            ClientSessionContext.session_key == session_key_value,
        )
    )
    if row is not None:
        session.delete(row)
        session.commit()


def effective_country_codes(
    args: dict[str, Any],
    context: OperationalContext,
    filters: list[dict[str, Any]] | None = None,
) -> list[str]:
    if bool(args.get("use_global_country_scope") or False):
        return []
    explicit = args.get("country_codes")
    if explicit:
        return normalize_country_codes([str(code) for code in explicit])
    if filters and any(filter_item.get("dimension") == "country" for filter_item in filters):
        return []
    return list(context.active_country_codes or [])


def visible_tools(include_context_switching: bool) -> list[dict[str, Any]]:
    tools = [
        tool("get_active_context", "Return the active GSC property context for this MCP session.", {}),
        tool("get_property_details", "Return Search Console property metadata for the active property.", {}),
        tool(
            "get_search_analytics",
            "Return a compact Search Console performance slice for the active property.",
            {
                "days": {"type": "number"},
                "dimensions": {"type": "array", "items": {"type": "string"}},
                "row_limit": {"type": "number"},
                "country_codes": {"type": "array", "items": {"type": "string"}},
                "use_global_country_scope": {"type": "boolean"},
            },
        ),
        tool(
            "get_advanced_search_analytics",
            "Run an advanced Search Console Search Analytics query for the active property.",
            {
                "start_date": {"type": "string"},
                "end_date": {"type": "string"},
                "dimensions": {"type": "array", "items": {"type": "string"}},
                "row_limit": {"type": "number"},
                "start_row": {"type": "number"},
                "filters": {"type": "array", "items": {"type": "object"}},
                "aggregation_type": {"type": "string"},
                "data_state": {"type": "string"},
                "country_codes": {"type": "array", "items": {"type": "string"}},
                "use_global_country_scope": {"type": "boolean"},
            },
            required=["start_date", "end_date"],
        ),
        tool("get_performance_overview", "Return a high-level Search Console performance summary.", {"days": {"type": "number"}, "country_codes": {"type": "array", "items": {"type": "string"}}, "use_global_country_scope": {"type": "boolean"}}),
        tool(
            "compare_search_periods",
            "Compare two explicit Search Console date ranges.",
            {
                "period1_start": {"type": "string"},
                "period1_end": {"type": "string"},
                "period2_start": {"type": "string"},
                "period2_end": {"type": "string"},
                "dimensions": {"type": "array", "items": {"type": "string"}},
                "row_limit": {"type": "number"},
                "country_codes": {"type": "array", "items": {"type": "string"}},
                "use_global_country_scope": {"type": "boolean"},
            },
            required=["period1_start", "period1_end", "period2_start", "period2_end"],
        ),
        tool(
            "get_search_by_page_query",
            "Return search queries that drove traffic to a specific page.",
            {
                "page_url": {"type": "string"},
                "days": {"type": "number"},
                "row_limit": {"type": "number"},
                "country_codes": {"type": "array", "items": {"type": "string"}},
                "use_global_country_scope": {"type": "boolean"},
            },
            required=["page_url"],
        ),
        tool("inspect_url", "Run a live URL Inspection request.", {"page_url": {"type": "string"}, "language_code": {"type": "string"}}, required=["page_url"]),
        tool("batch_url_inspection", "Run live URL Inspection requests for up to 10 URLs.", {"urls": {"type": "array", "items": {"type": "string"}}, "language_code": {"type": "string"}}, required=["urls"]),
        tool("check_indexing_issues", "Inspect URLs and return indexing issues.", {"urls": {"type": "array", "items": {"type": "string"}}}, required=["urls"]),
        tool("get_sitemaps", "Return the Search Console sitemap summary.", {"sitemap_index": {"type": "string"}}),
    ]
    if include_context_switching:
        return [
            tool("list_my_properties", "List the GSC properties linked to this client.", {}),
            tool(
                "select_my_property",
                "Resolve and activate one of this client's GSC properties from a short query.",
                {"query": {"type": "string"}, "session_id": {"type": "string"}},
                required=["query"],
            ),
            tool("clear_active_context", "Reset active property context back to this client's default.", {}),
            *tools,
        ]
    return tools


def tool(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": required or [],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": name not in {"select_my_property", "clear_active_context"},
            "destructiveHint": False,
            "idempotentHint": name in {"get_active_context", "list_my_properties", "clear_active_context"},
            "openWorldHint": False,
        },
    }


def text_tool_result(value: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(value, default=str)}], "isError": False}


def result(request_id: Any, value: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": value}


def error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def mcp_response(request: Request, payload: dict[str, Any]) -> Response:
    accept = request.headers.get("accept", "")
    if "text/event-stream" in accept:
        return Response(
            f"event: message\ndata: {json.dumps(payload, default=str)}\n\n",
            media_type="text/event-stream",
        )
    return JSONResponse(payload)


def extract_bearer(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return authorization.split(" ", 1)[1].strip() or None


def extract_session_key(
    request: Request,
    body: dict[str, Any],
    args: dict[str, Any],
    auth_mode: str,
    client_slug: str,
) -> str:
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    assert isinstance(params, dict)
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    assert isinstance(meta, dict)
    arg_meta = args.get("_meta") if isinstance(args.get("_meta"), dict) else {}
    assert isinstance(arg_meta, dict)

    from_header = (
        request.headers.get("mcp-session-id")
        or request.headers.get("x-session-id")
        or request.headers.get("x-openai-session")
        or request.headers.get("x-openai-subject")
    )
    from_body = (
        _string(params.get("session_id"))
        or _string(params.get("sessionId"))
        or _string(meta.get("session_id"))
        or _string(meta.get("sessionId"))
        or _string(args.get("session_id"))
        or _string(args.get("sessionId"))
        or _string(arg_meta.get("session_id"))
        or _string(arg_meta.get("sessionId"))
    )
    return from_header or from_body or f"implicit:{auth_mode}:{client_slug}:gsc"


def _string(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None
