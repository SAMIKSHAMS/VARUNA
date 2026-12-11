# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| 2.3.x (current `main`) | Yes |
| < 2.3 | No — earlier versions exposed the admin outage endpoint without authentication and allowed `*` CORS |

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

- Use GitHub's **private vulnerability reporting** (*Security* tab → *Report a vulnerability*) if it is
  enabled for this repository, or
- contact the maintainer privately through their GitHub profile ([@SAMIKSHAMS](https://github.com/SAMIKSHAMS)).

Include the affected endpoint or module, steps to reproduce, the impact, and the version
(`GET /health` → `version`). Do not include real API keys in the report. You should receive an
acknowledgement within a few days; fixes are released on `main` and recorded in `CHANGELOG.md`.

## Security model (what the code actually enforces)

VARUNA is designed to run as a **local, single-user decision-support tool**. The controls below are
implemented in `Backend/main.py`, `Backend/routes/security.py` and `Backend/services/config.py`:

| Control | Behaviour |
|---|---|
| Network binding | `python main.py` binds to `127.0.0.1` only |
| Admin API | `/api/admin/outage` returns **404** unless `VARUNA_ENABLE_ADMIN_API=true` **and** `VARUNA_ADMIN_TOKEN` are set; then a Bearer token is required (constant-time comparison, **401** otherwise) |
| CORS | Restricted to `VARUNA_CORS_ORIGINS` (default `http://127.0.0.1:8000,http://localhost:8000`); `*` is reported as a configuration warning |
| API docs | `/docs`, `/redoc`, `/openapi.json` are disabled unless `VARUNA_ENABLE_API_DOCS=true` |
| Error responses | HTTP 500 returns a generic message; details go to the server log only |
| Secret redaction | `key=`, `apikey=`, `token=` values are redacted from provider error texts before they are stored or returned |
| Key confinement | Open-Meteo and MapTiler keys stay on the server; MapTiler tiles are proxied so the key never reaches the browser |
| Input bounds | Coordinates, speeds, drafts, route length (≤ 2,000 points), string lengths and vessel overrides are range-checked (HTTP 422) |
| Test-only endpoints | Controlled-cyclone injection (`POST/DELETE /api/hazards/cyclones/controlled`) requires `DEMO_CYCLONE_MODE=true` (403 otherwise) |
| Response headers | `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` |

### Known gaps

- Admin authentication is a single shared token: there is no user management, session handling or rate limiting.
- The voyage monitor trusts the sailed history (`progress`) supplied by the client.
- The backend is not hardened for exposure to the public internet. If you deploy it beyond `localhost`,
  put it behind a reverse proxy with TLS, authentication and rate limiting.

## Secrets handling

- Configuration is read from environment variables or an optional `.env` file (repository root or `Backend/`).
- `.env` and `.env.*` are git-ignored; only [`.env.example`](.env.example) (placeholders, no values) is committed.
- **No API key is required to run VARUNA.** Optional keys: `OPEN_METEO_API_KEY` (commercial tier),
  `MAPTILER_API_KEY` (MapTiler basemap), `VARUNA_ADMIN_TOKEN` (admin endpoints, use ≥ 16 random characters).
- `GET /api/providers` lists which `.env` files were loaded by file name, never server paths or key values.

## Safety notice

VARUNA is a research and decision-support prototype. It is **not a certified navigation system** and must
not be used for navigation. Its datasets (Natural Earth, GEBCO, Open-Meteo, GDACS) are not navigational
charts or official warning services.
