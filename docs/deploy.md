# Deploy

## Railway backend

Create one Railway project with:

- one service using the root `Dockerfile`
- one Postgres database

The Dockerfile starts `uvicorn` on Railway's `PORT` variable, falling back to `8080` locally.

Required variables:

- `APP_ENV=production`
- `DATABASE_URL=${{Postgres.DATABASE_URL}}`
- `APP_BASE_URL=https://<public-backend-url>`
- `ADMIN_UI_PASSWORD=<admin-login-password>`
- `ADMIN_SESSION_SECRET=<random-long-secret>`
- `CLIENT_TOKEN_SALT=<random-long-secret>`
- `CREDENTIALS_ENCRYPTION_KEY=<random-long-secret>`

Optional:

- `ADMIN_API_SHARED_SECRET=<shared-secret-for-/api/v1>`

## Onboarding

Use `/admin` after deploy:

1. Create a Google source.
2. Sync accessible GSC properties.
3. Create a client.
4. Link assets and configure per-asset country codes.
5. Rotate a bearer token.

Authenticated MCP URL:

```text
https://<backend>/mcp/gsc/clients/<client-slug>
```
