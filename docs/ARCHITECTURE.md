# VARUNA — Architecture and Methodology

This document describes how VARUNA is built: its components, the route-calculation pipeline, the
routing algorithm, the voyage, safety, depth and emissions models, and how data provenance is tracked.
For the HTTP interface see [API.md](API.md); for verification see [TESTING.md](TESTING.md) and the
[validation report](VALIDATION_REPORT.md).

> VARUNA is a **decision-support prototype, not a certified navigation system**. Every model below is
> documented together with its assumptions and limitations.

---

## 1. System context

```mermaid
flowchart LR
    user([Voyage planner<br/>web browser])

    subgraph local["Local machine (127.0.0.1:8000)"]
        fe["Frontend<br/>Frontend/index.html<br/>Leaflet + Tailwind"]
        be["Backend<br/>FastAPI app<br/>Backend/main.py"]
        data[("Bundled datasets<br/>Natural Earth 1:50m land<br/>GEBCO 2020 subsets<br/>vessel profiles, ports")]
        cache[("Disk cache<br/>Backend/data/cache/<br/>(git-ignored)")]
    end

    om["Open-Meteo<br/>Marine + Forecast APIs"]
    gdacs["GDACS<br/>tropical-cyclone feed"]
    xcheck["JTWC RSS +<br/>NOAA IBTrACS ACTIVE<br/>(cross-check only)"]
    tiles["Basemap tiles<br/>Esri / OSM / MapTiler (proxied)"]

    user --> fe
    fe -- "same-origin JSON / HTTP" --> be
    be --> data
    be <--> cache
    be -- "hourly forecasts<br/>(rate-budgeted)" --> om
    be -- "tracks, wind radii" --> gdacs
    be -.-> xcheck
    fe -.-> tiles
    be -. "MapTiler proxy<br/>(key stays on server)" .-> tiles
```

The backend serves both the API and the single-page frontend from the same origin. No API key is
required; optional keys never leave the server.

## 2. Backend components

```mermaid
flowchart TB
    subgraph http["HTTP layer — Backend/routes/"]
        route_api["route_api<br/>POST /api/route/calculate"]
        voyage_api["voyage_api<br/>monitor, hazards, land, admin"]
        info_api["info_api<br/>ports, vessels, weather, status"]
        system_api["system_api<br/>providers, map config, tile proxy"]
        schemas["schemas · security"]
    end

    subgraph services["Domain services — Backend/services/"]
        routing_service["routing_service<br/>candidates → analysis → selection"]
        voyage_monitor["voyage_monitor<br/>dynamic rerouting"]
        voyage_model["voyage_model<br/>speed loss, SOG, ETA, fuel"]
        route_plan["route_plan<br/>geometry & timing"]
        weather["weather_service<br/>Open-Meteo, cell cache, budget"]
        cyclone["cyclone_service<br/>GDACS tracks & radii"]
        crosscheck["cyclone_crosscheck<br/>JTWC / IBTrACS"]
        hazard["hazard_engine<br/>cyclone exposure at ETA"]
        bathy["bathymetry<br/>draft / UKC checks"]
        net["net<br/>timeouts, retries,<br/>circuit breaker, redaction"]
        cfg["config<br/>settings & assumptions"]
        providers["providers<br/>source registry & status"]
    end

    subgraph engines["Engines"]
        engine["routing_engine/engine<br/>graph + time-dependent A*"]
        land["land_mask · clearance"]
        cii["cii_calculator<br/>IMO CII constants"]
        safety["safety_engine<br/>risk, advisory, ports of refuge"]
    end

    route_api --> routing_service
    voyage_api --> voyage_monitor
    voyage_api --> cyclone
    info_api --> weather
    system_api --> providers

    routing_service --> engine
    routing_service --> voyage_model
    routing_service --> bathy
    routing_service --> safety
    routing_service --> cii
    routing_service --> hazard
    voyage_monitor --> routing_service
    voyage_model --> route_plan
    voyage_model --> weather
    engine --> land
    engine --> weather
    engine --> cyclone
    engine --> bathy
    hazard --> cyclone
    weather --> net
    cyclone --> net
    crosscheck --> net
```

### Module reference

| Module | Responsibility |
|---|---|
| `main.py` | FastAPI app, lifespan start-up (coastline + graph build, throttled forecast warm-up, cyclone prefetch), CORS, error handling, security headers, static frontend |
| `routes/schemas.py` | Pydantic request/response models and input bounds (departure window, coordinates, overrides) |
| `routes/security.py` | Bearer-token check for admin endpoints (disabled unless configured) |
| `services/routing_service.py` | Route calculation pipeline: vessel → hazards → candidates → analysis → selection |
| `services/voyage_model.py` | Voyage performance model — the single source of truth for speed, ETA and fuel |
| `services/route_plan.py` | Single source of truth for a route's geometry and timing |
| `services/voyage_monitor.py` | Re-checks the remaining route en route and decides continue / reroute / slow-steam / divert |
| `services/weather_service.py` | Open-Meteo marine + forecast data read at each waypoint ETA; 0.25° cell cache; call budget; response validation |
| `services/cyclone_service.py` | GDACS tracks, wind radii, uncertainty cone, partial-failure handling, controlled scenarios |
| `services/cyclone_crosscheck.py` | Independent cross-check of the GDACS feed against JTWC and IBTrACS (not used for risk) |
| `services/hazard_engine.py` | Maps cyclone hazards onto a route at the times the vessel is there |
| `services/bathymetry.py` | Indicative depth / UKC checks from GEBCO 2020 gridded bathymetry |
| `services/net.py` | Resilient HTTP: timeouts, bounded retries, circuit breaker, `Retry-After`, secret redaction |
| `services/providers.py` | Registry of every external source, dataset and reference table with live status |
| `services/config.py` | All settings and model assumptions (environment variables / `.env`) |
| `services/ports.py`, `vessel_profiles.py` | Port registry (26 ports) and vessel classes (7) |
| `routing_engine/engine.py` | Route graph (corridors, offshore lanes, open-sea lattice) and weighted A* searches |
| `routing_engine/land_mask.py`, `clearance.py` | Natural Earth land polygons, segment land tests, distance-to-coast field |
| `routing_engine/cii_calculator.py`, `imo_cii_constants.py` | IMO operational CII (MEPC.352/353/354(78)) |
| `safety_engine/` | Per-waypoint safety risk, safety recommendations, ports of refuge |

## 3. Route-calculation pipeline

```mermaid
sequenceDiagram
    autonumber
    participant UI as Frontend
    participant API as route_api
    participant RS as routing_service
    participant ENG as routing_engine (A*)
    participant VM as voyage_model
    participant WX as weather_service
    participant CY as cyclone_service

    UI->>API: POST /api/route/calculate (ports, vessel, speed, draft, departure)
    API->>RS: validated RouteRequest
    RS->>RS: resolve vessel class + overrides (out of range → 422)
    RS->>CY: active cyclones (live / cached / controlled)
    RS->>ENG: 4 weighted A* searches (fastest, fuel-efficient, balanced, safest)
    ENG->>WX: forecast at each node's approximate ETA
    ENG-->>RS: candidate geometries (land-checked, shallow edges removed)
    loop every distinct candidate
        RS->>VM: simulate(route, vessel, departure)
        VM->>WX: forecast at each waypoint ETA (iterated ETA ↔ forecast coupling)
        VM-->>RS: SOG, ETA, fuel per segment
        RS->>RS: cyclone exposure, safety, depth/UKC, CII, cost, land re-validation
    end
    RS->>RS: label feasible candidates (fastest / fuel-efficient / safest / recommended)
    RS-->>API: RouteResponse (+ route_validity, data_provenance, disclaimer)
    API-->>UI: JSON
```

From the module docstring of `services/routing_service.py`:

1. **Vessel** — resolve the class and overrides; impossible speed or draft → HTTP 422.
2. **Hazards** — live or cached GDACS cyclones (plus controlled scenarios when enabled).
3. **Candidates** — four weighted-cost A* searches over the land-checked graph, using the forecast at each
   node's approximate ETA, the vessel's weather limits, cyclone positions at the passing time and the draft.
4. **Analysis** — every *distinct* candidate geometry goes through the same voyage simulation, cyclone
   exposure, safety, gridded-depth, CII and cost analysis.
5. **Selection** — labels come from the metrics each candidate achieves among feasible candidates
   (no depth conflict, max cyclone risk below the severe threshold). Two labels may share a geometry;
   this is reported, not hidden.

## 4. Routing algorithm

Source: `routing_engine/engine.py`, `services/routing_service.py`.

- **Graph.** Hand-placed corridor waypoints, generated offshore lanes (~70/160 km out) and a 2.5° open-sea
  lattice (354 nodes in the 2026-12-07 validation run). Every edge is checked against the 1:50m land
  polygons (0 land crossings across all 325 port pairs, tested). Every analysed route is re-validated
  segment by segment; a candidate that crosses the mask can never be labelled (if all do, the API answers
  422), and without the coastline dataset routing is refused (503) instead of using empty land.
- **Edge cost.** `d·(1 + hazard_w·coastal + piracy_w·piracy + storm_w·heavy) × flow × cyclone`, with
  `heavy = max(0, max(Hs/Hs_lim, wind/wind_lim) − 0.6)` (+3 when a limit is exceeded). The cyclone term
  uses the cyclone's position at the time the ship passes. Edges whose gridded open-water depth stays
  below draft + UKC for ≥ 20 km are removed. `flow` credits favourable current through a time factor
  clamped at ≥ 0.6.
- **Heuristic.** `(1 − flow_w·0.4) × great-circle distance` per profile — a provable lower bound on every
  edge's cost per km (all other terms ≥ 1 or ≥ 0, edge length = great-circle length), hence admissible and
  consistent (`test_astar_heuristic_admissible`). Complexity O((V+E) log V) per search; the time-dependent
  cyclone term means optimality holds for the static cost only. The validation suite (E2) compares the
  production A* against an independent Dijkstra implementation.
- **Profiles and labels.** Four profiles (fastest / fuel-efficient / balanced / safest) *generate
  candidates*. Each distinct geometry gets the full analysis. Among feasible candidates (no depth conflict,
  max cyclone risk < 60):
  - **Fastest** = minimum ETA
  - **Fuel-efficient** = minimum fuel
  - **Safest** = minimum (route risk + 1.25 × cyclone risk-hours)
  - **Recommended** = minimum `J = 0.30·(T/Tmin−1)·100 + 0.30·(C/Cmin−1)·100 + 0.40·(R−Rmin) + 0.25·(E−Emin)`
- **Scope of optimality.** Optimal only for each weighted cost on this graph — **not** a global or Pareto
  optimum. The earlier NSGA-II and grid-A* prototypes are kept in `legacy/routing_prototype/` and are not used.

## 5. Voyage performance model

Source: `services/voyage_model.py`. Per segment, using the forecast at the segment's ETA:

1. Added resistance in waves `m = 1 + (0.02 + 0.04·w)·Hs^1.5`, where w = 1 in head seas and 0 in
   following seas. This is a prototype model, not calibrated to any hull.
2. Involuntary speed loss at constant power (P ∝ m·v³): `STW = v_ordered · m^(-1/3)`.
3. Voluntary reduction when `Hs ≥ hs_limit` or `wind ≥ wind_limit`: STW = 0.75 × ordered speed.
4. `SOG = STW + current·cos(current direction − course)`; segment hours = distance / SOG.
5. Fuel (t/day) = `ME_ref·(STW/v_ref)³·(draft/design draft)^(2/3)·m (when slowed) + AUX` — the cube law
   in speed plus the Admiralty 2/3 law, assuming displacement is proportional to draft.
6. ETA ↔ forecast coupling: ordered-speed ETAs → forecast → speeds → ETAs → forecast re-read → final ETAs.
   The residual mismatch is reported per route (`eta_forecast_mismatch_h`; median 0.3 h, max 1.3 h over
   the 52 validation runs), well inside the hourly forecast resolution.

Distances are haversine great-circle distances summed over segments. Distance, ETA, waypoints, segments,
simulator timing and rerouting all come from the same plan.

## 6. Safety, cyclone and depth models

**Safety score** (`safety_engine/safety_risk.py`) is a prototype weighted model, not a probability. Per
waypoint it combines wave and wind relative to the vessel limits, cyclone risk at the ETA, current, depth
status, coastal proximity and illustrative piracy boxes. The waypoint score is
`max(weighted average, 0.85 × worst of wave/wind/cyclone/depth)`. Route risk is the mean over waypoints;
safety = 100 − route risk.

**Cyclone risk** (`services/cyclone_service.py`): inside the 64 / 50 / 34-kt radii the risk is
100 / 88 / 72. Outside, the mariner's 1-2-3 rule applies (avoidance buffer 100/200/300 NM at 24/48/72 h
lead time). Inside the gale field the storm's modelled wind and sea replace lower forecast values (flagged).

**Draft / UKC** (`services/bathymetry.py`): required depth = draft + max(2 m, 20 % of draft), and ≥ 3.5 m
UKC in the Straits of Malacca & Singapore (IMO-adopted Straits rules). Depths come from GEBCO 2020
(replacing ETOPO1, which showed 2–13 m in the Malacca/Singapore lanes; GEBCO shows 31–42 m and 33 m in the
Singapore Strait TSS). Port approaches (40 km), the Singapore Strait and other narrow channels, and cells
within 10 km of the coast are *unverified*. A conflict requires ≥ 20 km of sustained shallow grid.
**Unknown depth is never treated as safe:** without the dataset, or when no part of a route can be
checked, the status is `UNVERIFIED` (not a pass). Port depths in the registry are indicative; they are
compared with draft + 10 % port UKC (`VARUNA_UKC_PORT_FRACTION`, port rules vary) and only produce warnings
(`route_validity.problems`). A World Port Index cross-check was attempted but the NGA service was unavailable.

**Vessel weather thresholds** (`hs_limit_m`, `wind_limit_kt`) come from each class in
`data/vessel_profiles.json` and can be overridden per request (`vessel_overrides`); overrides are
range-checked (NaN / ∞ / implausible values → 422).

## 7. Carbon Intensity Indicator (CII)

Source: `routing_engine/cii_calculator.py`, `routing_engine/imo_cii_constants.py`.

Attained CII = CO₂ / (capacity × distance), CO₂ = fuel × CF (HFO 3.114, LNG 2.750, …), with capacity =
summer-load-line DWT (GT for ro-ro and cruise). This is never scaled by draft. `CII_ref = a·Capacity^−c`
per MEPC.353(78) Table 1 (including size bands and fixed capacities). Required = (1 − Z)·CII_ref, with
Z = 5/7/9/11 % for 2023–26 and 13.625 / 16.25 / 18.875 / 21.5 % for 2027–30 (MEPC 83). Bands use
exp(dᵢ)·required from MEPC.354(78) Table 1, with strict upper bounds. Applies only to ships ≥ 5,000 GT.
The voyage figure is labelled *indicative*: the official CII is annual, includes port and idle time, and
applies G5 corrections, which are not implemented here.

## 8. Dynamic rerouting

Source: `services/voyage_monitor.py`, endpoint `POST /api/voyage/monitor`.

```mermaid
flowchart TD
    start([Vessel at waypoint i<br/>+ sailed progress]) --> refresh[Latest forecast + cyclone hazards]
    refresh --> inspect[Inspect FUTURE segments at their ETAs]
    inspect --> kind{Hazard on the<br/>remaining route?}
    kind -- none --> cont([CONTINUE])
    kind -- "severe cyclone<br/>(risk ≥ 60)" --> sev["4 re-plans to destination<br/>+ slow steaming<br/>+ 3 nearest ports of refuge"]
    kind -- "mild cyclone" --> mild["Near-free detour only<br/>ETA +≤ 5 percent, exposure cut ≥ 50 percent"]
    kind -- "weather-only<br/>(Hs / wind at limits)" --> wx["Alternative cutting hours at limits<br/>by ≥ 50 percent within +10 percent ETA"]
    sev --> eval["Evaluate every option with the same pipeline<br/>distance, ETA, fuel, cost, safety, exposure, depth"]
    mild --> eval
    wx --> eval
    eval --> same{"Within 25 km Hausdorff<br/>of current track?"}
    same -- yes --> cont2(["Not a new route: continue / advise"])
    same -- no --> decide(["REROUTE · SLOW-STEAM · DIVERT to port of refuge"])
```

Re-planned tracks within 25 km (Hausdorff) of the current track never count as a new route (no
oscillation). The sailed history (elapsed time, fuel) is sent by the client (`progress`) and kept as sailed
after speed changes and reroutes. Thresholds are in `services/config.py` (`REROUTE_*`, `WEATHER_REROUTE_*`).

## 9. Data provenance

Every weather point carries `source` and `data_class`; every route response carries `data_provenance`,
`route_validity`, `demo_mode` and `disclaimer`.

| Class | Meaning | Values used? |
|---|---|---|
| `live_model` (`forecast`, `forecast_partial`) | current Open-Meteo model output (analysis + forecast — **not measurements**) | yes |
| `cached_model` (`cached_forecast`) | older than the TTL (3 h) or provider currently failing; age reported | yes, labelled CACHED |
| `stale` (`stale_expired`) | older than `VARUNA_FORECAST_STALE_MAX_S` (24 h) | **no** — values withheld, age reported |
| `synthetic` (`demo`) | deterministic DEMO_MODE field | yes, labelled DEMO, never "live" |
| `none` (`unavailable`, `beyond_horizon`) | no data / past the model horizon | no (calm-water performance, "unknown" risk) |
| **estimated** | ETA, speed loss, fuel, CO₂, CII, cost, safety score | model outputs, never measurements |

Cyclones carry `data_quality`: `complete`, `cached_geometry` (latest GDACS geometry failed; previous
geometry reused, source `cached_gdacs`) or `assumed_radius` (no geometry at all: listed position with a
conservative assumed 300 km 34-kt radius). Partial refreshes set `incomplete`, `failed_events` and mode
`DEGRADED` in `/api/hazards` and `/api/status`.

## 10. Weather data pipeline and rate limiting

*Design note — why "Live data unavailable" happened, and the fix.*

Root cause, confirmed on the running server: at start-up the backend requested a forecast for **every
routing-graph node at once** (~1,000 location-calls within seconds). Open-Meteo's free tier allows 600
calls/min and counts each location of a multi-location request. Every request then returned **HTTP 429**,
the circuit breaker blocked further calls, and the UI fell back to a **simulated** field. The simulated
values were labelled *live* in two places: partial responses were filled with simulated values, and future
ETAs fell back to *current* conditions.

Fixes (`Backend/services/net.py`, `weather_service.py`, `main.py`):

- Client-side call budget (550/min, 4,000/h, 9,000/day) and proper 429 handling (`Retry-After`, reported as
  `RATE_LIMITED`). Only transient errors are retried, with backoff.
- No burst at start-up. A throttled warm-up runs instead (50 cells / 12 s), node weather is best-effort, and
  waypoint weather has priority.
- One hourly series per 0.25° cell is reused for 3 h (memory + disk). If a refresh fails, older data are
  served for up to 24 h, labelled `cached_forecast` with their age.
- **No simulated fallback.** Missing fields are `null`. A point with no data is `unavailable`; past the
  model horizon it is `beyond_horizon`. Downstream models treat missing data explicitly (calm-water
  performance; "unknown" risk, never "safe"). While a provider is failing, data served from cache are
  labelled `cached_forecast` even if they are recent.
- Response validation: malformed JSON, wrong units (converted when known, otherwise dropped), short arrays
  and non-numeric values are rejected and counted (`/api/status` → `weather.schema`).

## 11. Vessel classes

Representative defaults — assumptions, overridable per request (`Backend/data/vessel_profiles.json`).

| Class | DWT | Summer draft | Speed range / service | ME fuel @ ref | Limits Hs / wind |
|---|---|---|---|---|---|
| Container (~8,500 TEU) | 100,000 | 14.5 m | 8–24 / 18 kn | 90 t/d @ 18 kn | 5.0 m / 40 kt |
| Bulk (Kamsarmax) | 82,000 | 14.45 m | 7–15 / 13 kn | 28 t/d @ 13 kn | 5.5 m / 40 kt |
| Tanker (Aframax) | 115,000 | 15.0 m | 7–15.5 / 13.5 kn | 38 t/d @ 13.5 kn | 6.0 m / 45 kt |
| VLCC | 300,000 | 22.0 m | 7–16 / 13 kn | 60 t/d @ 13 kn | 6.5 m / 45 kt |
| General cargo | 12,000 | 8.5 m | 6–15 / 13 kn | 16 t/d @ 13 kn | 4.0 m / 35 kt |
| LNG carrier (gas-fuelled) | 85,000 | 11.5 m | 9–19.5 / 17 kn | 70 t/d LNG @ 17 kn | 5.0 m / 40 kt |
| LPG carrier (VLGC) | 55,000 | 12.0 m | 8–17 / 15 kn | 35 t/d @ 15 kn | 5.0 m / 40 kt |

**What a ship type changes:** fuel, CO₂, cost and the CII reference line, always. The **track** changes only
through draft (vs. gridded depth), weather limits (vs. forecast sea state), and the operating speed, which
sets when forecasts and cyclone positions are read. In calm seas with adequate depth, routes can be
identical across classes. The API returns per-request statements saying which of these factors were
binding (`explanations`).

## 12. Frontend

`Frontend/index.html` is a single-page application (Leaflet 1.9.4, Tailwind CSS via CDN with offline copies
in `Frontend/vendor/`). It is served by the backend at `/` (and `/project/` for older links). Tabs:
*Routing*, *Voyage Sim*, *CII Rating*, *Weather Penalty*, *Weather*, *Directions*, *Decision & Data*, *Logs*.

- Vessel classes, speed/draft ranges and data status come from the backend (`/api/vessels`, `/api/status`).
- The map palette is colour-blind-conscious (Okabe-Ito based); every route also has its own dash pattern
  and on-map label.
- The voyage simulator plays back the backend's voyage plan and calls `/api/voyage/monitor` to reroute,
  sending the sailed history (`progress`) with every check.
- Data labels: FCST (model forecast), CACHED, STALE (values withheld), DEMO (synthetic), NO DATA.

See also [`Frontend/README.md`](../Frontend/README.md).
