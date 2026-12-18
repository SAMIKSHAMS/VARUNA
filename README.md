<div align="center">

# VARUNA – A Ship Routing System

**Weather-, cyclone- and depth-aware voyage planning and voyage-safety decision support for the Indian Ocean**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Leaflet](https://img.shields.io/badge/Leaflet-1.9.4-199900?logo=leaflet&logoColor=white)](https://leafletjs.com/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-CDN-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![Version](https://img.shields.io/badge/version-2.3.0-informational)](CHANGELOG.md)
[![CI](https://github.com/SAMIKSHAMS/VARUNA/actions/workflows/ci.yml/badge.svg)](https://github.com/SAMIKSHAMS/VARUNA/actions/workflows/ci.yml)
[![Status](https://img.shields.io/badge/status-research_prototype-orange)](#capabilities-and-limitations)
[![Not for navigation](https://img.shields.io/badge/not_for-navigation-critical)](#safety-notice)

</div>

> [!WARNING]
> <a id="safety-notice"></a>**Decision-support prototype — not a certified navigation system. Not for navigation.**
> Land mask: Natural Earth 1:50m. Depths: GEBCO 2020 grid. Weather: Open-Meteo model data. Cyclones: GDACS.
> None of these is a navigational chart or an official warning service (official North Indian Ocean
> warnings: IMD RSMC New Delhi). VARUNA reports what it could not verify instead of assuming safety; it
> makes no accuracy or certification claims.

<p align="center">
  <img src="docs/screenshots/01_route_planning.png" alt="VARUNA planning a Chennai to Singapore voyage: recommended, safest, fastest and fuel-efficient candidates on the map with distance, ETA, fuel, safety score, CII and route comparison cards" width="100%">
</p>

## Table of contents

- [Overview](#overview)
- [Problem statement](#problem-statement)
- [Proposed solution](#proposed-solution)
- [Key features](#key-features)
- [Screenshots](#screenshots)
- [System architecture](#system-architecture)
- [Technology stack](#technology-stack)
- [Routing algorithms and methodology](#routing-algorithms-and-methodology)
- [Data sources](#data-sources)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [API overview](#api-overview)
- [Testing and validation](#testing-and-validation)
- [Capabilities and limitations](#capabilities-and-limitations)
- [Future enhancements](#future-enhancements)
- [Documentation](#documentation)
- [Contributors](#contributors)
- [License and data attribution](#license-and-data-attribution)

## Overview

VARUNA plans voyages between **26 Indian Ocean ports** for **seven vessel classes**. It uses forecast
weather read at the time the ship reaches each waypoint, live tropical-cyclone advisories, gridded
bathymetry, and a vessel performance model. It produces candidate routes, an explained recommendation, an
indicative voyage carbon intensity (IMO CII), and a voyage simulator that re-checks the route en route and
reroutes when a hazard appears.

The system consists of a **FastAPI backend** (routing engine, voyage model, data services) and a
**single-page Leaflet frontend** served by the same process. It runs locally with **no API keys**.

## Problem statement

Commercial voyage planning in the Indian Ocean has to balance several factors that change over time and
interact with one another:

- **Weather and sea state** change along the route. The conditions that matter are those *at the time the
  ship arrives* at each point, not the conditions at departure.
- **Tropical cyclones** in the Bay of Bengal and Arabian Sea move and intensify during a voyage, and a
  route that is safe at planning time may not stay safe.
- **Depth constraints** (straits, shelves, port approaches) depend on the vessel's draft and the required
  under-keel clearance.
- **Fuel, cost and emissions** depend on speed, sea state, currents and the track. The IMO Carbon
  Intensity Indicator (CII) regime makes those emissions a regulatory concern.

A shortest-distance route ignores these factors. A planning tool that silently fills missing data with
assumptions can also present a dangerous route as safe.

## Proposed solution

VARUNA treats route planning as a **time-dependent, multi-criteria search with explicit data provenance**:

1. Builds a **land-checked routing graph** of corridor waypoints, offshore lanes and an open-sea lattice.
2. Runs **four weighted A\* searches** (fastest, fuel-efficient, balanced, safest). Their edge costs use
   forecasts, cyclone positions *at the passing time*, coastal and piracy exposure, currents and depth.
3. Evaluates every distinct candidate with **one voyage model**: wave-added resistance → speed loss →
   current → speed over ground → ETA → fuel → CO₂ / CII. It also runs safety, cyclone-exposure and
   depth analyses.
4. Labels routes from the **metrics they actually achieve** and recommends one using a documented
   weighted score.
5. **Monitors the voyage**: it re-checks the remaining segments against the latest hazards and decides
   whether to continue, reroute, slow-steam or divert to a port of refuge.
6. **Never fabricates safety.** Missing weather is `null`, unknown depth is `UNVERIFIED`, a missing
   coastline disables routing (HTTP 503), and every value is labelled LIVE, CACHED, STALE, DEMO or
   NO DATA.

## Key features

| Area | Implementation |
|---|---|
| **Weather** | Open-Meteo Marine (waves, swell, period, currents) + Forecast (wind, gusts, rain, visibility, pressure), **hourly, read at each waypoint's ETA**, every response validated (units, lengths, types). Marine data run 240 h from 00:00 UTC today; later points are labelled *beyond horizon* and never filled with other data. |
| **Cyclones** | GDACS tropical-cyclone feed (JTWC/NOAA advisories). Track + 34/50/64-kt wind-radii polygons per forecast time, uncertainty cone, observed history; intensity per fix from the radii class. Cross-checked against JTWC and IBTrACS. |
| **Vessels** | 7 classes (container, bulk, Aframax tanker, VLCC, general cargo, LNG, LPG) with documented, overridable defaults (`Backend/data/vessel_profiles.json`). |
| **Voyage model** | Ordered speed through water → wave added resistance → speed loss → current → speed over ground → ETA → fuel. One model feeds the dashboard, alternatives, simulator and rerouting. |
| **Routing** | 4 weighted-cost A* searches over a land-checked graph (~350 nodes). Distinct geometries are analysed fully; labels come from computed metrics; the recommendation comes from a documented score. |
| **Draft** | Required depth = draft + UKC, checked against GEBCO 2020 (15″–2′ subsets) in open water and the Malacca lanes; port approaches, the Singapore Strait and other narrow channels are reported *unverified*. River ports (Kolkata) are flagged: the inland transit is excluded. |
| **CII** | IMO constants verified against MEPC.352/353/354(78) and the 2023–2030 reduction factors; shown as an **indicative single-voyage** figure, not an IMO rating. |
| **Rerouting** | `/api/voyage/monitor` re-checks future segments at their ETAs for cyclone **and weather-only** hazards (hours at/above the vessel's Hs / wind limits); threshold rules choose continue / reroute / slow-steam / divert to a port of refuge. Re-planned tracks within 25 km (Hausdorff) of the current track never count as a new route (no oscillation). |
| **Data status** | LIVE / CACHED / DEGRADED / RATE_LIMITED / UNAVAILABLE / LOCAL / STATIC per provider (`/api/providers`), with retrieval time, data age, forecast horizon, call budget and schema-issue counts. |
| **Resilience** | Client-side call budget, bounded retries, circuit breaker, `Retry-After` handling, disk cache with age labels, secret redaction, demo and offline modes. |
| **User interface** | Interactive map with route comparison, cyclone tracks and wind radii, waypoint risk markers, voyage simulator (1x/2x/5x), turn-by-turn directions, CII panel, data-source panel, unit toggles, voyage-plan JSON export, colour-blind-conscious palette. |

## Screenshots

Captured from VARUNA 2.3.0 with **live data** on 2026-12-11 (Chennai → Singapore, container ship, 18 kn,
14.5 m draft) by [`Backend/scripts/capture_screenshots.py`](Backend/scripts/capture_screenshots.py). Details and
all ten views: [docs/screenshots/](docs/screenshots/README.md).

| Dynamic rerouting — diversion to a port of refuge | Voyage simulator under way |
|---|---|
| ![Voyage rerouted after a severe controlled cyclone ahead of the vessel: diversion to Port Blair with new directions](docs/screenshots/08_dynamic_rerouting.png) | ![Voyage simulator playing back the planned voyage with sea state and hazards ahead](docs/screenshots/07_voyage_simulator.png) |

| Indicative voyage CII and CO₂ | Forecast at each waypoint ETA |
|---|---|
| ![Indicative voyage carbon intensity with attained and required CII, band and CO2](docs/screenshots/02_cii_rating.png) | ![Model forecast for every waypoint at the time the ship reaches it](docs/screenshots/04_weather_forecast.png) |

| Decision explanation and data-source status | Offline coastline basemap |
|---|---|
| ![Why these routes were chosen, with live provider status and data freshness](docs/screenshots/06_decision_and_data.png) | ![Automatic fallback to the bundled Natural Earth coastline when tile servers are unreachable](docs/screenshots/10_offline_basemap.png) |

The 2026-10-11 screenshots of the browser end-to-end test are kept unchanged as test evidence in
[`docs/evidence/`](docs/evidence/).

## System architecture

```mermaid
flowchart TB
    browser(["Browser — Frontend/index.html<br/>Leaflet map · voyage simulator · dashboards"])

    subgraph backend["FastAPI backend — Backend/main.py (127.0.0.1:8000)"]
        direction TB
        api["HTTP layer — routes/<br/>route_api · voyage_api · info_api · system_api · security"]
        rs["services/routing_service<br/>candidates → analysis → selection"]
        mon["services/voyage_monitor<br/>dynamic rerouting"]
        eng["routing_engine/engine<br/>land-checked graph + time-dependent weighted A*"]
        vm["services/voyage_model<br/>speed loss · currents · SOG · ETA · fuel"]
        anl["safety_engine · services/bathymetry · routing_engine/cii_calculator<br/>risk · draft/UKC · indicative CII"]
        data["services/weather_service · services/cyclone_service · services/net<br/>cell cache · call budget · retries · circuit breaker · provenance"]
    end

    ds[("Bundled data<br/>Natural Earth 1:50m · GEBCO 2020<br/>vessel profiles · port registry")]
    ext["External providers<br/>Open-Meteo · GDACS · JTWC/IBTrACS"]

    browser -- "same-origin JSON" --> api
    api --> rs
    api --> mon
    mon --> rs
    rs --> eng
    rs --> vm
    rs --> anl
    eng --> data
    vm --> data
    eng --> ds
    anl --> ds
    data --> ext
```

The backend builds the coastline polygons, the distance-to-coast field and the routing graph once at
start-up. It then warms the forecast cache in throttled batches that stay inside the provider's rate
limit. Every route type (recommended, safest, fastest, fuel-efficient) and every rerouting decision goes
through the same analysis pipeline.

➡️ Full component diagrams, the request sequence and the rerouting flow: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**

## Technology stack

| Layer | Technology | Used for |
|---|---|---|
| Backend framework | [FastAPI](https://fastapi.tiangolo.com/) · [Uvicorn](https://www.uvicorn.org/) · [Pydantic v2](https://docs.pydantic.dev/) | REST API, request validation, static frontend serving |
| Geometry | [Shapely 2](https://shapely.readthedocs.io/) | Land mask, segment–land intersection, cyclone wind-radii polygons |
| Numerics | [NumPy](https://numpy.org/) · [SciPy](https://scipy.org/) (`ndimage`) | Bathymetry grids, distance-to-coast field |
| HTTP client | [Requests](https://requests.readthedocs.io/) | Open-Meteo, GDACS, JTWC, IBTrACS (via a resilient wrapper) |
| Frontend | HTML5 + vanilla JavaScript, [Leaflet 1.9.4](https://leafletjs.com/), [Tailwind CSS](https://tailwindcss.com/) | Single-page app; offline copies in `Frontend/vendor/` |
| Data | Natural Earth 1:50m, GEBCO 2020 (`.npz` subsets), JSON vessel profiles | Bundled reference data |
| Validation tooling | Matplotlib, headless Edge/Chrome (DevTools protocol, `websocket-client`) | Validation graphs, PDF reports, browser end-to-end test |

## Routing algorithms and methodology

| Component | Method | Source |
|---|---|---|
| Route search | Weighted **A\*** on a land-checked graph (corridors, offshore lanes, 2.5° open-sea lattice); admissible and consistent heuristic `(1 − flow_w·0.4) × great-circle distance`; O((V+E) log V) per search | `routing_engine/engine.py` |
| Edge cost | `d·(1 + hazard_w·coastal + piracy_w·piracy + storm_w·heavy) × flow × cyclone`; cyclone term evaluated at the ship's passing time; edges shallower than draft + UKC for ≥ 20 km removed | `routing_engine/engine.py` |
| Candidate profiles | fastest · fuel-efficient · balanced · safest — each generates a candidate; every distinct geometry gets the full analysis | `services/routing_service.py` |
| Labels | Fastest = min ETA · Fuel-efficient = min fuel · Safest = min (route risk + 1.25 × cyclone risk-hours) · Recommended = min `J = 0.30·(T/Tmin−1)·100 + 0.30·(C/Cmin−1)·100 + 0.40·(R−Rmin) + 0.25·(E−Emin)` among feasible candidates | `services/routing_service.py` |
| Voyage model | Added resistance `m = 1 + (0.02 + 0.04·w)·Hs^1.5`; speed loss `STW = v·m^(-1/3)`; voluntary reduction to 0.75× above limits; `SOG = STW + current·cos(Δ)`; fuel by the cube law + Admiralty 2/3 law; iterated ETA ↔ forecast coupling | `services/voyage_model.py` |
| Safety | Weighted waypoint risk (waves, wind, cyclone, current, depth, coast, piracy); `max(weighted avg, 0.85 × worst critical factor)` | `safety_engine/safety_risk.py` |
| Cyclone risk | 100 / 88 / 72 inside the 64 / 50 / 34-kt radii; mariner's 1-2-3 rule (100/200/300 NM at 24/48/72 h) outside | `services/cyclone_service.py` |
| Draft / UKC | Required depth = draft + max(2 m, 20 % of draft); ≥ 3.5 m UKC in the Straits of Malacca & Singapore; unknown depth → `UNVERIFIED` | `services/bathymetry.py` |
| Emissions | IMO operational CII per MEPC.352/353/354(78) with 2023–2030 reduction factors (indicative, per voyage) | `routing_engine/cii_calculator.py` |
| Rerouting | Severe / mild / weather-only hazard rules, ports of refuge, slow steaming, 25 km Hausdorff anti-oscillation | `services/voyage_monitor.py` |

The routes are optimal only for each weighted cost on this graph. They are **not** global or Pareto
optima. The earlier NSGA-II and grid-A* prototypes are kept for reference in `legacy/` and are not used.
Every formula, assumption and constant is documented in **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**
and classified in [docs/FORMULA_VALIDATION.md](docs/FORMULA_VALIDATION.md).

## Data sources

Full audit with test evidence: [`docs/API_AUDIT.md`](docs/API_AUDIT.md). Live status: `GET /api/providers`
(also shown in the UI under *Decision & Data*).

| Source | Kind | Key | Used for |
|---|---|---|---|
| [Open-Meteo Marine API](https://open-meteo.com/en/docs/marine-weather-api) | live API | none (optional commercial key) | waves, swell, wave period, wind-sea, currents |
| [Open-Meteo Forecast API](https://open-meteo.com/en/docs) | live API | none (optional) | wind, gusts, precipitation, visibility, MSL pressure |
| [GDACS](https://www.gdacs.org/) | live API | none | cyclone position, forecast track, 34/50/64-kt radii, uncertainty cone |
| [JTWC RSS](https://www.metoc.navy.mil/jtwc/jtwc.html) + [NOAA IBTrACS ACTIVE](https://www.ncei.noaa.gov/products/international-best-track-archive) | live feed / provisional dataset | none | cross-check of active Indian Ocean storms (not used for risk) |
| [GEBCO 2020](https://www.gebco.net/) (NOAA ERDDAP subset, bundled) | dataset | none | draft / UKC checks (indicative) |
| [Natural Earth](https://www.naturalearthdata.com/) 1:50m (bundled) | dataset | none | land mask, coast distance, offline basemap |
| Esri Dark Gray Canvas tiles | client tiles | none (Esri terms apply) | basemap; falls back to the offline coastline |
| MapTiler | client tiles (proxied) | `MAPTILER_API_KEY` | optional basemap; key stays on the server |
| IMD RSMC New Delhi | HTML/PDF bulletins | — | linked only: no machine-readable feed |
| Vessel profiles, IMO CII constants, fuel prices, port registry | static tables | — | documented assumptions / verified constants |

## Project structure

```text
VARUNA/
├── Backend/
│   ├── main.py                  FastAPI app: start-up, CORS, error handling, static frontend
│   ├── requirements.txt         runtime dependencies
│   ├── requirements-dev.txt     validation graphs + browser end-to-end test
│   ├── constraints.txt          optional pinned, verified dependency set
│   ├── routes/                  HTTP layer (schemas.py = request/response models, security.py = admin auth)
│   ├── services/                routing pipeline, voyage model, weather, cyclones, bathymetry, rerouting, config
│   ├── routing_engine/          route graph + A*, land mask, coast clearance, wave penalty, IMO CII
│   ├── safety_engine/           safety risk model, recommendations, ports of refuge
│   ├── data/                    coastline/, bathymetry/, vessel profiles, demo cyclones (cache/ is git-ignored)
│   ├── tests/                   script-runnable test suites (no pytest needed)
│   └── scripts/                 validation suite (E0–E12), HTTP and browser end-to-end checks, screenshot capture
├── Frontend/
│   ├── index.html               the single-page application
│   ├── vendor/                  offline copies of Leaflet and Tailwind
│   └── tools/                   check_dom_ids.js, ui_sync_check.html (browser regression check)
├── docs/                        architecture, API, setup, testing, validation reports and findings, evidence,
│                                screenshots, technical PDF
├── legacy/                      archived prototypes (not imported by the application)
├── .github/                     CI workflows, Dependabot, CI helper scripts, issue and pull-request templates
├── .env.example                 configuration template (no secrets; no key required)
├── run_varuna.bat               one-click launcher for Windows
├── CHANGELOG.md · CONTRIBUTING.md · SECURITY.md · THIRD_PARTY_NOTICES.md
└── README.md
```

## Getting started

### Prerequisites

- **Python 3.11+** (tested with 3.13) and pip
- A current web browser (Edge, Chrome or Firefox)
- Internet access for live weather and cyclone data (optional — use `DEMO_MODE=true` offline)
- No API keys, no Node.js and no frontend build step are required

### Installation

```bash
git clone https://github.com/SAMIKSHAMS/VARUNA.git
cd VARUNA

python -m venv .venv
# Windows: .venv\Scripts\activate      macOS / Linux: source .venv/bin/activate

pip install -r Backend/requirements.txt
cp .env.example .env            # optional (Windows: copy .env.example .env)
```

**Backend:** the dependencies above are all it needs. To reproduce the exact, verified dependency set (Python
3.12+), add the constraints file: `pip install -r Backend/requirements.txt -c Backend/constraints.txt`.
**Frontend:** nothing to install. `Frontend/index.html` is served by the backend, and offline copies of
Leaflet and Tailwind are bundled in `Frontend/vendor/`.

### Run locally

**Windows:** double-click `run_varuna.bat`. It installs missing dependencies, starts the backend and
opens <http://127.0.0.1:8000/>.

**Any platform:**

```bash
cd Backend
python main.py                  # API + frontend on http://127.0.0.1:8000
```

Demo mode makes no external calls. Weather is synthetic and cyclones are scripted, and both are labelled
**DEMO** everywhere:

```text
set DEMO_MODE=true && python main.py                  (Windows cmd)
$env:DEMO_MODE="true"; python main.py                 (PowerShell)
DEMO_MODE=true python main.py                         (bash)
```

`DEMO_CYCLONE_MODE=true` keeps live data but enables injected test cyclones (labelled CONTROLLED).

Detailed platform notes and a troubleshooting table: **[docs/SETUP.md](docs/SETUP.md)**.

## Configuration

All settings are optional and documented in [`.env.example`](.env.example). `.env` is read from the
repository root or `Backend/`, real environment variables take precedence, and the file is git-ignored.
Configuration problems are logged at start-up and listed at `/api/providers`.

| Group | Variables |
|---|---|
| Modes | `DEMO_MODE`, `DEMO_CYCLONE_MODE` |
| Server | `PORT` (default 8000; the server listens on 127.0.0.1 only) |
| API security | `VARUNA_ENABLE_ADMIN_API`, `VARUNA_ADMIN_TOKEN`, `VARUNA_CORS_ORIGINS`, `VARUNA_ENABLE_API_DOCS` |
| Weather provider | `OPEN_METEO_API_KEY`, `VARUNA_OM_BUDGET_PER_*`, `VARUNA_FORECAST_TTL_S`, `VARUNA_FORECAST_STALE_MAX_S`, timeouts |
| Map tiles | `VARUNA_MAP_TILE_PROVIDER` (`esri` \| `osm` \| `maptiler` \| `offline`), `MAPTILER_API_KEY`, `VARUNA_MAPTILER_STYLE` |
| Data paths | `VARUNA_LAND_MASK_PATH`, `VARUNA_CACHE_DIR` |
| Model assumptions | `VARUNA_PRICE_*`, `VARUNA_HEAVY_WEATHER_SPEED_FACTOR`, `VARUNA_UKC_*`, `VARUNA_DEFAULT_*_LIMIT_*`, `VARUNA_SCORE_W_*` |

## API overview

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Service health |
| GET | `/api/status` · `/api/providers` | Data-source status and provider registry |
| GET | `/api/ports` · `/api/vessels` | Port registry and vessel classes |
| POST | `/api/route/calculate` | Candidates, labels, selection report, per-route plan / weather / safety / depth / CII / cost |
| POST | `/api/voyage/monitor` | Re-check the remaining route from waypoint *i*; decision + new voyage |
| GET | `/api/hazards` | Active cyclones + feed status |
| GET | `/api/weather/point` | Model values for the current hour + 24 h outlook |

Status codes: 422 invalid input or no water-only route · 503 coastline dataset missing (routing disabled)
· 401/404 admin access · 403 controlled cyclones while demo modes are off · 400/502 map-tile proxy · 500
internal error (generic message). Interactive docs (`/docs`) are off unless `VARUNA_ENABLE_API_DOCS=true`.

➡️ All 15 API operations with parameters, validation rules, status codes, error formats and curl examples
with real responses: **[docs/API.md](docs/API.md)**

## Testing and validation

Every suite is a plain script (no pytest required); each exits non-zero on the first failure.

```bash
cd Backend
python tests/test_regressions.py        # offline: coastline/depth missing, land crossing, UKC, partial GDACS failure,
                                        #   secret redaction, stale cache, speed change, reroute metrics, weather-only
                                        #   hazard, anti-oscillation, A* admissibility, renamed modules
python tests/test_astar_search.py       # A* on small hand-built graphs vs an independent Dijkstra: optimal path,
                                        #   unreachable destination, direct leg, edges too shallow for the draft
python tests/test_api_security.py       # real server processes (DEMO_MODE, ports 8031/8032): admin auth, CORS,
                                        #   invalid input, 503 without coastline, frontend serving, Chennai->Singapore
python tests/test_cii_proper.py         # IMO CII maths, hand-checked cases incl. the MEPC.354(78) worked example
python tests/test_voyage_model.py       # speed / ETA / fuel / currents / speed loss, stubbed weather,
                                        #   wave penalty, route-plan legs, voyage cost
python tests/test_data_resilience.py    # 429, 5xx, timeout, stale cache, horizon, partial data, API key, GDACS parser
python tests/test_rerouting.py          # controlled cyclones: far / near / across / port of refuge / no safe option
python tests/test_graph_and_api.py      # land safety of the graph and all 325 port pairs, API contract
python tests/test_integrations.py       # response validation, recovery, cone, cross-check parsers, config, GEBCO, ports
python tests/test_routes.py             # four reference voyages end to end (live data)
```

The **validation suite** runs 13 experiments (E0–E12) against formulas, independent datasets (MARNET,
Natural Earth 1:10m, IBTrACS best tracks, METAR observations) and controlled scenarios:

```bash
pip install -r Backend/requirements-dev.txt
python Backend/scripts/validate_scenarios.py   # → docs/VALIDATION_REPORT.md/.pdf, FORMULA_VALIDATION.md, SPARC_VIVA.md
```

Results recorded in the [validation report](docs/VALIDATION_REPORT.md) of 2026-12-07: **9 of 13
experiments pass** (93 / 106 checks). Selected results:

| Experiment | Result |
|---|---|
| E1 — route length vs. the independent MARNET maritime network | mean absolute percentage error 6.0 % |
| E2 — production A* vs. independent Dijkstra | optimum reached in 112 / 112 cases |
| E6 — forecast wind vs. METAR observations | day-0 wind MAE 2.68 kt over 1,715 matched hours |
| E10 — scalability (DEMO mode, warm) | p50 0.27 s / p95 0.71 s per request |
| E3, E4, E5, E7 | **FAIL** — documented limitations (1:50m coastline resolution, missing Malacca draught limit, cyclone-avoidance detour length, fuel profile is a heuristic) |

Root causes and proposed fixes for the four failing experiments: **[docs/VALIDATION_FINDINGS.md](docs/VALIDATION_FINDINGS.md)**.

End-to-end checks (`scripts/e2e_check.py`, `scripts/ui_e2e.py`) and the frontend regression check are
described in **[docs/TESTING.md](docs/TESTING.md)**. **Continuous integration** (GitHub Actions) runs code-quality
and repository checks, a dependency vulnerability audit and the offline test suites on Ubuntu and Windows for
every push and pull request; the live-provider end-to-end checks run on demand.

## Capabilities and limitations

### What VARUNA does today

- Plans voyages between 26 ports (India, Sri Lanka, Bangladesh, Singapore, Malaysia, UAE, Oman) for 7 vessel classes.
- Uses live, time-matched weather and cyclone data with explicit provenance, caching and degradation handling.
- Produces four labelled candidates with an explained recommendation, safety analysis, depth checks, cost and indicative CII.
- Simulates the voyage and reroutes around cyclone and heavy-weather hazards en route.
- Runs fully offline in demo mode with bundled datasets and vendored frontend libraries.

### Known limitations

- The weather model data are not observations. The added-resistance and fuel models are generic and not
  calibrated to a hull. Validation shows the model reproduces the expected directions, not its accuracy.
- Bathymetry (GEBCO 2020, 15″–2′) cannot verify port approaches, channels or narrow straits, and gridded
  depth is not charted depth; tides, squat and the seabed are not modelled.
- Wind is used for operating limits and risk but not for added resistance (waves only); the
  added-resistance and speed-loss models are uncalibrated prototypes.
- A storm whose GDACS geometry cannot be downloaded is represented with an assumed conservative radius and
  no forecast track (labelled `assumed_radius`) until the geometry returns.
- The monitor trusts the client's `progress` (elapsed hours, fuel) for the sailed part; there is no
  server-side voyage log or AIS position.
- No uncertainty bounds are computed for ETA / fuel; figures are point estimates of the models.
- Piracy areas are static illustrative boxes; no live NAVAREA/ReCAAP feed is used.
- GDACS publishes only the storm's lifetime-peak wind, so per-fix intensity is estimated from the
  wind-radii class.
- The free Open-Meteo tier limits throughput. A first request for a new region can take up to about a
  minute while the budget refills (coverage is reported).
- The CII figure is per voyage and indicative; G5 correction factors are not implemented.
- Kolkata is a river port: its ~70 km (straight line) Hooghly transit is not in the distance / ETA
  (disclosed in the response).
- The Esri basemap is used without a key; whether that suits a given deployment must be checked against
  Esri's terms (set `VARUNA_MAP_TILE_PROVIDER=maptiler` with a key, or `offline`, otherwise).
- Planning and en-route policies differ on purpose but should be reviewed by a mariner. At planning time
  the score J can accept a large detour around a *mild* cyclone's 1-2-3 avoidance area
  (Mumbai→Singapore validation case: +649 km, +16 h). En route, the reroute rules accept only near-free
  detours (≤ 5 % ETA) for mild hazards.
- Weights, thresholds and vessel limits are engineering choices exposed as settings, not calibrated values.
- Admin authentication is a single shared token; there is no user management or rate limiting. The
  server is intended for local use (binds to 127.0.0.1).
- Validation findings not yet fixed: the 1:50m land mask misses small features visible at 1:10m near
  Singapore (E3); there is no hard draught limit for the Straits of Malacca (E4); the "fuel-efficient"
  search profile is a heuristic, not a fuel minimiser (E7).

## Future enhancements

These follow directly from the limitations and validation findings above:

- **Model calibration** against real voyages (noon reports, AIS tracks), with uncertainty bounds for ETA and fuel.
- **Wind-added resistance** in the voyage model, alongside the existing wave-added resistance.
- **Hard draught limits** for the Straits of Malacca and Singapore, and higher-resolution or charted depth
  data for approaches and channels.
- **Higher-resolution coastline** (1:10m) in the routing mask near straits and island groups.
- **A true fuel-minimising search** that uses the voyage model inside the search, replacing the weighted
  fuel-efficient heuristic.
- **Live maritime-security feeds** (NAVAREA / ReCAAP) in place of static piracy boxes.
- **CII G5 correction factors** and annual aggregation for an operational CII view.
- **Server-side voyage log**, optionally fed by AIS, instead of client-supplied progress.
- **Multi-user deployment**: user accounts, rate limiting and a hardened reverse-proxy setup.

## Documentation

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, request pipeline, algorithms, models, provenance, design notes |
| [docs/API.md](docs/API.md) | Endpoints, request/response fields, status codes, security settings |
| [docs/SETUP.md](docs/SETUP.md) | Installation, configuration, offline operation, troubleshooting |
| [docs/TESTING.md](docs/TESTING.md) | Test suites, end-to-end checks, validation suite, recorded results, CI |
| [docs/VALIDATION_FINDINGS.md](docs/VALIDATION_FINDINGS.md) | Root causes and proposed fixes for the failed experiments E3, E4, E5, E7 |
| [docs/screenshots/](docs/screenshots/README.md) | Current screenshots of every main view and how to reproduce them |
| [docs/VALIDATION_REPORT.md](docs/VALIDATION_REPORT.md) ([PDF](docs/VALIDATION_REPORT.pdf)) | Validation experiments E0–E12 with evidence |
| [docs/FORMULA_VALIDATION.md](docs/FORMULA_VALIDATION.md) | Formula-by-formula verification and classification |
| [docs/API_AUDIT.md](docs/API_AUDIT.md) | Audit of every external API and dataset |
| [docs/E2E_REPORT.md](docs/E2E_REPORT.md) | HTTP end-to-end report |
| [docs/SPARC_VIVA.md](docs/SPARC_VIVA.md) | Presentation script and evidence-based viva answers |
| [docs/Project_Varuna_Technical_Documentation.pdf](docs/Project_Varuna_Technical_Documentation.pdf) | Full technical documentation (PDF) |
| [CHANGELOG.md](CHANGELOG.md) | Release history, including the module renames (`varuna_girl1` → `routing_engine`, `varuna_girl3` → `safety_engine`) and what moved to `legacy/` |
| [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) | Contribution guidelines and security policy |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | Licences of vendored libraries and redistribution terms of bundled data |

## Contributors

| Contributor | GitHub |
|---|---|
| Samiksha MS | [@SAMIKSHAMS](https://github.com/SAMIKSHAMS) |

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## License and data attribution

**No open-source licence has been chosen yet.** Until a `LICENSE` file is added, all rights are reserved
by the authors.

Bundled and accessed data remain under their own terms. The full licence texts of the vendored libraries
and the redistribution terms of every bundled dataset are in
**[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)**:

- **GEBCO 2020 Grid** — GEBCO Compilation Group (2020), doi:10.5285/a29c5465-b138-234d-e053-6c86abc040b9.
  Free to use and redistribute with attribution; *"should not be used for navigation or any purpose
  relating to safety at sea."* See [`Backend/data/bathymetry/README.md`](Backend/data/bathymetry/README.md).
- **Natural Earth** — public domain.
- **Open-Meteo** — CC BY 4.0 (free tier for non-commercial use).
- **GDACS**, **JTWC**, **NOAA IBTrACS**, **METAR (NOAA AviationWeather)** — public data, cited in
  [`docs/reference_data/PROVENANCE.json`](docs/reference_data/PROVENANCE.json).
- **MARNET** — packaged by searoute-py (Apache-2.0), derived from Eurostat SeaRoute (EUPL-1.2); validation
  reference only.
- **Wikipedia** "Malaccamax" summary — CC BY-SA 4.0 (validation reference only).
- **Leaflet** (BSD-2-Clause) and **Tailwind CSS** (MIT) — vendored copies in `Frontend/vendor/`.
- Basemap tiles: Esri, OpenStreetMap contributors or MapTiler, under their respective terms.
