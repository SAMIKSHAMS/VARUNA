# VARUNA — API Reference

The backend is a FastAPI application (`Backend/main.py`, version 2.3.0). By default it listens on
`http://127.0.0.1:8000` and serves both the JSON API and the frontend (same origin).

- **Content type:** JSON (`application/json`) for request and response bodies.
- **Times:** ISO 8601. A timestamp without an offset is interpreted as UTC.
- **Units:** speed in knots, draft and depth in metres, distance in km (directions also in NM), fuel in tonnes.
- **Interactive docs:** `/docs`, `/redoc` and `/openapi.json` are **off by default** (HTTP 404); enable them
  with `VARUNA_ENABLE_API_DOCS=true` for an always-current schema of every request and response model.

> All outputs are model estimates for decision support. They are not navigational information.

## Conventions

**Authentication.** No endpoint needs credentials except `POST /api/admin/outage`, which is disabled by
default and then requires `Authorization: Bearer <VARUNA_ADMIN_TOKEN>`. The controlled-cyclone endpoints
are not authenticated; they are switched on or off by the server mode (`DEMO_CYCLONE_MODE` or `DEMO_MODE`).

**Errors.** Every error body is JSON with a `detail` field, in one of two shapes:

- **Request validation** (FastAPI / Pydantic, HTTP 422): `detail` is a list of problems, each with `type`,
  `loc` (where the problem is), `msg` and the rejected `input`:

  ```json
  {"detail": [{"type": "less_than_equal", "loc": ["query", "lat"], "msg": "Input should be less than or equal to 90", "input": "95.0", "ctx": {"le": 90.0}}]}
  ```

- **Every other error** (checks in the endpoint itself, HTTP 401 / 403 / 404 / 422 / 500 / 502 / 503):
  `detail` is a single message:

  ```json
  {"detail": "Operating speed 30 kn is outside the Container ship (~8,500 TEU) range 8-24 kn"}
  ```

Internal errors never expose stack traces or provider error texts; the details are written to the server
log only.

**Headers.** Every response carries `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`.
CORS allows the origins in `VARUNA_CORS_ORIGINS`, the methods `GET`, `POST`, `DELETE` and the request
headers `Content-Type`, `Authorization`, without credentials.

**Examples.** The example responses below are real responses of a local server started with `DEMO_MODE=true`
on 2026-12-15 (synthetic weather and a scripted cyclone, so they are reproducible offline), **shortened to
selected fields**. With live data the values, and some fields, differ.

## Endpoints

| Method | Path | Purpose | Access |
|---|---|---|---|
| GET | [`/health`](#get-health) (also `/api/health`) | Service health, version, `routing_available`, `demo_mode` | open |
| GET | [`/api/status`](#get-apistatus) | Data-source status (weather, cyclones, bathymetry, call budget) | open |
| GET | [`/api/ports`](#get-apiports) | Port registry (26 ports; depths indicative) | open |
| GET | [`/api/vessels`](#get-apivessels) | Vessel classes, parameters and field definitions | open |
| GET | [`/api/providers`](#get-apiproviders) | Every external source / dataset / table with live status, key needs, licence, config issues | open |
| GET | [`/api/config/map`](#get-apiconfigmap) | Basemap configuration for the browser (no secrets) | open |
| GET | [`/api/tiles/maptiler/{z}/{x}/{y}.png`](#get-apitilesmaptilerzxypng) | MapTiler proxy | only with `MAPTILER_API_KEY` |
| GET | [`/api/land`](#get-apiland) | Natural Earth coastline GeoJSON (offline basemap) | open |
| GET | [`/api/weather/point`](#get-apiweatherpoint) | Model values for the current hour + 24 h outlook (nulls when missing) | open |
| POST | [`/api/route/calculate`](#post-apiroutecalculate) | Candidates, labels, selection report, per-route plan / weather / safety / depth / CII / cost | open |
| POST | [`/api/voyage/monitor`](#post-apivoyagemonitor) | Re-check the remaining route from waypoint *i*; decision + new voyage | open |
| GET | [`/api/hazards`](#get-apihazards) | Active cyclones + feed status (incl. partial-failure details) | open |
| POST | [`/api/hazards/cyclones/controlled`](#post-apihazardscyclonescontrolled) | Inject a test cyclone | `DEMO_CYCLONE_MODE` or `DEMO_MODE`, else 403 |
| DELETE | [`/api/hazards/cyclones/controlled`](#delete-apihazardscyclonescontrolled) | Clear all test cyclones | `DEMO_CYCLONE_MODE` or `DEMO_MODE`, else 403 |
| POST | [`/api/admin/outage`](#post-apiadminoutage) | Simulate a provider outage | **disabled by default** (404); Bearer token (else 401) |
| GET | [`/` and `/project/`](#frontend) | Single-page frontend | open |

## Input semantics

| Input | Meaning | Unit | Valid range | Affects |
|---|---|---|---|---|
| Speed | Ordered speed **through the water** (STW) | knots | per class (e.g. container 8–24, bulk 7–15) | ETA, fuel, CO₂, CII, cost, when forecasts/cyclones are read, rerouting |
| Draft | Waterline to the lowest point of the keel | m | class ballast → summer draft | required depth (routing edges, depth check), fuel (displacement), port-depth warnings |
| Departure | Local time in the UI, sent as UTC ISO 8601 | — | now − 1 h → now + 9 days | which forecast hour each waypoint gets; cyclone positions |

Values outside the range are **rejected with an explanation** (HTTP 422), not clamped. Simulator
"1x/2x/5x" is animation playback only. Speed over ground (SOG) = STW + current along the track; when the
forecast sea state exceeds the vessel's limit, STW is reduced. The UI shows both the ordered speed and the
mean SOG.

Vessel class ids (`ship_type`, case-insensitive): `container`, `bulk`, `tanker`, `vlcc`, `general_cargo`,
`lng_carrier`, `lpg_carrier`. Port ids and coordinates: `GET /api/ports`.

`priority` selects the route shown first: `recommended`, `safest`, `fastest` or `efficient`; the aliases
`fuel_efficient` and `eco` (→ `efficient`), `safe` (→ `safest`) and `fast` (→ `fastest`) are accepted. An
unknown value falls back to `recommended`.

## Service and reference data

### GET /health

Also served as `/api/health`. `status` is `degraded` and `routing_available` is `false` when the coastline
dataset is missing (routing then answers 503).

```bash
curl -s http://127.0.0.1:8000/health
```

```json
{"status": "ok", "service": "Varuna Routing Backend", "version": "2.3.0", "routing_available": true, "demo_mode": true}
```

### GET /api/status

Status of the local routing core and the online sources. `mode` is `DEMO`, `LIVE`, `STARTING` (a source not
queried yet), `OFFLINE` or `DEGRADED`. `weather` and `cyclones` hold the per-source details (failures,
cache age, rate limits, call budget); `config_issues` lists configuration warnings and errors.

```bash
curl -s http://127.0.0.1:8000/api/status
```

```json
{
  "status": "ok",
  "mode": "DEMO",
  "core": {"mode": "LOCAL", "available": true, "land_mask_available": true, "bathymetry_available": true},
  "demo_mode": true,
  "demo_cyclone_mode": true,
  "ports": 26,
  "config_issues": [],
  "providers_endpoint": "/api/providers"
}
```

### GET /api/ports

The 26 ports that can be used as origin or destination. Note that ports use `lng`, while route requests use
`*_lon`.

```bash
curl -s http://127.0.0.1:8000/api/ports
```

```json
{
  "count": 26,
  "ports": [
    {"id": "jnpt", "name": "Jawaharlal Nehru Port (JNPT, Nhava Sheva)", "state": "Maharashtra",
     "region": "Indian West Coast", "lat": 18.95, "lng": 72.95, "depth": "15.0m"}
  ],
  "depth_note": "Port depths are indicative registry values - verify with the port authority."
}
```

### GET /api/vessels

Default parameters of each vessel class (`profiles`), the meaning of every field (`fields`) and a note on
their nature (`about`). These are model assumptions, not data of a real ship; `vessel_overrides` in a route
request replaces them.

```bash
curl -s http://127.0.0.1:8000/api/vessels
```

```json
{
  "profiles": {
    "container": {"label": "Container ship (~8,500 TEU)", "dwt": 100000, "design_draft_m": 14.5, "min_draft_m": 9.0,
                  "service_speed_kn": 18.0, "min_speed_kn": 8.0, "max_speed_kn": 24.0, "hs_limit_m": 5.0,
                  "wind_limit_kt": 40.0, "fuel_type": "hfo"}
  }
}
```

### GET /api/providers

Every external source, dataset and reference table (17 entries) with its status, key requirement and
licence, plus configuration issues and the names (not paths) of the `.env` files that were loaded.

```bash
curl -s http://127.0.0.1:8000/api/providers
```

```json
{
  "providers": [
    {"id": "open_meteo_marine", "name": "Open-Meteo Marine API", "kind": "live API", "status": "DEMO",
     "key": "optional (OPEN_METEO_API_KEY for commercial use)", "key_configured": false,
     "licence": "CC BY 4.0 data; free API non-commercial"}
  ],
  "config_issues": [
    {"level": "info", "key": "OPEN_METEO_API_KEY",
     "message": "not set: using the free Open-Meteo tier (no key required; non-commercial use, 10,000 calls/day)"}
  ],
  "env_files_loaded": []
}
```

### GET /api/config/map

The basemap the browser should use (`VARUNA_MAP_TILE_PROVIDER`). Keys are never included: MapTiler tiles go
through the proxy below. Complete response with the default provider:

```bash
curl -s http://127.0.0.1:8000/api/config/map
```

```json
{
  "tile_url": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
  "labels_url": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
  "attribution": "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors, and the GIS user community",
  "max_native_zoom": 16,
  "class_name": "basemap-tiles",
  "licence": "Keyless Esri basemap service; attribution required. Confirm Esri terms of use for your deployment.",
  "provider": "esri",
  "offline_geojson_url": "/api/land",
  "offline_attribution": "Coastline: Natural Earth 1:50m (public domain)"
}
```

### GET /api/tiles/maptiler/{z}/{x}/{y}.png

Server-side proxy so the MapTiler key never reaches the browser. Path parameters are integers with
`0 ≤ z ≤ 20` and `0 ≤ x, y < 2^z`. Tiles are cached in memory and sent with `Cache-Control: public,
max-age=86400`.

| Code | When | `detail` |
|---|---|---|
| 200 | tile returned (`image/png` or the provider's content type) | — |
| 400 | tile coordinates out of range | `invalid tile coordinates` |
| 404 | `MAPTILER_API_KEY` not set | `MapTiler is not configured (set MAPTILER_API_KEY)` |
| 502 | provider unreachable or answered with an error | `tile provider unreachable (…)` / `tile provider answered HTTP …` |

### GET /api/land

Simplified Natural Earth 1:50m land polygons for the routing area (20–125° E, 25° S–35° N) as one GeoJSON
`Feature` with a `MultiPolygon` geometry and `properties.source = "Natural Earth 1:50m land"`. Used as the
offline basemap. Cached (`Cache-Control: public, max-age=86400`); 503 when the coastline dataset is missing.

```bash
curl -s http://127.0.0.1:8000/api/land -o land.geojson
```

### GET /api/weather/point

Model values for the current hour at one position, the next-24 h outlook, the nearest port of refuge, the
gridded depth and the distance to the coast. Fields without data are `null`; nothing is invented.

| Query parameter | Type | Required | Range |
|---|---|---|---|
| `lat` | float | yes | −90…90 |
| `lon` | float | yes | −180…180 |

```bash
curl -s "http://127.0.0.1:8000/api/weather/point?lat=10&lon=85"
```

```json
{
  "lat": 10.0, "lon": 85.0, "eta": "now",
  "wind_speed_kt": 17.22, "wind_direction_deg": 225.0,
  "wave_height_m": 3.01, "wave_direction_deg": 225.0,
  "current_speed_kt": 0.72, "current_direction_deg": 90.0,
  "source": "demo", "data_class": "synthetic",
  "wave_period_s": null, "wind_gusts_kt": null, "visibility_m": null, "pressure_hpa": null,
  "forecast_valid_time_utc": "2026-12-15T02:00:00+00:00",
  "nearest_safe_port": {"name": "Trincomalee", "lat": 8.56, "lon": 81.23, "distance_km": 443.6},
  "gridded_depth_m": 3555.0,
  "coast_clearance_km": 438.1,
  "outlook_24h": {"hours": 24, "available": true, "max_wave_m": 3.01, "max_wind_kt": 17.2, "source": "demo"},
  "provider_status": "DEMO"
}
```

A missing or out-of-range `lat` / `lon` returns 422 (validation format, see [Conventions](#conventions)).

## Routing

### POST /api/route/calculate

Plans candidate routes between two positions, labels them (recommended, safest, fastest, fuel-efficient)
from their computed metrics and analyses each one.

#### Request

| Field | Type | Default | Notes |
|---|---|---|---|
| `start_lat`, `start_lon` | float | required | −90…90, −180…180 |
| `destination_lat`, `destination_lon` | float | required | must differ from the start |
| `speed` | float | 18.0 | kn through the water; 0 < x ≤ 40 and inside the class range |
| `draft` | float | 14.5 | m; 0 < x ≤ 30 and between the class ballast and summer draft |
| `ship_type` | string | `container` | vessel class id (≤ 40 characters) |
| `vessel_overrides` | object | `null` | ≤ 20 keys replacing class defaults, e.g. `dwt`, `me_fuel_tpd_at_ref`, `ref_speed_kn`, `hs_limit_m`, `wind_limit_kt`; range-checked |
| `priority` | string | `recommended` | route shown first, see [Input semantics](#input-semantics) |
| `departure_time` | ISO 8601 | now | now − 1 h … now + 9 days |

Example (Chennai → Singapore, container ship):

```bash
curl -s -X POST http://127.0.0.1:8000/api/route/calculate \
  -H "Content-Type: application/json" \
  -d '{
        "start_lat": 13.0833, "start_lon": 80.3000,
        "destination_lat": 1.2644, "destination_lon": 103.8400,
        "speed": 18, "draft": 14.5, "ship_type": "container"
      }'
```

Response (selected fields; the waypoint list is cut after two of its 39 points):

```json
{
  "computation_status": "COMPUTED",
  "priority": "recommended",
  "distance_km": 3174.5,
  "eta": 94.1,
  "fuel": 368.5,
  "safety": 76.2,
  "cii": "6.694 (indicative C)",
  "risk": "LOW",
  "recommended_route": [{"lat": 13.0833, "lon": 80.3}, {"lat": 12.5059, "lon": 80.8143}],
  "route_validity": {"status": "INDICATIVE_PASS", "problems": []},
  "demo_mode": true,
  "departure_time_utc": "2026-12-15T02:17:34.083722+00:00"
}
```

#### Response fields

| Field | Meaning |
|---|---|
| `recommended_route`, `safest_route`, `fastest_route`, `fuel_efficient_route` | Waypoint lists (`lat`, `lon`) for each label (labels may share a geometry) |
| `distance_km`, `eta` (h), `fuel` (t), `safety` (0–100), `cii`, `risk` | Headline metrics of the route selected by `priority` |
| `priority_metrics` | Per label: distance, ETA, arrival time, fuel, SOG / STW, weather effect, safety and risk, clearance, CII, CO₂, cost breakdown, cyclone and gale exposure, draft status |
| `route_analyses`, `candidate_routes`, `selection` | Per-candidate analysis and how labels were chosen (score parts) |
| `recommended_safety`, `safest_safety`, `fastest_safety`, `efficient_safety` | Safety analyses per label |
| `cii_details`, `cii_comparison` | Indicative voyage CII and comparison across routes |
| `weather_penalty_analysis`, `land_safety_validation`, `port_access` | Weather speed / fuel effect, water-only check, port depth warnings |
| `captain_advisory`, `explanations` | Plain-language advisory and which factors were binding for this request |
| `cyclones`, `hazard_status` | Cyclones considered and feed status |
| `weather_status`, `weather_mode`, `data_status` | Data-source status at calculation time |
| `route_validity` | `status` (`INDICATIVE_PASS` / `NOT_ACCEPTABLE`), `problems`, `unverified` parts, `water_only`, `draft_status` |
| `data_provenance` | live model / cached / stale / synthetic / unavailable; estimated quantities |
| `vessel`, `departure_time_utc` | Vessel parameters used and the departure actually applied |
| `demo_mode`, `disclaimer` | DEMO labelling and the decision-support disclaimer |
| `computation_time_ms`, `timings_ms`, `search_meta` | Performance and search diagnostics |

#### Errors

| Code | Cause | Example `detail` |
|---|---|---|
| 422 | missing field, out-of-range value, start = destination, departure outside the window, > 20 overrides | validation list, e.g. `"Value error, Start and destination must be different locations"` |
| 422 | speed or draft outside the vessel class range, unknown `ship_type`, invalid override | `"Operating speed 30 kn is outside the Container ship (~8,500 TEU) range 8-24 kn"` |
| 422 | no candidate stays on water | `"No water-only route found: every candidate crosses the coastline mask."` |
| 503 | coastline dataset missing | `"Routing unavailable: … No route is produced without a coastline check."` |
| 500 | unexpected failure | `"Route calculation failed (see server log)."` |

## Voyage monitoring

### POST /api/voyage/monitor

Re-checks the remaining route from `current_index` against the latest forecasts and cyclones and decides
whether to continue, reroute, slow-steam or divert to a port of refuge.

#### Request

| Field | Type | Default | Notes |
|---|---|---|---|
| `route` | list of `{lat, lon}` | required | 2–2,000 points: the route in force |
| `current_index` | int | required | waypoint reached; 0 ≤ x ≤ last index |
| `departure_time` | ISO 8601 | required | departure of the voyage |
| `speed`, `draft`, `ship_type`, `vessel_overrides`, `priority` | | as above | |
| `speed_factor` | float | 1.0 | 0.2 < x ≤ 1.0 (slow steaming) |
| `destination_lat`, `destination_lon` | float | required | |
| `destination_name` | string | `null` | ≤ 120 characters |
| `auto_reroute` | bool | `true` | `false`: recommend only, no `new_voyage` |
| `progress` | `{elapsed_h, sailed_fuel_t, sailed_km?}` | `null` | History actually sailed up to `current_index`; without it the sailed part is re-estimated at the current speed (`position.history_source` says which) |

Example: plan Chennai → Singapore, then check the voyage at waypoint 3 (bash, Python builds the request
from the route response):

```bash
curl -s -X POST http://127.0.0.1:8000/api/route/calculate -H "Content-Type: application/json" \
  -d '{"start_lat": 13.0833, "start_lon": 80.3, "destination_lat": 1.2644, "destination_lon": 103.84}' > route.json
python -c "
import json; r = json.load(open('route.json'))
print(json.dumps({'route': r['recommended_route'], 'current_index': 3, 'departure_time': r['departure_time_utc'],
                  'speed': 18, 'draft': 14.5, 'ship_type': 'container', 'destination_lat': 1.2644,
                  'destination_lon': 103.84, 'destination_name': 'Singapore'}))" > monitor.json
curl -s -X POST http://127.0.0.1:8000/api/voyage/monitor -H "Content-Type: application/json" -d @monitor.json
```

Response (selected fields):

```json
{
  "position": {"index": 3, "lat": 11.3512, "lon": 81.8429, "elapsed_h": 7.92, "sailed_km": 255.4,
               "sailed_fuel_t": 31.0, "history_source": "replayed_at_current_speed"},
  "detection": {"hazard_detected": false, "hazard_type": "none", "severity": "NONE", "max_cyclone_risk": 0.0},
  "alternatives": [],
  "decision": {"action": "CONTINUE", "reason": "No hazard on the remaining route.", "severity": "NONE"}
}
```

#### Response fields

| Field | Meaning |
|---|---|
| `position` | Waypoint reached, time and fuel sailed so far, `history_source` (`client_progress` or `replayed_at_current_speed`) |
| `detection` | Hazard found on the remaining route: type, severity, cyclone risk, weather-limit and gale exposure, affected segments |
| `cyclones`, `thresholds` | Cyclones considered and the decision thresholds in force |
| `current` | Metrics of the current route |
| `alternatives` | Evaluated options (reroute, slow steaming, diversion), each with `chosen` |
| `decision` | `action`: `CONTINUE`, `ADVISE`, `REROUTE`, `SLOW_STEAM` or `DIVERT_TO_PORT`; `reason`, `severity`, `chosen` |
| `new_voyage` | Only when an option was chosen and `auto_reroute` is true: `remaining_route` (from the current position), `rejoin_index`, `speed_kn`, `speed_factor`, voyage totals (`metrics`), `cii`, `destination`, `comparison` (current vs new) |
| `timings_ms` | Detection, alternatives, evaluation and total time |

Errors: 422 for invalid input (e.g. `"Value error, current_index is beyond the end of the route"`) or an
invalid vessel; 503 without the coastline dataset; 500 `"Voyage monitoring failed (see server log)."`.

## Hazards

### GET /api/hazards

Active cyclones in the region (live GDACS, DEMO scenario or controlled) and the feed status: data source,
freshness, failures, partial-failure details and the cross-check against other agencies.

```bash
curl -s http://127.0.0.1:8000/api/hazards
```

```json
{
  "cyclones": [
    {"id": "demo_scenario-635f43a3", "name": "DEMO Cyclone (Bay of Bengal scenario)", "source": "demo_scenario",
     "category": "Very Severe / Hurricane-force", "max_wind_kt": 95.0, "data_quality": "complete"}
  ],
  "status": {"source": "gdacs_cyclones", "mode": "DEMO", "served_from": "demo", "stale": false,
             "controlled_cyclones": 0, "demo_cyclone_mode": true}
}
```

Each cyclone also carries its position (`current`), `movement`, forecast `track`, `history`, `uncertainty_cone`
and `alert_level`.

### POST /api/hazards/cyclones/controlled

Injects a test cyclone labelled `controlled` (testing and demonstrations). Live GDACS data are never
replaced. Requires `DEMO_CYCLONE_MODE=true` or `DEMO_MODE=true`; otherwise 403
`"Controlled cyclone scenarios are disabled (set DEMO_CYCLONE_MODE=true)"`.

Give **either** a route (placement ahead of the vessel) **or** an explicit position:

| Field | Type | Default | Notes |
|---|---|---|---|
| `preset` | string | `null` | `severe`, `segment` or `mild` (route placement; default `severe`); other values → 422 |
| `name` | string | `Controlled Cyclone (<preset>)` | ≤ 80 characters |
| `route` | list of `{lat, lon}` | `null` | 2–2,000 points; needs `departure_time` |
| `departure_time` | ISO 8601 | `null` | required with `route` |
| `speed`, `speed_factor`, `priority`, `current_index` | | 18.0, 1.0, `recommended`, 0 | as in the monitor request |
| `eta_hours` | list of float | `null` | hours from departure at each waypoint (same length as `route`); default: ordered speed in calm water |
| `ahead_fraction` | float | 0.35 | 0 < x < 1: position along the **remaining** route |
| `lat`, `lon` | float | `null` | explicit centre (used when no `route` is given) |
| `max_wind_kt` | float | 90 | 0 < x ≤ 200 |
| `r34_km`, `r50_km`, `r64_km` | float | 250, 150, 70 | wind radii, ≤ 1,500 / 1,000 / 600 |
| `heading_deg`, `speed_kn` | float | 315, 8 | movement; 0 ≤ heading < 360, 0 ≤ speed ≤ 40 |

```bash
curl -s -X POST http://127.0.0.1:8000/api/hazards/cyclones/controlled \
  -H "Content-Type: application/json" \
  -d '{"name": "Test storm", "lat": 12.0, "lon": 88.0, "max_wind_kt": 90}'
```

The response is `{"added": <cyclone, same fields as in GET /api/hazards>, "status": <feed status>}`; e.g. for
a `severe` preset placed on a route: `"added": {"id": "controlled-62e995c5", "name": "Controlled Cyclone
(severe)", "source": "controlled", "category": "Very Severe / Hurricane-force", "max_wind_kt": 110.0, …}`.

Errors: 403 (mode off); 422 for an unknown preset (`"Unknown preset; use one of ['mild', 'segment', 'severe']"`),
a route without `departure_time`, or neither a route nor `lat` / `lon`.

### DELETE /api/hazards/cyclones/controlled

Removes every controlled cyclone and returns how many were removed. Same 403 rule as above.

```bash
curl -s -X DELETE http://127.0.0.1:8000/api/hazards/cyclones/controlled
```

```json
{"cleared": 1}
```

## Administration

### POST /api/admin/outage

Simulates an outage of the weather and / or cyclone providers (resilience testing). The endpoint exists only
when **both** `VARUNA_ENABLE_ADMIN_API=true` and `VARUNA_ADMIN_TOKEN` are set; otherwise it answers 404
`"Not Found"`, so its existence is not advertised. The token is compared in constant time.

| Field | Type | Default | Notes |
|---|---|---|---|
| `weather` | bool | `null` | `true` forces both Open-Meteo sources offline, `false` restores them, `null` leaves them |
| `cyclone` | bool | `null` | the same for the GDACS feed |

```bash
curl -s -X POST http://127.0.0.1:8000/api/admin/outage \
  -H "Authorization: Bearer $VARUNA_ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"weather": true}'
```

The response is `{"weather": <weather status>, "cyclones": <cyclone feed status>}` after the change. A
missing or wrong token returns 401 `"Administrator token required"` with `WWW-Authenticate: Bearer`.

## Frontend

`GET /` returns the single-page application (`Frontend/index.html`, `Cache-Control: no-cache`); `/project/`
serves the same folder, and `/vendor/` the bundled Leaflet and Tailwind copies. Without the `Frontend/`
folder, `GET /` returns `{"status": "ok", "message": "Varuna Routing API Online"}`.

## Status codes

| Code | Meaning |
|---|---|
| 200 | Success |
| 400 | Tile coordinates out of range (MapTiler proxy) |
| 401 | Admin endpoint called without a valid Bearer token |
| 403 | Controlled-cyclone endpoint called while `DEMO_CYCLONE_MODE` and `DEMO_MODE` are off |
| 404 | Admin API not enabled; MapTiler not configured; `/docs` while API docs are off |
| 422 | Invalid input (out-of-range speed/draft/departure, bad coordinates, unknown preset) or no water-only route |
| 500 | Internal error (generic message; details only in the server log) |
| 502 | MapTiler tile provider unreachable or failing |
| 503 | Coastline dataset missing — routing disabled (fail-safe) |

## Security settings

| Variable | Default | Effect |
|---|---|---|
| `VARUNA_ENABLE_ADMIN_API` / `VARUNA_ADMIN_TOKEN` | off / unset | admin endpoints exist only when both are set; constant-time token check |
| `VARUNA_CORS_ORIGINS` | `http://127.0.0.1:8000,http://localhost:8000` | browser origins allowed to call the API |
| `VARUNA_ENABLE_API_DOCS` | off | `/docs`, `/redoc`, `/openapi.json` |

Error texts from providers are redacted (`key=`, `apikey=`, `token=` values) before they are stored or
returned; `/api/providers` lists `.env` file names, not server paths. The server binds to 127.0.0.1.
See [SECURITY.md](../SECURITY.md).

## Further reading

- [`docs/API_AUDIT.md`](API_AUDIT.md) — audit of every external API and dataset with test evidence.
- [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) — how a request is processed and the models behind each field.
