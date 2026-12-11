# Varuna — API & data-source audit

Audit date: 2026-10-11. Every status below was verified by a request made on that date and/or an
automated test in this repository. Live status at any time: `GET /api/providers`.

Evidence files: `docs/E2E_REPORT.md` (HTTP end-to-end, 4 server set-ups), `docs/evidence/ui_e2e_results.json`
and screenshots (real browser), `docs/VALIDATION_REPORT.md` (live scenario matrix), `Backend/tests/*`.

## 1. Audit table

| Service | Required capability | Status found | Action | Verification |
|---|---|---|---|---|
| Marine weather — Open-Meteo Marine API | waves, swell, currents at waypoint ETA | Connected but broken: start-up burst caused HTTP 429; partial data filled with simulated values labelled live; no response validation; swell/period not requested | **Fixed + extended**: call budget, 429/Retry-After, cache, no simulated fill; + wave period, swell height/direction/period, wind-sea; unit/length/type validation; unusable payload = provider failure | Live probe (all 9 variables, 240 h); `test_data_resilience` (10), `test_integrations` (validation, recovery); E2E A (forecast at ETA on 4 voyages, outage → CACHED → LIVE), E2E B (malformed JSON, 429), E2E C (offline) |
| Atmospheric weather — Open-Meteo Forecast API | wind, gusts, precipitation | Connected, partial: wind only | **Extended**: gusts, precipitation, visibility, MSL pressure; gusts + visibility used in the safety score and edge costs | Live probe (6 variables, 240 h non-null); `test_integrations::test_extended_fields_parsed_and_used`; E2E A weather point |
| Cyclone tracking — GDACS | position, track, intensity, radii, uncertainty | Connected but broken (fixed in the previous pass: lifetime-peak wind applied to every fix, radii parsing); no uncertainty cone; no structure validation; 20-min retry after failure | **Fixed + extended**: per-fix intensity from radii, observed history, **uncertainty cone** (map + waypoint flag), FeatureCollection validation, 60-s retry after failure | Live parse of current storms (Koguma, Simon, Isaias); `test_integrations::test_gdacs_cone_and_malformed`; `test_rerouting` (6); E2E A severe cyclone across Chennai→Singapore; E2E B (HTTP 500 → UNAVAILABLE → LIVE) |
| Cyclone cross-check — JTWC RSS | independent list of active warnings | Missing | **Implemented** (cross-check only) | Live: feed lists 27W KOGUMA, 20E SIMON, no Indian Ocean system; parser test with fixture; status shown in UI |
| Cyclone history — NOAA IBTrACS ACTIVE | recent provisional best tracks | Missing | **Implemented** as cross-check (not a warning feed) | Live: 586 rows, latest 2026-10-11 00:00, no NI/SI storms; parser test |
| Official warnings — IMD RSMC New Delhi | official North Indian Ocean warnings | Not connected | **Blocked**: only HTML/PDF bulletins, no machine-readable feed found; linked in the UI | Site reachable (HTTP 200, HTML); `mausam.imd.gov.in/responsive/cyclone.php` → 404 |
| Map and tiles — Esri Dark Gray Canvas | basemap, markers, route rendering | Connected (keyless, hardcoded in the frontend, no fallback) | **Kept**, now configured by the backend (`/api/config/map`); automatic fallback to the offline Natural Earth coastline (`/api/land`, previously unused) | Tile HTTP 200 image/jpeg; UI E2E: tiles blocked → offline coastline shown |
| Map tiles — MapTiler | optional styled basemap | Not connected | **Implemented as optional** behind a server-side proxy (key never sent to the browser) | Without key: 403 upstream; E2E D: actionable error + fallback; `test_env_loading_and_validation` (key not in map config) |
| Map tiles — CARTO | alternative keyless basemap | — | **Not used**: raster tiles need a key since 25 Sep 2026 (CARTO docs) | Documentation check |
| Geocoding | port/place names → coordinates | Not connected | **Not required**: voyages use the 26-port registry; Open-Meteo geocoding is keyless if ever needed | Live probe (Chennai → 13.09 N, 80.28 E); port-registry sanity test |
| Port reference — NGA World Port Index | verified port coordinates / depths | Not connected | **Blocked/unverified**: JSON API returned an incomplete list (no Mumbai, Chennai, Colombo), CSV download HTTP 503 | Live probes 2026-10-11; registry depths remain labelled "indicative" |
| Bathymetry — GEBCO 2020 | depth for draft-aware routing | Connected with an inadequate dataset (ETOPO1 added in the previous pass showed 2–13 m in the Malacca/Singapore lanes) | **Replaced by GEBCO 2020** subsets from NOAA ERDDAP (2′ regional + 15–30″ strait tiles), bundled | Malacca lanes 31–42 m, Singapore TSS 33 m, deep water within 0.3 % of ETOPO1; `test_gebco_bathymetry_sanity`; 97 % of Mumbai→Singapore depth-checked (was 86 %) |
| Vessel specifications | ship parameters | Static, documented assumptions | **Kept** (no free authoritative API; Equasis/commercial databases need accounts); overridable per request | `test_voyage_model` (8); E2E A ship-type change |
| Fuel and emissions | consumption, prices, emission factors | Static: IMO CF factors verified; prices indicative | **Kept**; live bunker prices would need a commercial feed | `test_cii_proper` (9) |
| Copernicus Marine | additional ocean currents | Not connected | **Optional**, not needed (Open-Meteo provides currents); requires a free account | STAC catalogue reachable (HTTP 200) |
| AIS vessel tracking | real vessel positions | Not connected | **Optional**, not implemented (not a current requirement; would need e.g. an aisstream.io key) | — |
| Routing engine (internal) | ocean routing + alternatives | Working (fixed in the previous pass) | **Kept**; now also uses gusts, GEBCO depths, uncertainty-cone flags | `test_graph_and_api` (325 port pairs, 0 land crossings); `validate_scenarios.py`; E2E A |

## 2. Findings by category

### CONNECTED AND VERIFIED
- Open-Meteo Marine API and Forecast API — validated responses, 15 variables, forecast read at each waypoint ETA (max |valid time − ETA| ≤ 1.04 h on 4 voyages in E2E A).
- GDACS cyclone feed — event list + geometry; per-fix radii, track, history, uncertainty cone.
- Esri basemap tiles (keyless) with backend-driven configuration and offline fallback.
- Natural Earth 1:50m land mask and `/api/land` offline coastline.
- GEBCO 2020 bathymetry subsets (bundled).
- Internal routing engine, voyage model, rerouting, CII maths.

### CONNECTED BUT BROKEN (found in this audit, fixed and re-tested)
- Weather provider reported **LIVE** when it returned HTTP 200 with an unusable payload → now a provider failure (DEGRADED / UNAVAILABLE). Found by E2E B, fixed, re-run.
- GDACS: after a failure the next attempt waited 20 minutes → now 60 seconds; failures no longer leave the feed down long after the provider recovers.
- GDACS responses were not structure-checked → FeatureCollection / feature validation, counted issues.
- Weather responses were not validated → units, array lengths, value types, location counts validated.
- Bathymetry (ETOPO1) produced false shoals in the Malacca and Singapore traffic lanes → replaced with GEBCO 2020.
- Frontend loaded Leaflet/Tailwind only from CDNs although bundled copies existed → CDN first, bundled fallback (`/vendor`).
- Esri tile URL hard-coded in the frontend, no fallback → `/api/config/map` + automatic offline basemap.
- `/api/land` was implemented but never used by the frontend → now the offline basemap.
- Kolkata (river port, ~71 km straight line from open water in the land mask): inland transit silently excluded → now disclosed in `port_access` and the explanations.
- Fictitious "captain profiles" (made-up names and ships) in the UI → removed (display preferences only).
- `pymoo` listed as a runtime dependency although only the unused NSGA-II prototype imports it → removed from `requirements.txt`.

### MISSING AND IMPLEMENTED
- Extra marine variables (wave period, swell height / direction / period, wind-sea) and atmospheric variables (gusts, precipitation, visibility, MSL pressure); gusts and visibility feed the safety score (weights documented in `safety_risk.py`).
- Cyclone uncertainty cone (GDACS) on the map and as a waypoint flag.
- Independent cyclone cross-check: GDACS vs JTWC RSS vs NOAA IBTrACS ACTIVE (CONSISTENT / MISMATCH / PARTIAL).
- Provider registry with live statuses (`/api/providers`) and a provider table in the UI.
- `.env` loading (real environment wins), start-up configuration validation with actionable messages, `.gitignore` for `.env`.
- Optional MapTiler support through a backend tile proxy.
- Directions view (course legs from the voyage plan), replaced after a reroute.
- Configurable cache directory (`VARUNA_CACHE_DIR`) for isolated test instances.

### REQUIRES DEVELOPER CREDENTIALS (all optional — Varuna runs with no keys)
| Variable | Needed for | Without it |
|---|---|---|
| `MAPTILER_API_KEY` (+ `VARUNA_MAP_TILE_PROVIDER=maptiler`) | MapTiler basemap (proxied) | keyless Esri basemap; offline coastline fallback |
| `OPEN_METEO_API_KEY` | commercial Open-Meteo endpoints / higher limits | free tier (non-commercial, 600/min, 10,000/day) |
| (not implemented) AIS provider key | real vessel positions | simulator replays the planned voyage |
| (not implemented) Copernicus Marine account | extra ocean data | currents from Open-Meteo |
| (not implemented) commercial bunker-price feed | live fuel prices | indicative configurable prices |

### OPTIONAL
Copernicus Marine, AIS, MapTiler, geocoding, live bunker prices — evaluated, not needed for the current features.

### BLOCKED OR UNVERIFIED
- **IMD RSMC New Delhi**: no machine-readable feed found (HTML/PDF bulletins); linked for official warnings.
- **NGA World Port Index**: API returned an incomplete port list and the CSV download returned HTTP 503 on 2026-10-11; port depths stay "indicative".
- **Esri keyless basemap licence**: the service answers without a key and its required attribution is shown, but whether keyless use is permitted for a particular deployment must be confirmed against Esri's terms.
- **Live Indian Ocean cyclone**: no storm was active in the basin during the audit, so the live GDACS → risk path was exercised with real storms in other basins (parsing) and with controlled scenarios (risk, rerouting); a live Indian Ocean case could not be observed.
- **Open-Meteo commercial endpoints** (`customer-*-api.open-meteo.com` with `apikey`): implemented per documentation, not tested (no key available).

## 3. Data flow (verified end to end)

```
Open-Meteo (validated) ─┐
GDACS (validated) ──────┼─► voyage_model.simulate: ETA → forecast at ETA → speed loss / current → SOG → ETA (iterated)
GEBCO / Natural Earth ──┘        │ cyclone risk at ETA (+ cone flag) │ depth / UKC │ safety │ fuel / CO2 / CII / cost
                                  ▼
                 routing_service: 4 A* candidates → full analysis → labels + score → /api/route/calculate
                                  ▼
                 frontend: map (routes, hazards, cyclones, cone), cards, directions, CII, weather, data status
                 simulator → /api/voyage/monitor (same model) → reroute → map + metrics + directions replaced
```

## 4. Configuration and security
- Keys are read only by the backend (environment or `.env`, which is git-ignored); `/api/config/map` never contains a key; MapTiler tiles go through `/api/tiles/maptiler/...`.
- Start-up validation logs errors / warnings (e.g. MapTiler selected without a key) and lists them in `/api/providers`.
- Licences / attribution: Open-Meteo CC BY 4.0 (attribution on the map), GDACS attribution, GEBCO citation (DOI) and "not for navigation", Natural Earth public domain, Esri / OSM / MapTiler attribution per provider.

## 5. Test evidence (executed 2026-10-11 on the final code)

| Suite | Type | Result |
|---|---|---|
| `tests/test_cii_proper.py` | unit (IMO maths, hand-checked) | 9 / 9 PASS |
| `tests/test_voyage_model.py` | unit (speed, ETA, fuel, currents; stubbed weather) | 8 / 8 PASS |
| `tests/test_data_resilience.py` | integration, mocked HTTP (429, 5xx, timeout, stale cache, horizon, partial, API key, budget, GDACS) | 10 / 10 PASS |
| `tests/test_integrations.py` | integration, mocked HTTP (validation, units, malformed JSON, recovery, cone, cross-check parsers, `.env`, config validation, map-key secrecy, GEBCO, ports) | 9 / 9 PASS |
| `tests/test_rerouting.py` | scenario (far / near / across / divert / no safe option / planning) | 6 / 6 PASS |
| `tests/test_graph_and_api.py` | integration (325 port pairs, land crossings, API contract) | 6 / 6 PASS |
| `tests/test_routes.py` | live end to end (4 voyages, invalid inputs) | 5 / 5 PASS |
| `scripts/e2e_check.py` → `docs/E2E_REPORT.md` | HTTP end to end: live server, mock failing provider, offline instance, missing key | 68 PASS / 0 FAIL (first run: 67 / 1 — "provider shown LIVE on malformed payload", fixed, re-run) |
| `scripts/ui_e2e.py` → `docs/evidence/` | real browser (headless Edge): Chennai → Singapore, severe cyclone, reroute, directions, provider table, tile outage | 11 PASS / 0 FAIL |
| `scripts/validate_scenarios.py` → `docs/VALIDATION_REPORT.md` | live scenario matrix (4 routes × 7 vessel classes, speeds, drafts, departure +3/+7 d) + static baseline | 43 PASS / 0 FAIL |

Not tested: Open-Meteo commercial endpoints (no key), MapTiler with a real key (no key), a live Indian Ocean cyclone
(none active), IMD bulletins (no machine-readable feed).

## 6. Limitations
- Forecast horizon: marine data run 240 h from 00:00 UTC of the current day; waypoints later than that are `beyond_horizon` (no values, calm-water performance, "unknown" risk).
- Free-tier throughput: a first request for a new area can wait up to about a minute for call budget; coverage is always reported.
- Model data, not observations; prototype added-resistance and fuel models; safety score is not a probability.
- GEBCO cannot resolve dredged channels, port approaches or the Singapore Strait channels: those stay *unverified*.
- Offline operation: routing, distances, ETA (calm water), fuel, depth checks and CII work without network; weather, cyclones, basemap tiles, fonts and icons need the internet (the UI falls back to the offline coastline and bundled Leaflet/Tailwind; icon glyphs may show as text).

<!-- VALIDATION-RUN:BEGIN (generated by Backend/scripts/validate_scenarios.py) -->

## 7. Dataset and provider verification — validation run 2026-12-07T01:35 UTC

Sections 1-6 above are the audit of 2026-10-11 and are kept unchanged. This section is regenerated by every validation run.

### Live providers (reachability at run time)

| Provider | Endpoint | HTTP | Latency s | Result | Note |
|---|---|---|---|---|---|
| Open-Meteo Marine API | https://marine-api.open-meteo.com/v1/marine | 200 | 1.42 | REACHABLE | valid payload |
| Open-Meteo Forecast API | https://api.open-meteo.com/v1/forecast | 200 | 1.34 | REACHABLE | valid payload |
| Open-Meteo Previous Runs API | https://previous-runs-api.open-meteo.com/v1/forecast | 200 | 2.49 | REACHABLE | valid payload |
| GDACS tropical-cyclone events | https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH | 200 | 4.05 | REACHABLE | valid payload |
| JTWC RSS (cross-check) | https://www.metoc.navy.mil/jtwc/rss/jtwc.rss | 200 | 1.85 | REACHABLE | 4608 chars |
| NOAA IBTrACS ACTIVE (cross-check) | https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.ACTIVE.list.v04r01.csv | 200 | 2.66 | REACHABLE | 21249 bytes |
| NOAA AviationWeather METAR (validation reference) | https://aviationweather.gov/api/data/metar | 200 | 3.48 | REACHABLE | valid payload |
| IBTrACS v04r01 NI (validation reference) | https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.NI.list.v04r01.csv | 200 | 3.38 | REACHABLE | 27919356 bytes |
| Natural Earth 1:10m (validation reference) | https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_land.geojson | 200 | 1.54 | REACHABLE | 3573430 bytes |
| MARNET / searoute-py (validation reference) | https://raw.githubusercontent.com/genthalili/searoute-py/main/searoute/data/marnet_searoute.geojson | 200 | 1.43 | REACHABLE | 154069 bytes |

### Bundled datasets (integrity)

| Dataset | File | SHA-256 | Check | Result |
|---|---|---|---|---|
| Natural Earth 1:50m land (routing mask) | Backend/data/coastline/land_50m_indian_ocean.json | d1f4490a97fc2d04... | 311 features, parsed | OK |
| GEBCO 2020 subsets (bathymetry) | Backend/data/bathymetry/gebco2020_indian_ocean.npz | c49a0592f47abf8d... | 9 grids (singapore, malacca, kutch, khambhat, palk, hormuz, hooghly, babelmandeb, region) | OK |
| Vessel profiles | Backend/data/vessel_profiles.json | 6c691c48fa78ae51... | 7 classes | OK |

### Independent reference datasets used by the validation

| Dataset | Source | Retrieved | Licence | SHA-256 (raw) |
|---|---|---|---|---|
| IBTrACS v04r01, North Indian basin list (NI) | https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.NI.list.v04r01.csv | 2026-12-06T19:33 | NOAA NCEI public data (cite IBTrACS) | 34b6a7ead2fb30c2 |
| Natural Earth 1:10m physical land polygons | https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_land.geojson | 2026-12-06T19:34 | Public domain (naturalearthdata.com/about/terms-of-use) | 1ac90796408bc6ad |
| MARNET maritime network (Eurostat SeaRoute) as packaged by searoute-py | https://raw.githubusercontent.com/genthalili/searoute-py/main/searoute/data/marnet_searoute.geojson | 2026-12-06T19:34 | searoute-py repository licence: Apache-2.0 | 699bfecdee086c69 |
| Wikipedia page summary 'Malaccamax' | https://en.wikipedia.org/api/rest_v1/page/summary/Malaccamax | 2026-12-06T19:34 | CC BY-SA 4.0 | 77598ed3d7711004 |
| METAR surface observations (NOAA AviationWeather.gov Data API) | https://aviationweather.gov/api/data/metar | 2026-12-06T19:36 | US Government public data | e382168e47663acb |
| Open-Meteo Previous Runs API (archived forecasts at fixed lead days; same provider VARUNA uses) | https://previous-runs-api.open-meteo.com/v1/forecast | 2026-12-06T19:36 | CC BY 4.0 (Open-Meteo) | per-request hash |
| IMO CO2 conversion factors Cf | https://www.imo.org/ (IMO resolution MEPC.364(79), Annex: 2022 Guidelines on the method of calculation of the attained EEDI, para 2.2.1, table of Cf values) | 2026-12-06T19:34 | IMO publication (factual constants) | per-request hash |

<!-- VALIDATION-RUN:END -->
