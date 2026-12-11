# VARUNA validation report

*Maritime decision-support prototype — not a certified navigation system.* Generated 2026-12-07T01:05:48 UTC by `python Backend/scripts/validate_scenarios.py --only E0,E2,E4,E8 --skip-live` (single entry point).

## 1. Summary

**Experiments: 3 PASS, 1 FAIL, 0 NOT VALIDATED** (24 / 28 individual checks passed; 1 failed; 3 not validated).

| ID | Experiment | Validation level | Status | Key result |
|---|---|---|---|---|
| E0 | Formula verification and classification | Algorithm correctness | **PASS** | 17 formulas: 5 established formula, 2 published constant, 5 engineering approximation, 5 self-designed model. |
| E2 | Algorithm validation: production A* vs independent Dijkstra | Algorithm correctness | **PASS** | Production A* reached the Dijkstra optimum in 112/112 cases with 137 vs 262 mean expansions. |
| E4 | Depth validation: draft, under-keel clearance and unknown depth | Internal model consistency | **FAIL** | Rule logic and unknown-depth handling behave as specified; see findings for the Malacca draught limit. |
| E8 | Emissions validation: CO2 and indicative CII cross-check | Independent external benchmarking | **PASS** | Emission arithmetic and constants agree with the IMO factors to rounding precision. |

### Production issues discovered (reported, not fixed)

- **E4**: PRODUCTION LIMITATION: for a 21.5 m draught VARUNA classifies 1120 km of the Malacca transit as depth-'ok' (shallowest 'ok' GEBCO cell 26.0 m), i.e. it would allow drafts up to ~21.7 m, whereas the published Malaccamax draught is 20.5 m (strait ~25 m). The 2-arc-minute / 30-arc-second GEBCO grid does not resolve the charted shoals; a hard draught limit for the Straits is missing. (The whole route was still flagged CONFLICT because of other stretches: 25.39N 55.09E (gridded depth 24 m < required 25.8 m); 25.57N 55.19E (gridded depth 21 m < required 25.8 m).) Reported, not fixed.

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

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:05:48 UTC).**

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

### E2 — Algorithm validation: production A* vs independent Dijkstra

**Status: PASS** · Level: Algorithm correctness · Runtime 41.3 s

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

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:05:05 UTC).**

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

Key metrics: cases = 112; cases_with_both_paths = 112; equal_cost_cases = 112; max_relative_difference = 3.351e-16; identical_paths = 112; mean_astar_expanded = 137.38; mean_dijkstra_pops = 262.36; mean_astar_ms = 13.34; mean_dijkstra_ms = 23.35; mean_astar_peak_kib = 16.12; mean_dijkstra_peak_kib = 27.15; admissibility_nodes_checked = 39648; admissibility_violations = 0; consistency_edges_checked = 343784; consistency_violations = 0; graph_nodes = 354; graph_undirected_edges = 1533

![E2](evidence/graphs/e2_astar_vs_dijkstra.png)

Evidence: `docs/evidence/validation/e2_astar_vs_dijkstra.csv`

**Limitations.**

- Optimality is proven for static costs only; with moving cyclones the edge cost depends on arrival time and neither algorithm guarantees optimality (time-dependent shortest path).
- The candidate path is post-processed (string pulling, densification) after the search; this experiment validates the search, not the post-processing.

**Interpretation.** Production A* reached the Dijkstra optimum in 112/112 cases with 137 vs 262 mean expansions.

### E4 — Depth validation: draft, under-keel clearance and unknown depth

**Status: FAIL** · Level: Internal model consistency · Runtime 0.7 s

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

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:05:47 UTC).**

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

**Interpretation.** Rule logic and unknown-depth handling behave as specified; see findings for the Malacca draught limit.

### E8 — Emissions validation: CO2 and indicative CII cross-check

**Status: PASS** · Level: Independent external benchmarking · Runtime 0.2 s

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

**Acceptance criteria (fixed in code before evaluation, 2026-12-07T01:05:47 UTC).**

- every backend Cf equals the IMO value
- CO2 relative difference <= 0.1 %; attained CII relative difference <= 0.5 % (backend rounds to 3 decimals)
- reference CII equals a x DWT^-c within 0.1 %
- existing IMO worked-example test passes
- official ANNUAL CII rating: NOT VALIDATED (needs IMO DCS annual data)

**Results.**

| Check | Expected | Actual | Status |
|---|---|---|---|
| backend Cf equals IMO table | all equal | 9/9 equal | PASS |
| CO2 = fuel x Cf (independent) | <= 0.1 % | max 0.0000 % over 7 cases | PASS |
| attained CII = CO2 / (capacity x nm) (independent) | <= 0.5 % | max 0.0196 % | PASS |
| reference / required CII lines = MEPC.353(78) & Z(2026) = 11 % | <= 0.1 % | max 0.0000 % | PASS |
| existing IMO worked-example test (tests/test_cii_proper.py) | exit 0 | ALL 9 CII TESTS PASSED | PASS |
| official annual CII rating | IMO DCS annual data | VARUNA computes an indicative single-voyage figure only (no port / idle time, no G5 correction factors) | NOT VALIDATED |

Key metrics: cases = 7; max_co2_rel_diff = 1.217e-16; max_cii_rel_diff = 0.0001956; max_reference_line_rel_diff = 0.00

![E8](evidence/graphs/e8_emissions.png)

Evidence: `docs/evidence/validation/e8_emissions.csv`, `docs/evidence/validation/e8_cii_reference_lines.csv`

**Limitations.**

- Cf and CII constants are transcribed by the validation author, not downloaded from IMO.
- Tank-to-wake CO2 only (no methane slip, no well-to-wake).
- The voyage figure is indicative; the regulatory CII is an annual DCS-based rating.

**Interpretation.** Emission arithmetic and constants agree with the IMO factors to rounding precision.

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
- E2 Algorithm validation: production A* vs independent Dijkstra: **PASS** — Production A* reached the Dijkstra optimum in 112/112 cases with 137 vs 262 mean expansions.
- E4 Depth validation: draft, under-keel clearance and unknown depth: **FAIL** — Rule logic and unknown-depth handling behave as specified; see findings for the Malacca draught limit.
- E8 Emissions validation: CO2 and indicative CII cross-check: **PASS** — Emission arithmetic and constants agree with the IMO factors to rounding precision.

VARUNA's routing search is provably optimal for its cost model and its arithmetic (distances, CO2, CII, UKC rule) is correct. Its inputs and outputs agree with independent references to the degree shown above, but the prototype is not validated against real voyages and must not be used for navigation.

## 9. Reproducibility

- Command (repository root): `python Backend/scripts/validate_scenarios.py --only E0,E2,E4,E8 --skip-live` (add `--refresh-references` to re-download references, `--skip-live` to skip live-provider experiments).
- Environment: {"python": "3.13.15", "platform": "Windows-11-10.0.26300-SP0", "packages": {"fastapi": "0.142.4", "pydantic": "2.13.5", "numpy": "2.5.3", "scipy": "1.18.1", "shapely": "2.2.0", "matplotlib": "3.11.2", "requests": "2.34.2", "networkx": "3.7"}, "git": "HEAD"}
- Fixed inputs: seed 20261207, DEMO departure 2026-12-01T00:00:00+00:00, frozen reference data (SHA-256 in PROVENANCE.json).
- Total runtime: 54.5 s.

## 10. Historical results

- Previous validation outputs archived before replacement: `docs/archive/validation_20261011T175136`.
- `docs/E2E_REPORT.md` and `docs/e2e_results.json` (2026-10-11, previous version 2.2.0) and `docs/evidence/ui_*` are preserved unchanged; they were not regenerated by this run.
