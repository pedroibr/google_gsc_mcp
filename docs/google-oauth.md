# Google OAuth

Use a Google Cloud OAuth client plus a refresh token from your admin Google account.

Required values:

- `GOOGLE_OAUTH_CLIENT_ID`
- `GOOGLE_OAUTH_CLIENT_SECRET`
- `GOOGLE_OAUTH_REFRESH_TOKEN`

Recommended scope:

- `https://www.googleapis.com/auth/webmasters`

The backend refreshes short-lived access tokens automatically and uses the authenticated Google account to list and query Search Console properties.
