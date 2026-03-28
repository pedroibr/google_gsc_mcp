# Deploy

## Railway backend

Create one Railway project with:

- one service pointing to `apps/mcp_server`
- one Postgres database

Start command:

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Required variables:

- `APP_ENV=production`
- `DATABASE_URL=${{Postgres.DATABASE_URL}}`
- `GOOGLE_OAUTH_CLIENT_ID=<oauth-client-id>`
- `GOOGLE_OAUTH_CLIENT_SECRET=<oauth-client-secret>`
- `GOOGLE_OAUTH_REFRESH_TOKEN=<oauth-refresh-token>`
- `WORKER_SHARED_SECRET_SALT=<random-long-secret>`
- `ADMIN_API_SHARED_SECRET=<shared-secret-for-/api/v1>`

## Bootstrap

Client tenant:

```bash
railway ssh -- python -m app.bootstrap \
  --tenant-id tenant_luis \
  --tenant-slug luis \
  --tenant-name "Luis SEO" \
  --allowed-site-urls "sc-domain:luis.com,https://www.luis.com/" \
  --default-site-url sc-domain:luis.com \
  --worker-type client \
  --worker-key-id worker-client-luis \
  --worker-secret <random-secret>
```

Admin worker:

```bash
railway ssh -- python -m app.bootstrap \
  --worker-type admin \
  --worker-key-id worker-admin-main \
  --worker-secret <random-secret>
```

## Cloudflare workers

Deploy one client worker per tenant and one admin worker.
