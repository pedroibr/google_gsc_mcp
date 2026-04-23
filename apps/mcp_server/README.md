# MCP Server

FastAPI backend that:

- exposes an admin UI under `/admin`
- stores Google source credentials encrypted at rest
- syncs Search Console assets from each source
- links assets and per-asset country scopes to clients
- exposes direct MCP endpoints under `/mcp/gsc`
- persists client MCP context by `tenant_id + session_key`
- exposes a legacy admin HTTP API under `/api/v1`
