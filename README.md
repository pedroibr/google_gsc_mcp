# Google GSC MCP

Multi-tenant Google Search Console MCP with:

- a private Python MCP server
- client-scoped Cloudflare Workers
- an admin Cloudflare Worker with property-context persistence

## Layout

- `apps/mcp_server/`: FastAPI + FastMCP backend
- `apps/workers/client/`: client-scoped worker
- `apps/workers/admin/`: admin worker with persisted property context
- `docs/`: setup and deployment notes
- `infra/`: deploy examples

## Quick start

### Backend

```bash
cd apps/mcp_server
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

### Workers

```bash
cd apps/workers
npm install
npm run typecheck
```

### Deploy

```bash
cd apps/workers
npm run deploy:admin
npm run deploy:client
```

Both deploy scripts use `--keep-vars`, so Worker names, vars and secrets configured in the Cloudflare dashboard are preserved.

## Operations

- runbook: [docs/runbook.md](/Users/pedroivoborgesraimundo/dev/google_gsc_mcp/docs/runbook.md)
- deploy guide: [docs/deploy.md](/Users/pedroivoborgesraimundo/dev/google_gsc_mcp/docs/deploy.md)
- setup guide: [docs/setup.md](/Users/pedroivoborgesraimundo/dev/google_gsc_mcp/docs/setup.md)
- architecture: [docs/architecture.md](/Users/pedroivoborgesraimundo/dev/google_gsc_mcp/docs/architecture.md)
- Google OAuth: [docs/google-oauth.md](/Users/pedroivoborgesraimundo/dev/google_gsc_mcp/docs/google-oauth.md)

## Security model

- Google OAuth credentials live only in the backend.
- Workers authenticate to the backend with worker-specific secrets and HMAC signatures.
- Client workers never choose arbitrary tenant ids or bypass property allowlists.
- Admin flows operate through an explicit property context resolved from synced properties.
