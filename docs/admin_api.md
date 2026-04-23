# Admin API

The primary administration flow is `/admin`. This API remains available for legacy provisioning when `ADMIN_API_SHARED_SECRET` is configured.

Base path:

- `/api/v1`

## Authentication

Accepted headers:

- `Authorization: Bearer <ADMIN_API_SHARED_SECRET>`
- `X-Admin-Api-Key: <ADMIN_API_SHARED_SECRET>`

## Endpoints

### `POST /api/v1/client-tenants/upsert`

Legacy tenant upsert endpoint. The UI-based flow should be preferred for new clients because it links assets from synced sources and supports per-asset country scopes.

### `GET /api/v1/tenants`

List tenants.

### `GET /api/v1/tenants/{tenant_id}`

Show tenant details.

### `DELETE /api/v1/tenants/{tenant_id}`

Delete tenant, policies, legacy credentials and audit rows.
