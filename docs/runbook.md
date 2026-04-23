# Runbook

## Daily operations

1. Open `/admin`.
2. Sync each active Google source after permissions or account changes.
3. Link imported GSC assets to the right client.
4. Configure country codes per linked asset when a client should default to market-scoped data.
5. Rotate or copy the client bearer token if access needs to be refreshed.
6. Use `get_active_context` to verify the active site and country scope during MCP sessions.

## Key tools

- `list_my_properties`
- `select_my_property`
- `get_active_context`
- `clear_active_context`
- `get_search_analytics`
- `get_advanced_search_analytics`
- `get_performance_overview`
- `compare_search_periods`
- `get_search_by_page_query`
- `inspect_url`
- `batch_url_inspection`
- `check_indexing_issues`
- `get_sitemaps`

`get_sitemaps` returns the Search Console sitemap summary for the active property. It does not parse the raw XML sitemap tree or infer CMS types like posts/pages.
