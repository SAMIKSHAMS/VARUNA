# VARUNA — Setup and Troubleshooting

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.11+ (tested with 3.13) | backend, tests, validation suite |
| pip | recent | installs `Backend/requirements.txt` |
| Web browser | current Edge, Chrome or Firefox | the frontend is served by the backend |
| Internet access | optional | live weather (Open-Meteo) and cyclones (GDACS); without it use `DEMO_MODE=true` |
| Node.js | optional | only for `Frontend/tools/check_dom_ids.js` |
| Edge / Chrome | optional | headless UI test (`scripts/ui_e2e.py`) and PDF rendering of the validation report |

There is **no frontend build step** and no Node.js dependency: `Frontend/index.html` is served as is.
No API key is required.

## Installation

### Windows (one-click)

Double-click `run_varuna.bat` in the repository root. It checks for Python, installs
`Backend/requirements.txt` if any dependency is missing, starts the backend and opens
<http://127.0.0.1:8000/> once `/health` responds.

### Manual (Windows, macOS, Linux)

```bash
git clone https://github.com/SAMIKSHAMS/VARUNA.git
cd VARUNA

python -m venv .venv
# Windows PowerShell:  .venv\Scripts\Activate.ps1
# Windows cmd:         .venv\Scripts\activate.bat
# macOS / Linux:       source .venv/bin/activate

pip install -r Backend/requirements.txt          # runtime
pip install -r Backend/requirements-dev.txt      # optional: validation graphs, browser end-to-end test,
                                                 #   screenshot capture (websocket-client, matplotlib)

cd Backend
python main.py                                   # API + frontend on http://127.0.0.1:8000
```

Set `PORT` to use another port (e.g. `PORT=8080 python main.py`; cmd and PowerShell syntax under
[Configuration](#configuration)) and open <http://127.0.0.1:8080/>. The bundled UI calls the API on its own
origin, so `VARUNA_CORS_ORIGINS` needs the new origin only when a page served from somewhere else calls the
API. `run_varuna.bat` always uses port 8000.

### Reproducible dependency versions

`requirements.txt` lists minimum versions, so a new install picks up the newest compatible releases.
`Backend/constraints.txt` pins the exact set that passed every test suite and end-to-end check on
2026-12-11. Use it to reproduce that environment (Python 3.12 or newer; some pinned wheels are not built
for 3.11):

```bash
pip install -r Backend/requirements.txt -c Backend/constraints.txt
pip install -r Backend/requirements-dev.txt -c Backend/constraints.txt     # with the test tooling
```

On Python 3.11, install without the constraints file and pip selects compatible versions; CI tests this
combination.

## Configuration

All settings are optional. Copy the template and edit it:

```bash
cp .env.example .env            # Windows: copy .env.example .env
```

`.env` is read from the repository root and from `Backend/`; real environment variables take precedence.
`.env` is git-ignored — never commit it. Every variable is documented in [`.env.example`](../.env.example);
the most important ones:

| Variable | Default | Purpose |
|---|---|---|
| `DEMO_MODE` | `false` | No external calls; deterministic synthetic weather and scripted cyclones, labelled **DEMO** everywhere |
| `PORT` | `8000` | Port for `python main.py` (listens on 127.0.0.1 only) |
| `DEMO_CYCLONE_MODE` | `false` | Keep live data but allow injected test cyclones (labelled CONTROLLED); `DEMO_MODE=true` enables them too |
| `OPEN_METEO_API_KEY` | empty | Optional commercial Open-Meteo key (free tier used otherwise) |
| `VARUNA_MAP_TILE_PROVIDER` | `esri` | `esri` \| `osm` \| `maptiler` (needs `MAPTILER_API_KEY`) \| `offline` |
| `VARUNA_CORS_ORIGINS` | `http://127.0.0.1:8000,http://localhost:8000` | Browser origins allowed to call the API |
| `VARUNA_ENABLE_API_DOCS` | `false` | Enables `/docs`, `/redoc`, `/openapi.json` |
| `VARUNA_ENABLE_ADMIN_API`, `VARUNA_ADMIN_TOKEN` | off / empty | Admin outage simulation (testing only) |
| `VARUNA_CACHE_DIR` | `Backend/data/cache` | Forecast / cyclone disk cache |
| `VARUNA_LAND_MASK_PATH` | `Backend/data/coastline/land_50m_indian_ocean.json` | Coastline dataset |
| `VARUNA_SCORE_W_*`, `VARUNA_PRICE_*`, `VARUNA_UKC_*` | see template | Model assumptions (weights, fuel prices, under-keel clearance) |

Setting a variable for one run:

```text
set DEMO_MODE=true && python main.py                  (Windows cmd)
$env:DEMO_MODE="true"; python main.py                 (PowerShell)
DEMO_MODE=true python main.py                         (bash)
```

Configuration problems are logged at start-up and listed at `GET /api/providers`.

## Offline operation

- `DEMO_MODE=true` removes all external weather and cyclone calls.
- Leaflet and Tailwind load from CDNs with offline copies in `Frontend/vendor/` used automatically when the
  CDN is unreachable. Web fonts come from Google Fonts; offline the browser falls back to system fonts.
- `VARUNA_MAP_TILE_PROVIDER=offline` (or an unreachable tile server) draws the bundled Natural Earth
  coastline (`/api/land`) instead of a tiled basemap.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `python` not found / `run_varuna.bat` says Python is not installed | Python missing or not on `PATH` | Install Python 3.11+ and tick *Add python.exe to PATH*, or use `py -3 main.py` |
| `Activate.ps1 cannot be loaded because running scripts is disabled on this system` | PowerShell execution policy blocks the virtual-environment script | Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` (this window only) and activate again, or use cmd with `.venv\Scripts\activate.bat` |
| `ModuleNotFoundError: fastapi` (or shapely, scipy …) | dependencies not installed in the active environment | Activate the virtual environment and run `pip install -r Backend/requirements.txt` |
| `[Errno 10048]` / *address already in use* | another process (for example an earlier VARUNA window) uses port 8000 | Stop it (find it with `netstat -ano \| findstr :8000` on Windows, `lsof -i :8000` on macOS / Linux), or start with `PORT=8001` and open <http://127.0.0.1:8001/> |
| Routing returns **HTTP 503**, `/health` shows `"routing_available": false` | coastline dataset missing or unreadable (fail-safe: no route without a land check) | Restore `Backend/data/coastline/land_50m_indian_ocean.json` or set `VARUNA_LAND_MASK_PATH` |
| Depth status always `UNVERIFIED` | GEBCO file `Backend/data/bathymetry/gebco2020_indian_ocean.npz` missing | Restore it from the repository |
| UI shows *Live data unavailable* / `RATE_LIMITED` | Open-Meteo free-tier limit (HTTP 429) or no internet | Wait for the call budget to refill (first request for a new region can take up to about a minute); check `/api/status`; or run with `DEMO_MODE=true`. Background: [ARCHITECTURE.md §10](ARCHITECTURE.md#10-weather-data-pipeline-and-rate-limiting) |
| Data labelled `CACHED` or `STALE` | provider failing; older forecast reused (values withheld after 24 h) | Check connectivity and `/api/providers`; data become `LIVE` again after recovery |
| API calls blocked when opening `Frontend/index.html` from disk | CORS: only `VARUNA_CORS_ORIGINS` may call the API | Use the backend URL <http://127.0.0.1:8000/> instead of the file |
| Map tiles missing | tile provider unreachable or MapTiler selected without a key | Check the start-up log; set `MAPTILER_API_KEY` or use `esri` / `offline` |
| HTTP 422 on route calculation | speed / draft outside the vessel class range, departure outside now − 1 h … now + 9 days, or no water-only route | Read `detail` in the response; ranges come from `GET /api/vessels` |
| `test_api_security.py` fails to start servers | ports 8031 / 8032 in use | Free the ports and re-run |
| `UnicodeEncodeError: 'charmap' codec can't encode character` from a test or script on Windows | output piped or redirected to a file uses the legacy code page (cp1252); reports contain characters such as `→` | Set `PYTHONIOENCODING=utf-8` for that run (CI does the same) |
| `scripts/ui_e2e.py`: `No module named websocket` | dev dependency missing | `pip install -r Backend/requirements-dev.txt` |
| `/docs` returns 404 | interactive API docs are disabled by default | Set `VARUNA_ENABLE_API_DOCS=true` |
| `POST /api/hazards/cyclones/controlled` returns 403 | controlled scenarios disabled | Start with `DEMO_CYCLONE_MODE=true` |
