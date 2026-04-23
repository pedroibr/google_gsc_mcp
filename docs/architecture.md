# Architecture

## Request flow

### Admin UI

1. Authenticates with `ADMIN_UI_PASSWORD`.
2. Manages clients and Google sources.
3. Syncs source-visible Search Console properties into `asset_directory`.
4. Links one or more assets to a client with per-asset country scopes.
5. Issues bearer or public MCP URLs for each client.

### Direct MCP

1. Receives JSON-RPC MCP requests at `/mcp/gsc/clients/{client_slug}` or `/mcp/gsc/public/{public_token}`.
2. Authenticates the bearer/public token.
3. Derives a stable session key from MCP/OpenAI headers or `_meta.session_id`.
4. Restores active context from `client_session_contexts`.
5. Falls back to the client default asset, then the first linked asset.
6. Builds a GSC client from the active asset source credentials.
7. Applies the active asset country scope unless the tool call overrides it.

### Context switching

`select_my_property` resolves only assets linked to the current client and saves the selected `OperationalContext` by `tenant_id + session_key`. `get_active_context` loads that saved context on later calls with the same session key. `clear_active_context` deletes only that session row.

### Legacy Admin API

`/api/v1` remains available for compatibility when `ADMIN_API_SHARED_SECRET` is configured. The primary flow is the admin UI.
