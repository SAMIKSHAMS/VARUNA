# VARUNA — API Reference

The backend is a FastAPI application (`Backend/main.py`, version 2.3.0). By default it listens on
`http://127.0.0.1:8000` and serves both the JSON API and the frontend (same origin).

- **Content type:** JSON (`application/json`) for request and response bodies.
- **Times:** ISO 8601. A timestamp without an offset is interpreted as UTC.
- **Units:** speed in knots, draft and depth in metres, distance in km (directions also in NM), fuel in tonnes.
- **Interactive docs:** `/docs`, `/redoc` and `/openapi.json` are **off by default**; enable them with
  `VARUNA_ENABLE_API_DOCS=true` for an always-current schema of every request and response model.

> All outputs are model estimates for decision support. They are not navigational information.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` (also `/api/health`) | Service health, version, `routing_available`, `demo_mode` |
| GET | `/api/status` | Data-source status (weather, cyclones, bathymetry, call budget) |
| GET | `/api/ports` | Port registry (26 ports; depths indicative) |
| GET | `/api/vessels` | Vessel classes, parameters and field definitions |
| GET | `/api/providers` | Every external source / dataset / table with live status, key needs, licence, config issues |
| GET | `/api/config/map` | Basemap configuration for the browser (no secrets) |
| GET | `/api/tiles/maptiler/{z}/{x}/{y}.png` | MapTiler proxy (only with `MAPTILER_API_KEY`) |
| GET | `/api/land` | Natural Earth coastline GeoJSON (offline basemap) |
| POST | `/api/route/calculate` | Candidates, labels, selection report, per-route plan / weather / safety / depth / CII / cost |
| GET | `/api/weather/point?lat=&lon=` | Model values for the current hour + 24 h outlook (nulls when missing) |
| POST | `/api/voyage/monitor` | Re-check the remaining route from waypoint *i*; decision + new voyage |
| GET | `/api/hazards` | Active cyclones + feed status (incl. partial-failure details) |
| POST / DELETE | `/api/hazards/cyclones/controlled` | Inject / clear test cyclones (both need `DEMO_CYCLONE_MODE=true`, else 403) |
| POST | `/api/admin/outage` | Simulate a provider outage — **disabled by default** (404); needs `VARUNA_ENABLE_ADMIN_API=true`, `VARUNA_ADMIN_TOKEN` and `Authorization: Bearer <token>` (else 401) |
| GET | `/` and `/project/` | Single-page frontend |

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

Vessel class ids (`ship_type`): `container`, `bulk`, `tanker`, `vlcc`, `general_cargo`, `lng_carrier`,
`lpg_carrier`. Port ids and coordinates: `GET /api/ports`.

## `POST /api/route/calculate`

### Request

| Field | Type | Default | Notes |
|---|---|---|---|
| `start_lat`, `start_lon` | float | required | −90…90, −180…180 |
| `destination_lat`, `destination_lon` | float | required | must differ from the start |
| `speed` | float | 18.0 | kn through the water; must lie in the class range |
| `draft` | float | 14.5 | m; between the class ballast and summer draft |
| `ship_type` | string | `container` | vessel class id |
| `vessel_overrides` | object | `null` | ≤ 20 keys replacing class defaults, e.g. `dwt`, `me_fuel_tpd_at_ref`, `ref_speed_kn`, `hs_limit_m`, `wind_limit_kt`; range-checked |
| `priority` | string | `recommended` | route shown first (`recommended`, `safest`, `fastest`, `efficient`) |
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

### Response (main fields)

| Field | Meaning |
|---|---|
| `recommended_route`, `safest_route`, `fastest_route`, `fuel_efficient_route` | Waypoint lists (`lat`, `lon`) for each label (labels may share a geometry) |
| `distance_km`, `eta`, `fuel`, `safety`, `cii`, `risk` | Headline metrics of the selected route |
| `route_analyses`, `candidate_routes`, `selection` | Per-candidate analysis and how labels were chosen (score parts) |
| `recommended_safety`, `safest_safety`, `fastest_safety`, `efficient_safety` | Safety analyses per label |
| `cii_details`, `cii_comparison` | Indicative voyage CII and comparison across routes |
| `captain_advisory`, `explanations` | Plain-language advisory and which factors were binding for this request |
| `cyclones`, `hazard_status` | Cyclones considered and feed status |
| `weather_status`, `weather_mode`, `data_status` | Data-source status at calculation time |
| `route_validity` | `INDICATIVE_PASS` / `NOT_ACCEPTABLE`, problems, unverified parts |
| `data_provenance` | live model / cached / stale / synthetic / unavailable; estimated quantities |
| `demo_mode`, `disclaimer` | DEMO labelling and the decision-support disclaimer |
| `computation_time_ms`, `timings_ms`, `search_meta` | Performance and search diagnostics |

## `POST /api/voyage/monitor`

Re-checks the remaining route from `current_index` against the latest forecasts and cyclones and decides
whether to continue, reroute, slow-steam or divert to a port of refuge.

| Field | Type | Default | Notes |
|---|---|---|---|
| `route` | list of `{lat, lon}` | required | 2–2,000 points |
| `current_index` | int | required | ≤ last index |
| `departure_time` | ISO 8601 | required | |
| `speed`, `draft`, `ship_type`, `vessel_overrides`, `priority` | | as above | |
| `speed_factor` | float | 1.0 | 0.2 < x ≤ 1.0 (slow steaming) |
| `destination_lat`, `destination_lon` | float | required | |
| `destination_name` | string | `null` | ≤ 120 characters |
| `auto_reroute` | bool | `true` | |
| `progress` | `{elapsed_h, sailed_fuel_t, sailed_km?}` | `null` | History actually sailed up to `current_index`; without it the sailed part is re-estimated at the current speed (`position.history_source` says which) |

## Controlled cyclones (testing and demonstrations)

`POST /api/hazards/cyclones/controlled` injects a scenario labelled *controlled* (requires
`DEMO_CYCLONE_MODE=true`). Main fields: `preset` (`severe` | `segment` | `mild`), optional explicit
`lat`/`lon`, `max_wind_kt`, `r34_km`/`r50_km`/`r64_km`, `heading_deg`, `speed_kn`, or placement on an
active `route` via `ahead_fraction`. `DELETE` on the same path clears all controlled scenarios. Live GDACS
data are never replaced.

## Status codes

| Code | Meaning |
|---|---|
| 200 | Success |
| 401 | Admin endpoint called without a valid Bearer token |
| 403 | Controlled-cyclone endpoint called while `DEMO_CYCLONE_MODE` is off |
| 404 | Admin API not enabled |
| 422 | Invalid input (out-of-range speed/draft/departure, bad coordinates) or no water-only route |
| 503 | Coastline dataset missing — routing disabled (fail-safe) |
| 500 | Internal error (generic message; details only in the server log) |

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
