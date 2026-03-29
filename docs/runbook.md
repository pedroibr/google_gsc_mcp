# Runbook

## Daily operations

1. Sync accessible properties with `sync_accessible_properties`.
2. Create or update client tenants with the admin API or `python -m app.bootstrap`.
3. Verify tenant policies with `python -m app.manage_tenants show-tenant --tenant-id <id>`.
4. Use admin worker to select a tenant or property context before operational tools.
5. Use client workers for tenant-restricted read access.

## Key tools

- `search_properties`
- `select_client_context`
- `select_property_context`
- `list_my_properties`
- `select_my_property`
- `get_active_context`
- `clear_active_context`
- `get_search_analytics`
- `inspect_url`
- `get_sitemaps`
  Returns the Search Console sitemap summary for the active property. It does not parse the raw XML sitemap tree or infer CMS types like posts/pages.
  You can optionally pass a sitemap index URL to list the sitemap entries included inside that index.
