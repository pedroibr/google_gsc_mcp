# Admin API

Base path:

- `/api/v1`

## Authentication

Accepted headers:

- `Authorization: Bearer <ADMIN_API_SHARED_SECRET>`
- `X-Admin-Api-Key: <ADMIN_API_SHARED_SECRET>`

## Endpoints

### `POST /api/v1/client-tenants/upsert`

Required fields:

- `tenant_id`
- `tenant_slug`
- `tenant_name`
- `worker_key_id`
- `worker_secret`
- `allowed_site_urls`

Optional fields:

- `default_site_url`

### `GET /api/v1/tenants`

List tenants.

### `GET /api/v1/tenants/{tenant_id}`

Show tenant details.

### `DELETE /api/v1/tenants/{tenant_id}`

Delete tenant, policies, worker credentials and audit rows.
