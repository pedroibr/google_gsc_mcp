# Setup

## Backend environment

- `APP_ENV`
- `DATABASE_URL`
- `GOOGLE_OAUTH_CLIENT_ID`
- `GOOGLE_OAUTH_CLIENT_SECRET`
- `GOOGLE_OAUTH_REFRESH_TOKEN`
- `GOOGLE_OAUTH_SCOPE`
- `WORKER_SHARED_SECRET_SALT`
- `REQUEST_TTL_SECONDS`
- `ADMIN_API_SHARED_SECRET`

## Client worker environment

- `BACKEND_URL`
- `TENANT_ID`
- `WORKER_KEY_ID`
- `WORKER_SECRET`
- optional `INBOUND_AUTH_TOKEN`

## Admin worker environment

- `BACKEND_URL`
- `WORKER_KEY_ID`
- `WORKER_SECRET`
- optional `INBOUND_AUTH_TOKEN`

## Worker session context

- use `list_my_properties` and `select_my_property` in client workers
- use `search_properties`, `select_client_context` and `select_property_context` in admin workers
- use `get_active_context` and `clear_active_context` in both surfaces
