# VARUNA validation report

*Maritime decision-support prototype — not a certified navigation system.* Generated 2026-12-07T01:35:46 UTC by `python Backend/scripts/validate_scenarios.py` (single entry point).

## 1. Summary

**Experiments: 9 PASS, 4 FAIL, 0 NOT VALIDATED** (93 / 106 individual checks passed; 5 failed; 8 not validated).

| ID | Experiment | Validation level | Status | Key result |
|---|---|---|---|---|
| E0 | Formula verification and classification | Algorithm correctness | **PASS** | 17 formulas: 5 established formula, 2 published constant, 5 engineering approximation, 5 self-designed model. |
| E1 | Route accuracy against an independent maritime network | Independent external benchmarking | **PASS** | Mean absolute percentage error 6.0 % (signed mean -6.0 %; 4.95 % on the 11 pairs whose endpoints are within 50 km of MARNET). The pre-registered expectation of a POSITIVE bias was not observed: VARUNA's string-pulled tra |
| E2 | Algorithm validation: production A* vs independent Dijkstra | Algorithm correctness | **PASS** | Production A* reached the Dijkstra optimum in 112/112 cases with 137 vs 262 mean expansions. |
| E3 | Geographical validation against an independent higher-resolution coastline | Independent external benchmarking | **FAIL** | 42 distinct tracks; 2 open-water samples on 1:10m land; median clearance 123.0 km, minimum 0.01 km. |
| E4 | Depth validation: draft, under-keel clearance and unknown depth | Internal model consistency | **FAIL** | UKC rule exact; real 4-11 m shelf at 21.10N 88.70E rejected for 14.5 m (CONFLICT); unknown / missing depth never 'ok'; but the Malacca transit is depth-'ok' up to ~21.7 m draught vs the published 20.5 m Malaccamax limit. |
| E5 | Historical cyclone replay against IBTrACS best tracks | Independent external benchmarking | **FAIL** | Observed gale-force hours, baseline vs recommended (sum of 4 storms): 42.8 h -> 0.0 h; mean extra distance 16.67 %. |
| E6 | Weather validation: archived forecasts vs observations | Real-world validation (observations) | **PASS** | Day-0 wind MAE 2.68 kt (bias +0.34) over 1715 matched hours |
| E7 | Fuel validation: route comparison and sensitivity | Simulation-based validation | **FAIL** | Estimated fuel of the fuel-optimised route vs the shortest route: mean +1.69 % (estimated, synthetic environment). |
| E8 | Emissions validation: CO2 and indicative CII cross-check | Independent external benchmarking | **PASS** | Emission arithmetic and constants agree with the IMO factors to rounding precision. |
| E9 | Reliability: failure handling, invalid input, rerouting | Internal model consistency | **PASS** | 7/7 suites passed. |
| E10 | Scalability: port pairs, graph size, repeated requests, cold vs warm | Internal model consistency | **PASS** | Warm DEMO requests p50 0.27 s / p95 0.71 s; cold start 2.4 s. |
| E11 | Live scenario matrix: directional consistency with live data | Internal model consistency | **PASS** | 35/35 directional checks passed. |
| E12 | Controlled-cyclone baseline: static route vs VARUNA | Simulation-based validation | **PASS** | 8/8 baseline checks passed. |

### Production issues discovered (reported, not fixed)

- **E3**: paradip->singapore (fastest): 2 samples (3.98 km) on Natural Earth 1:10m land outside port zones at 1.338N 103.420E; 1.329N 103.435E - land present at 1:10m but not in the 1:50m mask used for routing.
- **E4**: PRODUCTION LIMITATION: for a 21.5 m draught VARUNA classifies 1120 km of the Malacca transit as depth-'ok' (shallowest 'ok' GEBCO cell 26.0 m), i.e. it would allow drafts up to ~21.7 m, whereas the published Malaccamax draught is 20.5 m (strait ~25 m). The 2-arc-minute / 30-arc-second GEBCO grid does not resolve the charted shoals; a hard draught limit for the Straits is missing. (The whole route was still flagged CONFLICT because of other stretches: 25.39N 55.09E (gridded depth 24 m < required 25.8 m); 25.57N 55.19E (gridded depth 21 m < required 25.8 m).) Reported, not fixed.
- **E7**: The 'fuel_efficient' search profile is a weighted heuristic (distance x weather / current / wave terms evaluated at node ETAs), not a fuel minimiser: in mumbai->singapore (+2.4 %), chennai->singapore (+1.8 %), mumbai->colombo (+3.2 %), dubai->mumbai (+2.4 %) its route burns more than the shortest route when evaluated by the voyage model.

## 2. Validation levels

| Level | Meaning in this report |
|---|---|
| Algorithm correctness | the code does what the algorithm / formula prescribes (proofs, exhaustive checks, independent re-implementation) |
| Internal model consistency | outputs respond to inputs in the directions and magnitudes the model itself defines |
| Simulation-based validation | behaviour in controlled synthetic or replayed scenarios (model outputs, not measurements) |
| Independent external benchmarking | comparison with an independently produced dataset or model (not observations of the real voyage) |
| Real-world validation | comparison with independent observations of the real world |

No experiment here validates VARUNA against real voyages (sailed tracks, noon-report fuel, AIS). Every fuel or
exposure "saving" in this report is a **model estimate**.

## 3. Architecture and algorithms

VARUNA is a maritime routing **decision-support prototype** (FastAPI backend + single-page Leaflet frontend).
A request flows through: vessel resolution -> live / cached hazards (GDACS cyclones, Open-Meteo forecasts read at each
waypoint ETA) -> four weighted A* searches over a land-checked graph (354 nodes: hand-placed corridors, generated
offshore lanes, a 2.5 deg open-sea lattice; edges sampled for coast clearance, piracy boxes and GEBCO depth) -> string
pulling and densification -> one voyage model (speed loss, currents, ETA, fuel) for every distinct candidate -> safety,
depth, cyclone-exposure and indicative CII analysis -> metric-based labelling (fastest / fuel-efficient / safest /
recommended). A voyage monitor re-checks the remaining route en route and reroutes on cyclone or weather hazards.

| Layer | Module(s) |
|---|---|
| API | `Backend/routes/*` (schemas, admin security) |
| Routing | `Backend/routing_engine/engine.py` (graph, A*, string pull), `land_mask.py`, `clearance.py` |
| Voyage model | `Backend/services/voyage_model.py`, `route_plan.py` |
| Hazards / data | `services/weather_service.py`, `cyclone_service.py`, `bathymetry.py`, `net.py` |
| Safety / emissions | `safety_engine/*`, `routing_engine/cii_calculator.py` |
| Rerouting | `services/voyage_monitor.py` |

**Algorithms.** A* (Hart, Nilsson & Raphael 1968) with edge cost
`d (1 + hazard_w H + piracy_w P + storm_w S) x flow x cyclone` and heuristic `h = (1 - 0.4 flow_w) x great-circle`;
the cyclone factor uses the storm position at the time the vessel reaches the edge. Voyage model:
`STW = v m^(-1/3)`, `SOG = STW + current`, `ME = ME_ref (v/v_ref)^3 (T/T_d)^(2/3)`, fuel = sum hours/24 x (ME + AUX).
Full formula list and verification: `docs/FORMULA_VALIDATION.md`.

## 4. Datasets and provenance

All independent references are frozen in `docs/reference_data/` with provenance in `docs/reference_data/PROVENANCE.json` (source URL, retrieval time, SHA-256 of the raw download, version, licence, transformation).

| Dataset | Nature | Version | Retrieved (UTC) | File | Independence |
|---|---|---|---|---|---|
| IBTrACS v04r01, North Indian basin list (NI) | OBSERVED best-track analyses (post-season reanalysed), not forecasts | v04r01 | 2026-12-06T19:33 | docs/reference_data/ibtracs_v04r01_NI_amphan_tauktae_biparjoy_michaung.csv | Independent of VARUNA (VARUNA uses GDACS live advisories, never IBTrACS best tracks for routing). |
| Natural Earth 1:10m physical land polygons | reference | 5.2.0-pre | 2026-12-06T19:34 | docs/reference_data/ne_10m_land_indian_ocean.geojson | Higher-resolution (1:10m, ~5x more detailed) coastline than VARUNA's bundled 1:50m mask. Same producer (Natural Earth), so it is an independent resolution check, not an independent survey. |
| MARNET maritime network (Eurostat SeaRoute) as packaged by searoute-py | reference | {"sha": "f7fc29535c7538be63294091baa6c4acbaf578de", "date": "2026-11-28T23:25:00Z"} | 2026-12-06T19:34 | docs/reference_data/marnet_searoute.geojson | Independently produced maritime network. Shortest paths on it are a MODEL reference (network distance), not official published port-to-port distances. |
| Wikipedia page summary 'Malaccamax' | reference | revision 1352363188 (2026-05-03T19:40:13Z) | 2026-12-06T19:34 | docs/reference_data/malaccamax_wikipedia_summary.json | Secondary encyclopaedic source for the Malacca Strait draught limit (tertiary reference; not a chart). |
| METAR surface observations (NOAA AviationWeather.gov Data API) | OBSERVED (airport surface observations on islands / coasts; 10 m wind, QNH / SLP) | hours=168 per station, window ending at retrieval | 2026-12-06T19:36 | docs/reference_data/metar_observations_indian_ocean.csv | Independent of Open-Meteo / VARUNA (in-situ instruments, not model output). |
| Open-Meteo Previous Runs API (archived forecasts at fixed lead days; same provider VARUNA uses) | MODEL FORECASTS issued before the valid time (lead 0 / 1 / 2 / 3 / 5 days) | best_match (default) model blend | 2026-12-06T19:36 | docs/reference_data/openmeteo_previous_runs_at_metar_stations.csv | This is the system under test (VARUNA's weather source), compared with the METAR observations. |
| IMO CO2 conversion factors Cf | reference | MEPC.364(79) (same values as MEPC.308(73)) | 2026-12-06T19:34 | docs/reference_data/imo_co2_conversion_factors.json | TRANSCRIBED by the validation author from the IMO guideline table (IMO documents need an IMODOCS login; not downloaded). Treat as a manually entered reference. |

Reference status this run: ibtracs: frozen copy from 2026-12-06T19:33 UTC; ne_10m_land: frozen copy from 2026-12-06T19:34 UTC; marnet: frozen copy from 2026-12-06T19:34 UTC; malaccamax: frozen copy from 2026-12-06T19:34 UTC; metar: frozen copy from 2026-12-06T19:36 UTC; imo_cf: frozen copy from 2026-12-06T19:34 UTC

## 5. Experiments

### E0 — Formula verification and classification

**Status: PASS** · Level: Algorithm correctness · Runtime 0.0 s

**Objective.** List every formula the prototype uses, classify it and verify its implementation numerically.

**Hypothesis.** Each implementation reproduces its stated formula; established formulas agree with independent references.

**Functions under test.** `see the formula table`

**Formulas.**

- `see docs/FORMULA_VALIDATION.md`

**References.**

- Vincenty (1975) Direct and inverse solutions of geodesics on the ellipsoid, Survey Review 23(176) — https://doi.org/10.1179/sre.1975.23.176.88 (version: -; independent WGS84 reference implementation in common.py)

**Inputs.** `{"points": "VARUNA port registry (26 ports) and the E1 pairs"}`

**Controlled variables.**

- pure functions, no network

**Methodology.** Compare each implementation with an independent re-implementation or a published value; formulas that are self-designed scoring models are verified for internal properties only and marked as such.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:32:43 UTC).**

- haversine == independent haversine (rel. diff <= 0.01 %; radius 6371.0 vs 6371.0088 km)
- spherical vs WGS84 distance difference reported (expected <= 0.6 %); bearings within 0.5 deg
- documented anchor values reproduced exactly (wave penalty, 1-2-3 buffer, Rankine anchors, cost arithmetic)
- self-designed models: NOT VALIDATED externally (internal properties only)

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| haversine = independent haversine | <= 0.01 % | max 0.00014 % over 325 port pairs; engine/route_plan copies identical | PASS |
| spherical vs WGS84 (Vincenty) distance | <= 0.6 % | max 0.526 % | PASS |
| initial bearing vs WGS84 azimuth | <= 0.5 deg | max 0.189 deg | PASS |
| wave penalty anchors (4 m head 1.48, following 1.16) | 1.48 / 1.16 | 1.4800 / 1.1600 | PASS |
| constant-power speed loss STW = v m^(-1/3) | 16.443 kn | 16.44 kn | PASS |
| 1-2-3 rule buffer (100/200/300 NM at 24/48/72 h) | 185.2 / 370.4 / 555.6 km | 185.2 / 370.4 / 555.6 | PASS |
| Rankine vortex anchors (vmax at RMW, 34 kt at R34) | 100 kt / 34 kt | 99.9 / 34.0 kt | PASS |
| cyclone risk score non-increasing with distance | monotonic | 100.0 -> 0.0 | PASS |
| voyage cost arithmetic | 122000 | 122000 | PASS |
| self-designed scoring models validated externally | calibration data | 5 self-designed models; no calibration data | NOT VALIDATED |

Key metrics: formulas = 17

Evidence: `docs/evidence/validation/e0_formulas.csv`

**Limitations.**

- Passing a formula check proves the implementation matches the stated formula, not that the formula describes real ships or storms (see E6 / E7 for what could be checked externally).

**Interpretation.** 17 formulas: 5 established formula, 2 published constant, 5 engineering approximation, 5 self-designed model.

### E1 — Route accuracy against an independent maritime network

**Status: PASS** · Level: Independent external benchmarking · Runtime 1.4 s

**Objective.** Quantify how far VARUNA's shortest feasible route distance departs from an independently built maritime routing network between the same endpoints.

**Hypothesis.** VARUNA's shortest-distance ('fastest', no weather) route length is within 10 % (MAPE) of the MARNET network shortest path between identical endpoints.

**Functions under test.** `routing_engine.engine.plan_route_variants(profiles=['fastest'], weather=None, hazard=None)`; `routing_engine.engine.snap_to_water`; `services.route_plan.build_plan (haversine segment sum)`

**Formulas.**

- `d = sum over segments of 2R asin(sqrt(sin^2(dphi/2) + cos phi1 cos phi2 sin^2(dlambda/2)))`
- `abs error = |D_varuna - D_ref|; % error = (D_varuna - D_ref) / D_ref x 100; MAPE = mean |% error|`

**References.**

- MARNET / Eurostat SeaRoute network (searoute-py packaging) — https://raw.githubusercontent.com/genthalili/searoute-py/main/searoute/data/marnet_searoute.geojson (version: {"sha": "f7fc29535c7538be63294091baa6c4acbaf578de", "date": "2026-11-28T23:25:00Z"}; docs/reference_data/marnet_searoute.geojson (frozen copy, SHA-256 in PROVENANCE.json))

**Inputs.** `{"pairs": ["mumbai->singapore", "chennai->singapore", "mumbai->colombo", "colombo->singapore", "dubai->mumbai", "salalah->colombo", "cochin->chennai", "vizag->port_blair", "kandla->dubai", "chennai->chittagong", "jnpt->salalah", "tuticorin->colombo", "paradip->singapore", "mormugao->cochin"], "speed_kn": 18.0, "profile": "fastest (pure distance cost)"}`

**Controlled variables.**

- identical endpoints: VARUNA's water-snapped port points are used as both routes' endpoints
- identical domain: MARNET restricted to lon 30-125 E, lat 40 S-35 N (VARUNA's region)
- no weather, no cyclones, no draft limit (pure geometric shortest feasible route)
- both distances on the same sphere (independent haversine, R = 6371.0088 km)

**Methodology.** Reference distance = great-circle leg from the VARUNA start point to the nearest MARNET node + Dijkstra shortest path on MARNET (independent implementation) + leg from the nearest MARNET node to the VARUNA end point. VARUNA distance = production plan total. Errors per pair, MAPE overall.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:28:04 UTC).**

- MAPE <= 10 % (planning-grade agreement; VARUNA keeps coastal clearance lanes 8-160 km offshore while MARNET follows traffic lanes, so a few % systematic excess is expected)
- every pair |% error| <= 20 %

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| MAPE <= 10 % | <= 10 % | 6.03 % over 14 pairs | PASS |
| every pair /% error/ <= 20 % | <= 20 % | max 13.90 % | PASS |
| production distance equals independent haversine sum | < 0.5 km | 0.0 km | PASS |
| comparison with OFFICIAL published distance tables (e.g. NGA Pub. 151) | official table values | not retrieved: no machine-readable official table was accessible; MARNET is a model reference | NOT VALIDATED |

Key metrics: pairs = 14; mape_pct = 6.03; mean_signed_pct = -6.03; max_abs_pct = 13.90; mean_abs_error_km = 119.60; marnet_edges_in_domain = 1958; max_snap_km = 178.70; haversine_consistency_max_km = 0.00; mape_pct_snap_le_50km = 4.95; pairs_snap_le_50km = 11

![E1](evidence/graphs/e1_route_accuracy.png)

Evidence: `docs/evidence/validation/e1_route_accuracy.csv`

**Limitations.**

- MARNET is an independent network MODEL; agreement shows consistency with another routing model, not with sailed distances.
- Differences have both signs by construction: VARUNA keeps clearance lanes off the coast (longer); MARNET is a coarse polyline network and its reference adds straight snap legs from the endpoints to the nearest MARNET node (longer).
- Pairs whose endpoint is > 50 km from the MARNET network carry a long straight snap leg; a sensitivity MAPE without them is reported.
- Official port-to-port distance tables (NGA Pub. 151) were not available in machine-readable form: NOT VALIDATED.

**Interpretation.** Mean absolute percentage error 6.0 % (signed mean -6.0 %; 4.95 % on the 11 pairs whose endpoints are within 50 km of MARNET). The pre-registered expectation of a POSITIVE bias was not observed: VARUNA's string-pulled tracks are on average shorter than the coarser MARNET polylines plus snap legs.

### E2 — Algorithm validation: production A* vs independent Dijkstra

**Status: PASS** · Level: Algorithm correctness · Runtime 67.5 s

**Objective.** Verify that the production A* returns minimum-cost paths and that its heuristic is admissible and consistent.

**Hypothesis.** On identical graphs, costs and constraints the production A* path cost equals the independent Dijkstra optimum in every case, with fewer node expansions.

**Functions under test.** `routing_engine.engine._search (production A*)`; `routing_engine.engine._edge_cost`; `routing_engine.engine.heuristic_factor`; `services.bathymetry.edge_blocked`

**Formulas.**

- `edge cost c(u,v) = d (1 + hazard_w H + piracy_w P + storm_w S) x flow factor`
- `h(n) = (1 - flow_w (1 - 0.6)) x greatcircle(n, destination)`
- `admissible: h(n) <= h*(n) (exact cost-to-go); consistent: h(u) <= c(u,v) + h(v)`

**References.**

- Hart, Nilsson, Raphael (1968) A formal basis for the heuristic determination of minimum cost paths, IEEE Trans. SSC 4(2):100-107 — https://doi.org/10.1109/TSSC.1968.300136 (version: -; standard algorithm reference (optimality of A* with a consistent heuristic))
- Dijkstra (1959) A note on two problems in connexion with graphs, Numer. Math. 1:269-271 — https://doi.org/10.1007/BF01386390 (version: -; standard algorithm reference)

**Inputs.** `{"pairs": 14, "profiles": ["fastest", "fuel_efficient", "recommended", "safest"], "weather": ["none", "DEMO synthetic node field"], "vessel": "container", "draft_m": 14.5, "speed_kn": 18.0}`

**Controlled variables.**

- identical inputs captured from the production planner (spy on engine._search, restored afterwards)
- identical edge-cost function and draft constraint
- static costs (no cyclones: time-dependent costs break the optimality guarantee of both algorithms)
- fixed departure, deterministic DEMO weather

**Methodology.** For every pair x profile x weather case: run production A* and the independent Dijkstra (median of 3 runs for time; tracemalloc peak for memory; heap pops counted the same way). Recompute the A* path cost with the shared cost function. Compute exact cost-to-go h* by reverse Dijkstra and test h <= h* on every reachable node and h(u) <= c(u,v) + h(v) on every edge.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:28:06 UTC).**

- A* cost == Dijkstra cost (relative difference <= 1e-9) in 100 % of cases
- zero admissibility and zero consistency violations (tolerance 1e-9)
- A* expands no more nodes than Dijkstra on average

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| A* cost equals Dijkstra optimum | 100 % of cases | 112/112 (max rel. diff 3.35e-16) | PASS |
| heuristic admissible (h <= h*) | 0 violations | 0 violations on 39648 node checks | PASS |
| heuristic consistent (h(u) <= c(u,v) + h(v)) | 0 violations | 0 violations on 343784 edge checks | PASS |
| A* expands fewer nodes than Dijkstra (mean) | A* <= Dijkstra | 137 vs 262 heap pops | PASS |

Key metrics: cases = 112; cases_with_both_paths = 112; equal_cost_cases = 112; max_relative_difference = 3.351e-16; identical_paths = 112; mean_astar_expanded = 137.38; mean_dijkstra_pops = 262.36; mean_astar_ms = 22.56; mean_dijkstra_ms = 39.36; mean_astar_peak_kib = 16.11; mean_dijkstra_peak_kib = 27.15; admissibility_nodes_checked = 39648; admissibility_violations = 0; consistency_edges_checked = 343784; consistency_violations = 0; graph_nodes = 354; graph_undirected_edges = 1533

![E2](evidence/graphs/e2_astar_vs_dijkstra.png)

Evidence: `docs/evidence/validation/e2_astar_vs_dijkstra.csv`

**Limitations.**

- Optimality is proven for static costs only; with moving cyclones the edge cost depends on arrival time and neither algorithm guarantees optimality (time-dependent shortest path).
- The candidate path is post-processed (string pulling, densification) after the search; this experiment validates the search, not the post-processing.

**Interpretation.** Production A* reached the Dijkstra optimum in 112/112 cases with 137 vs 262 mean expansions.

### E3 — Geographical validation against an independent higher-resolution coastline

**Status: FAIL** · Level: Independent external benchmarking · Runtime 14.1 s

**Objective.** Check every route segment for land crossings and measure coastline clearance and dataset coverage.

**Hypothesis.** No VARUNA route (all four labels, 14 pairs) touches land in the Natural Earth 1:10m coastline outside the port approach zones.

**Functions under test.** `routing_engine.land_mask.validate_route_land_safety (1:50m, production)`; `routing_engine.engine.plan_route_variants`; `services.bathymetry.depth_m (coverage)`

**Formulas.**

- `sample every 2 km along each segment; clearance = distance to the nearest 1:10m coastline segment (local equirectangular projection at the sample latitude)`

**References.**

- Natural Earth 1:10m land — https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_land.geojson (version: 5.2.0-pre; docs/reference_data/ne_10m_land_indian_ocean.geojson (clipped, frozen))

**Inputs.** `{"pairs": 14, "labels": ["fastest", "fuel_efficient", "recommended", "safest"], "port_zone_km": 40.0, "sample_step_km": 2.0}`

**Controlled variables.**

- DEMO synthetic node weather (deterministic)
- no cyclones
- container, draft 14.5 m, 18 kn

**Methodology.** Generate the four candidate tracks per pair with the production planner; re-check them with the production 1:50m mask; then test 2-km samples and every segment against the independent 1:10m land polygons; report samples on land, clearance statistics outside port approach zones and GEBCO coverage.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:29:13 UTC).**

- 0 land crossings with the production 1:50m mask
- 0 samples on 1:10m land outside the 40-km port approach zones
- hydrographic (ENC / charted) verification is reported NOT VALIDATED unless a chart source is available

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| 0 crossings with the production 1:50m mask | 0 | 0 | PASS |
| 0 samples on independent 1:10m land outside port zones | 0 | 2 samples (3.98 km) | FAIL |
| verification against official hydrographic charts (ENC) | ENC / charted data | no ENC or charted data accessible; GEBCO is a grid, not a chart | NOT VALIDATED |

Key metrics: routes_checked = 42; labels_checked = 56; crossings_50m = 0; samples_on_10m_land_outside_port_zones = 2; km_on_10m_land_outside_port_zones = 3.98; segments_crossing_10m_land_open_water = 0; samples_on_10m_land_inside_port_zones = 40; min_clearance_km = 0.01; p5_clearance_km = 20.70; median_clearance_km = 123.00; mean_gebco_coverage = 1.00

![E3](evidence/graphs/e3_geography.png)

Evidence: `docs/evidence/validation/e3_geography.csv`

**Findings.**

- paradip->singapore (fastest): 2 samples (3.98 km) on Natural Earth 1:10m land outside port zones at 1.338N 103.420E; 1.329N 103.435E - land present at 1:10m but not in the 1:50m mask used for routing.

**Limitations.**

- Natural Earth 1:10m and 1:50m share a producer; agreement is a resolution check, not an independent hydrographic survey.
- Port approach zones (40 km) are excluded because both datasets end at generalised coastlines where ports sit; the samples on land there are reported separately.
- Clearance is computed in a local equirectangular projection (error < 1 % below 35 deg latitude).

**Interpretation.** 42 distinct tracks; 2 open-water samples on 1:10m land; median clearance 123.0 km, minimum 0.01 km.

### E4 — Depth validation: draft, under-keel clearance and unknown depth

**Status: FAIL** · Level: Internal model consistency · Runtime 2.2 s

**Objective.** Verify the draft / UKC rules, shallow-water rejection on real gridded depths, and that unknown or missing depth is never reported as safe; compare the implied Malacca draught limit with a published value.

**Hypothesis.** Required depth follows the documented rule; real shallow open water is rejected; missing data yields UNVERIFIED; drafts above the published Malaccamax draught are not reported as verified-safe in the strait.

**Functions under test.** `services.bathymetry.required_depth_m`; `services.bathymetry.classify`; `services.bathymetry.route_draft_check`; `services.bathymetry.edge_blocked`; `routing_engine.engine.plan_route_variants(draft_m=...)`

**Formulas.**

- `required depth = T + max(UKC_min, f x T) (open sea; UKC_min = 2 m, f = 0.20)`
- `inside the Straits of Malacca & Singapore: T + max(2 m, 0.20 T, 3.5 m)`
- `conflict only if the deepest cell of the 3x3 neighbourhood < required over >= 20 km`

**References.**

- GEBCO Compilation Group (2020) GEBCO 2020 Grid (bundled subset) — https://doi.org/10.5285/a29c5465-b138-234d-e053-6c86abc040b9 (version: 2020; Backend/data/bathymetry/gebco2020_indian_ocean.npz (production data, not independent))
- Malaccamax (draught 20.5 m; strait 25 m deep) — https://en.wikipedia.org/api/rest_v1/page/summary/Malaccamax (version: revision 1352363188 (2026-05-03T19:40:13Z); docs/reference_data/malaccamax_wikipedia_summary.json (tertiary source))

**Inputs.** `{"drafts_m": [4, 6, 8, 10, 12, 14.5, 16, 18, 20.5, 22, 24], "shallow_search": "lat 5-23 N, lon 66-95 E, 0.1 deg", "malacca_case": "VLCC Dubai -> Singapore, drafts 20.5 m and 21.5 m"}`

**Controlled variables.**

- real GEBCO grid (no synthetic depths) except the explicit missing-data fixture
- port approach zones excluded where noted
- fixtures restored after use

**Methodology.** (a) independent re-implementation of the UKC rule; (b) deterministic scan of GEBCO for a 30 km open-water segment < 12 m deep, checked with drafts that must fail / pass; (c) graph edges removed vs draft must be monotonic; (d) narrow-water route and a missing-dataset fixture must give UNVERIFIED; (e) samples inside the Malacca box classified 'ok' for a draft above the published Malaccamax draught.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:29:28 UTC).**

- UKC rule matches the independent implementation for every draft (|diff| < 1e-6 m)
- shallow real segment: CONFLICT for draft 14.5 m and PASS_OPEN_WATER for a draft whose required depth fits
- edges blocked by draft are non-decreasing in draft
- missing / unverifiable depth is never PASS ('ok')
- no Malacca-box sample is 'ok' for a draft > 20.5 m (published Malaccamax draught)

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| UKC rule = independent implementation | < 1e-6 m (2-dp rounding allowed: 0.005) | max /diff/ 0.0000 m over 22 cases | PASS |
| real shallow segment rejected for draft 14.5 m | CONFLICT | CONFLICT (21.10N 88.70E, GEBCO 4-11 m) | PASS |
| same segment accepted for a shallow draft | PASS_OPEN_WATER | PASS_OPEN_WATER at draft 1.5 m | PASS |
| edges blocked non-decreasing with draft | monotonic | {4: 0, 6: 2, 8: 2, 10: 2, 12: 7, 14.5: 7, 16: 9, 18: 9, 20.5: 10, 22: 12, 24: 21} | PASS |
| unverifiable (narrow water) route is not a pass | UNVERIFIED | UNVERIFIED | PASS |
| missing bathymetry -> UNVERIFIED, never 'ok' | unverified / UNVERIFIED | unverified / UNVERIFIED | PASS |
| draft above published Malaccamax (20.5 m) not verified-safe in Malacca | 0 km 'ok' for 21.5 m | 1120 km 'ok'; min gridded depth there 26.0 m; implied max draft 21.7 m | FAIL |
| GEBCO depths vs charted depths (ENC) | charted soundings | no chart data accessible | NOT VALIDATED |

![E4](evidence/graphs/e4_depth.png)

Evidence: `docs/evidence/validation/e4_depth.csv`

**Findings.**

- PRODUCTION LIMITATION: for a 21.5 m draught VARUNA classifies 1120 km of the Malacca transit as depth-'ok' (shallowest 'ok' GEBCO cell 26.0 m), i.e. it would allow drafts up to ~21.7 m, whereas the published Malaccamax draught is 20.5 m (strait ~25 m). The 2-arc-minute / 30-arc-second GEBCO grid does not resolve the charted shoals; a hard draught limit for the Straits is missing. (The whole route was still flagged CONFLICT because of other stretches: 25.39N 55.09E (gridded depth 24 m < required 25.8 m); 25.57N 55.19E (gridded depth 21 m < required 25.8 m).) Reported, not fixed.

**Limitations.**

- All positive results are internal: the only depth data are GEBCO grids; charted depths (ENC) were not available.
- Tides, squat and heel are not modelled; UKC fractions are engineering rules.
- Malaccamax is a tertiary (encyclopaedic) reference; it is used as an order-of-magnitude bound.

**Interpretation.** UKC rule exact; real 4-11 m shelf at 21.10N 88.70E rejected for 14.5 m (CONFLICT); unknown / missing depth never 'ok'; but the Malacca transit is depth-'ok' up to ~21.7 m draught vs the published 20.5 m Malaccamax limit.

### E5 — Historical cyclone replay against IBTrACS best tracks

**Status: FAIL** · Level: Independent external benchmarking · Runtime 8.0 s

**Objective.** Replay four North Indian Ocean cyclones and compare a cyclone-unaware route with VARUNA's cyclone-aware routes, scoring both against the OBSERVED storm tracks.

**Hypothesis.** Planning with only the information available at departure, VARUNA's cyclone-aware recommended route reduces observed gale-force exposure relative to the cyclone-unaware baseline, at <= 35 % extra distance.

**Functions under test.** `routing_engine.engine.plan_route_variants(hazard={'cyclones': [forecast]})`; `services.cyclone_service.make_track / position_at / risk_at`; `services.route_plan.build_plan`

**Formulas.**

- `forecast at T0: persistence of the 12-h motion from fixes with t <= T0 (no future data)`
- `gale exposure = hours with distance(vessel(t), observed centre(t)) <= observed R34(t) (max quadrant)`
- `risk-hours = sum risk_at(observed track, lead 0) x dt / 100`

**References.**

- IBTrACS v04r01 (NOAA NCEI) — https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.NI.list.v04r01.csv (version: v04r01; docs/reference_data/ibtracs_v04r01_NI_amphan_tauktae_biparjoy_michaung.csv (frozen extract; raw SHA-256 in PROVENANCE.json); citation Knapp et al. (2010) BAMS 91:363-376)

**Inputs.** `{"scenarios": ["AMPHAN 2020: port_blair -> vizag", "TAUKTAE 2021: cochin -> salalah", "BIPARJOY 2023: mumbai -> salalah", "MICHAUNG 2023: colombo -> vizag"], "vessel": "container", "speed_kn": 18.0, "draft_m": 12.0, "radii": "USA (JTWC) R34/R50/R64, max of 4 quadrants, nm -> km"}`

**Controlled variables.**

- same vessel, speed, draft and calm-water timing for baseline and optimised routes
- planning information restricted to fixes at or before T0 (asserted)
- decision time T0 chosen by a fixed rule: the synoptic fix (USA wind >= 34 kt, R34 known, origin outside R34 + 100 km) that maximises the BASELINE's observed gale exposure (worst-case encounter)

**Methodology.** Baseline = VARUNA 'recommended' route without cyclone information. Optimised = 'recommended' and 'safest' routes planned with the persistence forecast at T0. Both are timed at the ordered speed from T0 (no historical weather) and scored against the observed best track every 15 min.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:29:30 UTC).**

- encounter = baseline gale exposure > 0 h or closest approach < 300 km; otherwise NOT VALIDATED
- PASS per storm: optimised recommended gale hours < baseline gale hours (or, if both 0, larger closest approach) AND extra distance <= 35%
- the scenario-selection rule uses observed tracks only to create an encounter; routing never does

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| AMPHAN 2020 (port_blair -> vizag) | optimised gale h < baseline gale h, extra <= 35% | gale h 20.0 -> 0.0; closest 51 -> 492 km; extra +37.6 % distance, +14.6 h | FAIL |
| TAUKTAE 2021 (cochin -> salalah) | optimised gale h < baseline gale h, extra <= 35% | gale h 6.2 -> 0.0; closest 136 -> 384 km; extra +9.3 % distance, +7.0 h | PASS |
| BIPARJOY 2023 (mumbai -> salalah) | optimised gale h < baseline gale h, extra <= 35% | gale h 16.5 -> 0.0; closest 67 -> 450 km; extra +20.4 % distance, +12.5 h | PASS |
| MICHAUNG 2023 (colombo -> vizag) | optimised gale h < baseline gale h, extra <= 35% | gale h 0.0 -> 0.0; closest 252 -> 251 km; extra -0.6 % distance, -0.4 h | FAIL |
| no future observation used for planning | forecast fixes <= T0 | asserted in persistence_forecast for every scenario | PASS |

Key metrics: storms_replayed = 4; baseline_gale_h_total = 42.75; recommended_gale_h_total = 0.00; mean_extra_distance_pct = 16.67; mean_extra_eta_h = 8.45

![E5](evidence/graphs/e5_cyclone_replay.png)

Evidence: `docs/evidence/validation/e5_cyclone_replay.csv`

**Limitations.**

- Persistence forecast instead of the official JTWC / IMD forecast that was available at T0 (not archived in machine-readable form here); real advisories would usually be better.
- Best tracks are post-season reanalyses; the real-time positions at T0 differed slightly.
- Calm-water timing (no archived weather for these dates); radii = maximum quadrant (conservative).
- T0 is chosen with knowledge of the observed track to guarantee an encounter (scenario design, not prediction); results are four case studies, not a statistical sample.

**Interpretation.** Observed gale-force hours, baseline vs recommended (sum of 4 storms): 42.8 h -> 0.0 h; mean extra distance 16.67 %.

### E6 — Weather validation: archived forecasts vs observations

**Status: PASS** · Level: Real-world validation (observations) · Runtime 0.9 s

**Objective.** Measure the error of the weather data VARUNA consumes (Open-Meteo forecasts) against independent, time- and location-matched surface observations.

**Hypothesis.** Day-0 10 m wind speed MAE <= 5 kt with |bias| <= 3 kt, and day-0 MSL pressure MAE <= 2 hPa, at Indian Ocean island / coastal stations; errors grow with lead time.

**Functions under test.** `services.weather_service (consumes the same Open-Meteo forecast API; 'best_match' model blend)`

**Formulas.**

- `error e = forecast - observation; MAE = mean|e|; RMSE = sqrt(mean e^2); bias = mean e`
- `wind direction error = ((f - o + 180) mod 360) - 180 (only when observed speed >= 5 kt)`
- `coverage = matched station-hours / station-hours with an observed value`

**References.**

- METAR via NOAA AviationWeather.gov Data API — https://aviationweather.gov/api/data/metar (version: hours=168 per station, window ending at retrieval; docs/reference_data/metar_observations_indian_ocean.csv (frozen))
- Open-Meteo Previous Runs API (archived forecasts by lead day) — https://previous-runs-api.open-meteo.com/v1/forecast (version: best_match; docs/reference_data/openmeteo_previous_runs_at_metar_stations.csv (frozen))

**Inputs.** `{"stations": ["FIMP", "FJDG", "FMEE", "FSIA", "VCBI", "VOPB", "VRMG", "VRMH", "VRMM", "YPCC", "YPXM"], "window_utc": ["2026-11-29", "2026-12-06"], "leads_days": [0, 1, 2, 3, 5], "match_tolerance_min": 30}`

**Controlled variables.**

- forecasts were issued BEFORE the valid time (lead >= 0 days)
- each observation matched to the nearest forecast hour (|dt| <= 30 min), one observation per station-hour (closest to the hour)
- pressure: METAR SLP when reported, else QNH (altimeter setting)

**Methodology.** Pair every METAR with the forecast for the same hour at the station coordinates; compute MAE / RMSE / bias per variable and lead; report coverage. Waves and currents have no independent observations here.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:29:38 UTC).**

- day-0 wind speed: MAE <= 5 kt and |bias| <= 3 kt (typical global-NWP 10 m wind errors are ~2-3 m/s; island airports add representativeness error)
- day-0 MSL pressure: MAE <= 2 hPa
- waves / currents: NOT VALIDATED without independent observations

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| day-0 wind speed MAE <= 5 kt and /bias/ <= 3 kt | MAE <= 5, /bias/ <= 3 | MAE 2.68 kt, RMSE 3.37 kt, bias +0.34 kt, n=1715 | PASS |
| day-0 MSL pressure MAE <= 2 hPa | MAE <= 2 | MAE 0.69 hPa, bias +0.38 hPa, n=1715 | PASS |
| wind error does not decrease with lead (day 0 -> day 5 RMSE) | RMSE(d5) >= RMSE(d0) | d0: 3.37 / d1: 3.66 / d2: 3.80 / d3: 3.96 / d5: 4.38 | PASS |
| significant wave height vs observations | buoy / altimeter Hs | no reachable independent wave observations (NDBC realtime Indian Ocean buoys offline; ERDDAP hosts unreachable) | NOT VALIDATED |
| ocean currents vs observations | drifter / ADCP currents | no independent observations retrieved | NOT VALIDATED |

Key metrics: stations_matched = 11

![E6](evidence/graphs/e6_weather.png)

Evidence: `docs/evidence/validation/e6_weather_pairs.csv`, `docs/evidence/validation/e6_weather_scores.csv`

**Limitations.**

- Seven-day window and 11 island / coastal stations: a small sample from one season.
- Airport anemometers on islands are affected by land and siting; model cells are 0.1-0.25 deg; part of the error is representativeness, not forecast error.
- Archived forecasts come from Open-Meteo's best_match blend, which VARUNA also uses; the archive may not reproduce byte-for-byte what VARUNA received at run time.
- Waves and currents - the variables that drive VARUNA's speed-loss model - are NOT VALIDATED.

**Interpretation.** Day-0 wind MAE 2.68 kt (bias +0.34) over 1715 matched hours

### E7 — Fuel validation: route comparison and sensitivity

**Status: FAIL** · Level: Simulation-based validation · Runtime 4.2 s

**Objective.** Compare shortest-distance, weather-aware and fuel-optimised routes under identical conditions and verify the sensitivity of the fuel model to speed, draft, waves and currents.

**Hypothesis.** Under identical (synthetic) conditions the fuel-optimised route never burns more than the shortest route (+1 % tolerance); the fuel model follows its stated laws (ME power ~ v^3, ~ T^(2/3)) and responds monotonically to waves and currents.

**Functions under test.** `routing_engine.engine.plan_route_variants`; `services.routing_service.analyze_route`; `services.voyage_model.segment_performance`; `services.voyage_model.me_fuel_tpd`

**Formulas.**

- `ME fuel/day = ME_ref (v/v_ref)^3 (T/T_design)^(2/3) [x m when slowed voluntarily]`
- `STW = v (1 + (0.02 + 0.04 w) Hs^1.5)^(-1/3); SOG = STW + current along track`
- `voyage fuel = sum (hours_i / 24) (ME_i + AUX)`

**References.**

- Admiralty-coefficient / cube-law approximation as used in the Third IMO GHG Study 2014 (P = P_ref (T/T_ref)^0.66 (V/V_ref)^3) — https://www.imo.org/en/OurWork/Environment/Pages/Greenhouse-Gas-Studies-2014.aspx (version: 2014; formula family reference (engineering approximation); not a data benchmark)

**Inputs.** `{"pairs": ["mumbai->singapore", "chennai->singapore", "mumbai->colombo", "dubai->mumbai", "salalah->colombo", "colombo->singapore"], "vessel": "container", "speed_kn": 18.0, "draft_m": 14.5, "environment": "DEMO deterministic synthetic weather field (identical for every route)", "departure": "2026-12-01T00:00Z (fixed)"}`

**Controlled variables.**

- same vessel, speed, draft, departure and environment for all three route types
- no cyclones
- sensitivity: one factor varied at a time around 18 kn / 14.5 m / calm water

**Methodology.** Shortest = 'fastest' profile without weather (pure distance cost); weather-aware = 'recommended' with node weather; fuel-optimised = 'fuel_efficient' with node weather. All three analysed by the production voyage model in the same synthetic environment. Sensitivity: log-log slopes and monotonicity.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:29:39 UTC).**

- fuel-optimised fuel <= shortest fuel x 1.01 in every pair
- ME fuel vs speed log-log slope = 3.00 +- 0.01; ME fuel vs draft slope = 0.667 +- 0.01
- fuel per nm increases with head-sea Hs, decreases with favourable current; head seas >= following seas
- comparison with measured vessel performance data: NOT VALIDATED unless such data are available

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| fuel-optimised <= shortest + 1 % (every pair) | no violation | mean +1.69 %, range +0.00 .. +3.19 %; violations: mumbai->singapore (+2.4 %), chennai->singapore (+1.8 %), mumbai->colombo (+3.2 %), dubai->mumbai (+2.4 %) | FAIL |
| ME fuel ~ v^3 (log-log slope) | 3.00 +- 0.01 | 3.0000 | PASS |
| ME fuel ~ T^(2/3) (log-log slope) | 0.667 +- 0.01 | 0.6667 | PASS |
| fuel/nm rises with head-sea Hs (below the vessel limit) | monotonic | 0.2176 -> 0.2530 t/nm (Hs 0 -> 4.5 m) | PASS |
| head seas cost at least as much as following seas | head >= following | at 4 m: head 0.2480 vs following 0.2286 t/nm | PASS |
| fuel/nm falls with favourable current | monotonic decreasing | 0.2448 (-2 kn) -> 0.1958 (+2 kn) t/nm | PASS |
| fuel model vs measured vessel performance (noon reports / sea trials) | measured consumption | no published speed-consumption data for these representative vessels were available | NOT VALIDATED |

Key metrics: speed_slope_me = 3.00; speed_slope_fuel_per_nm = 1.78; draft_slope_me = 0.67; mean_fuel_opt_vs_shortest_pct = 1.69

![E7](evidence/graphs/e7_fuel.png)

Evidence: `docs/evidence/validation/e7_fuel_routes.csv`, `docs/evidence/validation/e7_fuel_sensitivity.csv`

**Findings.**

- The 'fuel_efficient' search profile is a weighted heuristic (distance x weather / current / wave terms evaluated at node ETAs), not a fuel minimiser: in mumbai->singapore (+2.4 %), chennai->singapore (+1.8 %), mumbai->colombo (+3.2 %), dubai->mumbai (+2.4 %) its route burns more than the shortest route when evaluated by the voyage model.

**Limitations.**

- All fuel numbers are MODEL ESTIMATES in a synthetic environment; no real-world savings are claimed.
- The cube law and the wave added-resistance model are uncalibrated engineering approximations.
- The voluntary speed reduction step makes fuel/nm non-monotonic at the vessel's Hs limit (by design).

**Interpretation.** Estimated fuel of the fuel-optimised route vs the shortest route: mean +1.69 % (estimated, synthetic environment).

### E8 — Emissions validation: CO2 and indicative CII cross-check

**Status: PASS** · Level: Independent external benchmarking · Runtime 0.5 s

**Objective.** Independently recompute CO2 and the indicative voyage CII from IMO factors and compare with the backend.

**Hypothesis.** Backend CO2 = fuel x Cf(IMO) and attained CII = CO2 / (capacity x distance) to rounding precision; the CII reference line equals MEPC.353(78).

**Functions under test.** `routing_engine.cii_calculator.compute_voyage_cii_estimate`; `routing_engine.cii_calculator.reference_cii`; `routing_engine.imo_cii_constants.CARBON_FACTORS`

**Formulas.**

- `CO2 [t] = fuel [t] x Cf`
- `attained CII = CO2 [g] / (capacity [DWT] x distance [nm])`
- `CII_ref = a x capacity^-c; required = (1 - Z/100) CII_ref`

**References.**

- IMO MEPC.364(79) Cf table (transcribed) — https://www.imo.org/ (IMO resolution MEPC.364(79), Annex: 2022 Guidelines on the method of calculation of the attained EEDI, para 2.2.1, table of Cf values) (version: MEPC.364(79); docs/reference_data/imo_co2_conversion_factors.json (manually transcribed))
- IMO MEPC.353(78) / MEPC.354(78) / MEPC.338(76) (a, c, d-vectors, Z 2023-2026), transcribed — https://www.imo.org/ (version: 2022; values typed into exp_fuel.py (transcribed))

**Inputs.** `{"route_evaluations": "the 18 E7 route evaluations + 7 vessel classes on one 3,000 km voyage"}`

**Controlled variables.**

- identical fuel and distance passed to the backend and to the independent calculation

**Methodology.** Compare every backend Cf with the IMO table; recompute CO2 and attained CII independently; compare the reference and required CII lines; run the existing IMO worked-example test (tests/test_cii_proper.py).

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:29:43 UTC).**

- every backend Cf equals the IMO value
- CO2 relative difference <= 0.1 %; attained CII relative difference <= 0.5 % (backend rounds to 3 decimals)
- reference CII equals a x DWT^-c within 0.1 %
- existing IMO worked-example test passes
- official ANNUAL CII rating: NOT VALIDATED (needs IMO DCS annual data)

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| backend Cf equals IMO table | all equal | 9/9 equal | PASS |
| CO2 = fuel x Cf (independent) | <= 0.1 % | max 0.0148 % over 25 cases | PASS |
| attained CII = CO2 / (capacity x nm) (independent) | <= 0.5 % | max 0.0196 % | PASS |
| reference / required CII lines = MEPC.353(78) & Z(2026) = 11 % | <= 0.1 % | max 0.0000 % | PASS |
| existing IMO worked-example test (tests/test_cii_proper.py) | exit 0 | ALL 9 CII TESTS PASSED | PASS |
| official annual CII rating | IMO DCS annual data | VARUNA computes an indicative single-voyage figure only (no port / idle time, no G5 correction factors) | NOT VALIDATED |

Key metrics: cases = 25; max_co2_rel_diff = 0.000148; max_cii_rel_diff = 0.0001956; max_reference_line_rel_diff = 0.00

![E8](evidence/graphs/e8_emissions.png)

Evidence: `docs/evidence/validation/e8_emissions.csv`, `docs/evidence/validation/e8_cii_reference_lines.csv`

**Limitations.**

- Cf and CII constants are transcribed by the validation author, not downloaded from IMO.
- Tank-to-wake CO2 only (no methane slip, no well-to-wake).
- The voyage figure is indicative; the regulatory CII is an annual DCS-based rating.

**Interpretation.** Emission arithmetic and constants agree with the IMO factors to rounding precision.

### E9 — Reliability: failure handling, invalid input, rerouting

**Status: PASS** · Level: Internal model consistency · Runtime 141.3 s

**Objective.** Confirm graceful degradation under provider failures, partial cyclone data, missing datasets, stale caches, invalid inputs, speed changes and dynamic rerouting.

**Hypothesis.** Every existing reliability suite passes on the current code.

**Functions under test.** `services.net / weather_service / cyclone_service / voyage_monitor / routes.* (through the suites)`

**Formulas.**

- `n/a (behavioural tests with mocks, fixtures and real server processes)`

**References.**

- VARUNA test suites (Backend/tests) — Backend/tests/ (version: repository state at run time; re-used unchanged; executed as subprocesses)

**Inputs.** `{"suites": ["tests/test_regressions.py", "tests/test_data_resilience.py", "tests/test_integrations.py", "tests/test_rerouting.py", "tests/test_api_security.py", "tests/test_voyage_model.py", "tests/test_graph_and_api.py"]}`

**Controlled variables.**

- each suite runs in a fresh process; mocks never reach production caches

**Methodology.** Run each suite as `python <suite>` from Backend/, record exit code, duration and the final summary line.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:29:43 UTC).**

- every suite exits with code 0

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| tests/test_regressions.py | exit 0 | ALL 14 REGRESSION TESTS PASSED (11.0 s) | PASS |
| tests/test_data_resilience.py | exit 0 | ALL 10 DATA RESILIENCE TESTS PASSED (4.0 s) | PASS |
| tests/test_integrations.py | exit 0 | ALL 9 INTEGRATION TESTS PASSED (2.9 s) | PASS |
| tests/test_rerouting.py | exit 0 | ALL 6 REROUTING TESTS PASSED (17.3 s) | PASS |
| tests/test_api_security.py | exit 0 | ALL API SECURITY / INTEGRATION TESTS PASSED (7.9 s) | PASS |
| tests/test_voyage_model.py | exit 0 | ALL 8 VOYAGE MODEL TESTS PASSED (0.6 s) | PASS |
| tests/test_graph_and_api.py | exit 0 | ALL GRAPH & API TESTS PASSED (97.6 s) | PASS |

Key metrics: suites = 7; suites_passed = 7; assertion_lines_passed = 79

Evidence: `docs/evidence/validation/e9_reliability.csv`

**Limitations.**

- Failure modes are simulated with mocks / fixtures; no chaos testing against real provider outages.
- test_graph_and_api and test_api_security use real data / real server processes.

**Interpretation.** 7/7 suites passed.

### E10 — Scalability: port pairs, graph size, repeated requests, cold vs warm

**Status: PASS** · Level: Internal model consistency · Runtime 38.0 s

**Objective.** Measure end-to-end and search latency across port pairs, cold-start vs warm-cache behaviour and stability under repeated requests.

**Hypothesis.** Warm end-to-end DEMO requests stay interactive (p95 <= 5 s), cold start to the first route <= 60 s, and latency does not degrade over repeated requests.

**Functions under test.** `services.routing_service.calculate_route (end to end)`; `routing_engine.engine._get_layer (graph build)`; `routing_engine.engine.plan_route_variants (search)`

**Formulas.**

- `latency percentiles p50 / p95 over repeated requests`

**References.**

- local measurement — - (version: Python 3.13.15; time.perf_counter on this machine (see reproducibility))

**Inputs.** `{"pairs": ["mumbai->singapore", "chennai->singapore", "mumbai->colombo", "colombo->singapore", "dubai->mumbai", "salalah->colombo", "cochin->chennai", "vizag->port_blair", "kandla->dubai", "tuticorin->colombo"], "repeats": 3, "cold_probes": 2, "live_pair": "chennai->singapore"}`

**Controlled variables.**

- DEMO weather for the latency matrix (no network)
- cold start measured in fresh processes
- live cold / warm: in-memory forecast cache cleared, then the same request twice

**Methodology.** (1) two fresh processes measure import, land mask, graph build and the first/second route; (2) in-process, 10 pairs x 3 repeats end to end in DEMO mode; (3) search-only nodes expanded vs route length; (4) one live request with a cold forecast cache, then warm.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:32:05 UTC).**

- warm DEMO end-to-end p95 <= 5 s
- cold start to first route <= 60 s
- no request errors; mean of the 3rd repeat <= 1.5 x mean of the 1st repeat

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| warm DEMO end-to-end p95 <= 5 s | <= 5 s | p50 0.27 s, p95 0.71 s, n=30 | PASS |
| cold start to first route <= 60 s | <= 60 s | 2.4 s (graph build 0.6 s) | PASS |
| no errors; no degradation over repeats | 0 errors, 3rd <= 1.5 x 1st | 0 errors; repeat means 0.33, 0.33, 0.35 s | PASS |
| live request: cold vs warm forecast cache | warm <= cold | cold 19.1 s, warm 1.4 s (weather LIVE, coverage 1.0) | PASS |

Key metrics: graph_nodes = 354; graph_undirected_edges = 1533; warm_requests = 30; errors = 0; warm_p50_s = 0.27; warm_p95_s = 0.71; warm_max_s = 0.74

![E10](evidence/graphs/e10_scalability.png)

Evidence: `docs/evidence/validation/e10_scalability.csv`

**Limitations.**

- Single machine, single user; no concurrent-load test.
- The graph is fixed (354 nodes); 'graph size' scaling is reported as search effort vs route length.
- Live latency depends on the provider and the free-tier call budget.

**Interpretation.** Warm DEMO requests p50 0.27 s / p95 0.71 s; cold start 2.4 s.

### E11 — Live scenario matrix: directional consistency with live data

**Status: PASS** · Level: Internal model consistency · Runtime 113.9 s

**Objective.** Check that live-data results respond to speed, draft, ship type and departure time in the directions the model defines, that invalid inputs are rejected and that no label crosses land.

**Hypothesis.** All directional checks hold on four reference voyages with live Open-Meteo / GDACS data.

**Functions under test.** `services.routing_service.calculate_route (end to end, live providers)`

**Formulas.**

- `directional assertions, e.g. ETA(12 kn) > ETA(18 kn) > ETA(24 kn) on the same track`

**References.**

- live Open-Meteo + GDACS at run time — see docs/API_AUDIT.md section 7 (version: 2026-12-07T01:28:04.853547+00:00; live, not frozen)

**Inputs.** `{"routes": ["Chennai->Singapore", "Mumbai->Singapore", "Mumbai->Colombo", "Singapore->Colombo"], "cases_per_route": 16}`

**Controlled variables.**

- same route set and cases as the 2026-10-11 run (historical results archived)

**Methodology.** The original scenario matrix of this script, unchanged.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:35:46 UTC).**

- every directional check PASS
- zero land crossings
- invalid speed / draft rejected

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| Chennai -> Singapore: zero land crossings (all labels, all runs) | assertion holds | PASS | PASS |
| Chennai -> Singapore: speed 12->18->24 kn lowers ETA | assertion holds | (138.6 / 91.3 / 68.3 h) | PASS |
| Chennai -> Singapore: speed 12->18->24 kn raises voyage fuel | assertion holds | (177.1 / 357.8 / 618.4 t) | PASS |
| Chennai -> Singapore: draft 10 -> 14.5 m raises fuel (same track) | assertion holds | (282.6 / 357.8 t) | PASS |
| Chennai -> Singapore: ship type changes fuel and CO2 | assertion holds | PASS | PASS |
| Chennai -> Singapore: CII uses each type's own reference line | assertion holds | PASS | PASS |
| Chennai -> Singapore: departure shift changes forecast-at-ETA conditions | assertion holds | (weather fuel effect now/+3d/+7d: 12.6 / 13.9 / 9.8 t; beyond-horizon points: 0 / 0 / 18) | PASS |
| Chennai -> Singapore: >= 2 distinct candidate tracks | assertion holds | (3) | PASS |
| Chennai -> Singapore: impossible speed / draft rejected (HTTP 422) | assertion holds | PASS | PASS |
| Mumbai -> Singapore: zero land crossings (all labels, all runs) | assertion holds | PASS | PASS |
| Mumbai -> Singapore: speed change re-planned the track (ETA still ordered) | assertion holds | PASS | PASS |
| Mumbai -> Singapore: draft 10 -> 14.5 m raises fuel (same track) | assertion holds | (436.4 / 552.3 t) | PASS |
| Mumbai -> Singapore: ship type changes fuel and CO2 | assertion holds | PASS | PASS |
| Mumbai -> Singapore: CII uses each type's own reference line | assertion holds | PASS | PASS |
| Mumbai -> Singapore: departure shift changes forecast-at-ETA conditions | assertion holds | (weather fuel effect now/+3d/+7d: 16.5 / 18.0 / 4.5 t; beyond-horizon points: 0 / 0 / 36) | PASS |
| Mumbai -> Singapore: >= 2 distinct candidate tracks | assertion holds | (4) | PASS |
| Mumbai -> Singapore: impossible speed / draft rejected (HTTP 422) | assertion holds | PASS | PASS |
| Mumbai -> Colombo: zero land crossings (all labels, all runs) | assertion holds | PASS | PASS |
| Mumbai -> Colombo: speed 12->18->24 kn lowers ETA | assertion holds | (77.6 / 51.1 / 38.1 h) | PASS |
| Mumbai -> Colombo: speed 12->18->24 kn raises voyage fuel | assertion holds | (99.2 / 200.1 / 345.5 t) | PASS |
| Mumbai -> Colombo: draft 10 -> 14.5 m raises fuel (same track) | assertion holds | (158.1 / 200.1 t) | PASS |
| Mumbai -> Colombo: ship type changes fuel and CO2 | assertion holds | PASS | PASS |
| Mumbai -> Colombo: CII uses each type's own reference line | assertion holds | PASS | PASS |
| Mumbai -> Colombo: departure shift changes forecast-at-ETA conditions | assertion holds | (weather fuel effect now/+3d/+7d: 2.8 / 3.5 / 4.4 t; beyond-horizon points: 0 / 0 / 3) | PASS |
| Mumbai -> Colombo: >= 2 distinct candidate tracks | assertion holds | (4) | PASS |
| Mumbai -> Colombo: impossible speed / draft rejected (HTTP 422) | assertion holds | PASS | PASS |
| Singapore -> Colombo: zero land crossings (all labels, all runs) | assertion holds | PASS | PASS |
| Singapore -> Colombo: speed 12->18->24 kn lowers ETA | assertion holds | (133.9 / 88.9 / 66.6 h) | PASS |
| Singapore -> Colombo: speed 12->18->24 kn raises voyage fuel | assertion holds | (171.1 / 348.4 / 603.1 t) | PASS |
| Singapore -> Colombo: draft 10 -> 14.5 m raises fuel (same track) | assertion holds | (275.2 / 348.4 t) | PASS |
| Singapore -> Colombo: ship type changes fuel and CO2 | assertion holds | PASS | PASS |
| Singapore -> Colombo: CII uses each type's own reference line | assertion holds | PASS | PASS |
| Singapore -> Colombo: departure shift changes forecast-at-ETA conditions | assertion holds | (weather fuel effect now/+3d/+7d: -0.9 / 3.2 / -2.9 t; beyond-horizon points: 0 / 0 / 17) | PASS |
| Singapore -> Colombo: >= 2 distinct candidate tracks | assertion holds | (4) | PASS |
| Singapore -> Colombo: impossible speed / draft rejected (HTTP 422) | assertion holds | PASS | PASS |

Key metrics: runs = 60; rejected_runs = 8; weather_mode_end = LIVE; errors = 0

Evidence: `docs/evidence/validation/e11_live_matrix.csv`

**Limitations.**

- Live data: results depend on the forecast and cyclone situation at run time (not bit-reproducible).
- Directional checks validate internal consistency, not accuracy.

**Interpretation.** 35/35 directional checks passed.

### E12 — Controlled-cyclone baseline: static route vs VARUNA

**Status: PASS** · Level: Simulation-based validation · Runtime 69.8 s

**Objective.** Compare a static shortest route with VARUNA's cyclone-aware route under controlled synthetic cyclones.

**Hypothesis.** With a severe controlled cyclone VARUNA keeps max risk below the severe threshold while the static route does not; without a cyclone VARUNA adds no detour > 5 %.

**Functions under test.** `services.routing_service.calculate_route`; `services.voyage_monitor.monitor_voyage`; `services.cyclone_service.add_controlled`

**Formulas.**

- `max cyclone risk vs REROUTE_SEVERE_RISK (60)`
- `distance ratio <= 1.05 without a cyclone`

**References.**

- controlled (synthetic) cyclones — - (version: presets none / mild / severe; synthetic scenario, labelled 'controlled')

**Inputs.** `{"routes": ["Chennai->Singapore", "Mumbai->Singapore", "Mumbai->Colombo", "Singapore->Colombo"], "scenarios": ["none", "mild", "severe"]}`

**Controlled variables.**

- same scenario for both routes
- live weather

**Methodology.** The original baseline experiment, unchanged.

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:35:46 UTC).**

- severe: VARUNA max risk < 60 <= static max risk
- none: VARUNA distance <= 1.05 x static

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| Chennai -> Singapore: no cyclone - no unnecessary detour (<= 5% longer than static) | assertion holds | (2937.9 vs 2937.9 km) | PASS |
| Chennai -> Singapore: severe cyclone - Varuna max risk below severe threshold, static at/above it | assertion holds | (static 100.0, varuna 20.5) | PASS |
| Mumbai -> Singapore: no cyclone - no unnecessary detour (<= 5% longer than static) | assertion holds | (4560.3 vs 4560.3 km) | PASS |
| Mumbai -> Singapore: severe cyclone - Varuna max risk below severe threshold, static at/above it | assertion holds | (static 100.0, varuna 15.5) | PASS |
| Mumbai -> Colombo: no cyclone - no unnecessary detour (<= 5% longer than static) | assertion holds | (1679.4 vs 1679.4 km) | PASS |
| Mumbai -> Colombo: severe cyclone - Varuna max risk below severe threshold, static at/above it | assertion holds | (static 100.0, varuna 22.4) | PASS |
| Singapore -> Colombo: no cyclone - no unnecessary detour (<= 5% longer than static) | assertion holds | (2972.5 vs 2972.5 km) | PASS |
| Singapore -> Colombo: severe cyclone - Varuna max risk below severe threshold, static at/above it | assertion holds | (static 100.0, varuna 16.0) | PASS |

Key metrics: scenarios = 12

Evidence: `docs/evidence/validation/e12_controlled_baseline.csv`

**Limitations.**

- Live data: results depend on the forecast and cyclone situation at run time (not bit-reproducible).
- Directional checks validate internal consistency, not accuracy.

**Interpretation.** 8/8 baseline checks passed.

## 6. Discussion

- **Algorithm correctness** is the strongest result: the production A* matched an independent Dijkstra on every case and its heuristic was exhaustively admissible and consistent (E2); formula implementations reproduce their stated forms (E0).
- **Independent benchmarks** (E1 MARNET distances, E3 1:10m coastline, E5 IBTrACS replay, E8 IMO factors) test VARUNA against other datasets or models; they show agreement or disagreement with those references, not real-world accuracy.
- **Real-world validation** exists only for the weather input (E6: archived forecasts vs METAR observations, wind and pressure). Waves and currents, which drive the speed-loss model, could not be checked against observations.
- **Fuel and emissions savings are estimates**: they compare model outputs for different routes in identical synthetic conditions (E7); no measured consumption data were available.
- FAIL results are reported as findings about the prototype (or about the pre-registered criteria) and were not tuned away after seeing the data.

## 7. Limitations and threats to validity

- Small samples: 14 port pairs, 4 storms, 7 days x 11 stations of weather observations, one machine for timings.
- Several references share lineage with VARUNA inputs (Natural Earth 1:10m vs 1:50m; Open-Meteo archive vs live feed).
- Transcribed constants (IMO Cf, CII tables) and a tertiary source (Malaccamax) are labelled as such.
- Cyclone replay uses a persistence forecast and calm-water timing; decision times were selected to create encounters.
- Live experiments (E10 live part, E11, E12) depend on provider availability at run time and are not bit-reproducible.

## 8. Conclusions

- E0 Formula verification and classification: **PASS** — 17 formulas: 5 established formula, 2 published constant, 5 engineering approximation, 5 self-designed model.
- E1 Route accuracy against an independent maritime network: **PASS** — Mean absolute percentage error 6.0 % (signed mean -6.0 %; 4.95 % on the 11 pairs whose endpoints are within 50 km of MARNET). The pre-registered expectation of a POSITIVE bias was not observed: VARUNA's string-pulled tracks are on average shorter than the coarser MARNET polylines plus snap legs.
- E2 Algorithm validation: production A* vs independent Dijkstra: **PASS** — Production A* reached the Dijkstra optimum in 112/112 cases with 137 vs 262 mean expansions.
- E3 Geographical validation against an independent higher-resolution coastline: **FAIL** — 42 distinct tracks; 2 open-water samples on 1:10m land; median clearance 123.0 km, minimum 0.01 km.
- E4 Depth validation: draft, under-keel clearance and unknown depth: **FAIL** — UKC rule exact; real 4-11 m shelf at 21.10N 88.70E rejected for 14.5 m (CONFLICT); unknown / missing depth never 'ok'; but the Malacca transit is depth-'ok' up to ~21.7 m draught vs the published 20.5 m Malaccamax limit.
- E5 Historical cyclone replay against IBTrACS best tracks: **FAIL** — Observed gale-force hours, baseline vs recommended (sum of 4 storms): 42.8 h -> 0.0 h; mean extra distance 16.67 %.
- E6 Weather validation: archived forecasts vs observations: **PASS** — Day-0 wind MAE 2.68 kt (bias +0.34) over 1715 matched hours
- E7 Fuel validation: route comparison and sensitivity: **FAIL** — Estimated fuel of the fuel-optimised route vs the shortest route: mean +1.69 % (estimated, synthetic environment).
- E8 Emissions validation: CO2 and indicative CII cross-check: **PASS** — Emission arithmetic and constants agree with the IMO factors to rounding precision.
- E9 Reliability: failure handling, invalid input, rerouting: **PASS** — 7/7 suites passed.
- E10 Scalability: port pairs, graph size, repeated requests, cold vs warm: **PASS** — Warm DEMO requests p50 0.27 s / p95 0.71 s; cold start 2.4 s.
- E11 Live scenario matrix: directional consistency with live data: **PASS** — 35/35 directional checks passed.
- E12 Controlled-cyclone baseline: static route vs VARUNA: **PASS** — 8/8 baseline checks passed.

VARUNA's routing search is provably optimal for its cost model and its arithmetic (distances, CO2, CII, UKC rule) is correct. Its inputs and outputs agree with independent references to the degree shown above, but the prototype is not validated against real voyages and must not be used for navigation.

## 9. Reproducibility

- Command (repository root): `python Backend/scripts/validate_scenarios.py` (add `--refresh-references` to re-download references, `--skip-live` to skip live-provider experiments).
- Environment: {"python": "3.13.15", "platform": "Windows-11-10.0.26300-SP0", "packages": {"fastapi": "0.142.4", "pydantic": "2.13.5", "numpy": "2.5.3", "scipy": "1.18.1", "shapely": "2.2.0", "matplotlib": "3.11.2", "requests": "2.34.2", "networkx": "3.7"}, "git": "HEAD"}
- Fixed inputs: seed 20261207, DEMO departure 2026-12-01T00:00:00+00:00, frozen reference data (SHA-256 in PROVENANCE.json).
- Total runtime: 487.0 s.

## 10. Historical results

- Previous validation outputs archived before replacement: `docs/archive/validation_20261207T012553`.
- `docs/E2E_REPORT.md` and `docs/e2e_results.json` (2026-10-11, previous version 2.2.0) and `docs/evidence/ui_*` are preserved unchanged; they were not regenerated by this run.
