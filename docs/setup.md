# Setup

## Backend environment

- `APP_ENV`
- `DATABASE_URL`
- `APP_BASE_URL=https://<public-backend-url>`
- `ADMIN_UI_PASSWORD`
- `ADMIN_SESSION_SECRET`
- `CLIENT_TOKEN_SALT`
- `CREDENTIALS_ENCRYPTION_KEY`
- optional `ADMIN_API_SHARED_SECRET` for the legacy `/api/v1` API

## Admin UI flow

1. Start the backend and open `/admin`.
2. Create a source with Google OAuth client id, client secret, and refresh token.
3. Sync the source to import accessible Search Console properties.
4. Create a client.
5. Link one or more GSC assets to the client.
6. Set comma-separated ISO alpha-3 country codes per linked asset when needed.
7. Rotate the client bearer token and use the authenticated MCP URL.

## MCP context

- Clients with one linked asset only see analysis tools.
- Clients with multiple linked assets also see `list_my_properties`, `select_my_property`, and `clear_active_context`.
- Active context is persisted by client and MCP session key.
- `get_active_context` returns the active site, source id, and active country codes.
