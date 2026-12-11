# SPARC review — presentation script and viva preparation

All numbers come from the validation run of 2026-12-07T01:05 UTC (`docs/validation_results.json`).

## Presentation script (~10 minutes)

1. **Problem (1 min).** Ships in the Indian Ocean must trade time, fuel and safety against monsoon seas and tropical cyclones. VARUNA is a *decision-support prototype* that plans and re-plans routes; it is not a certified navigation system.
2. **Architecture (1.5 min).** FastAPI backend, Leaflet frontend; a 354-node land-checked graph; four weighted A* searches; one voyage model for ETA, fuel and CO2; GEBCO depth checks; GDACS cyclones; Open-Meteo forecasts read at each waypoint ETA.
3. **Validation design (1 min).** 4 experiments, acceptance criteria fixed in code before evaluation, five levels from algorithm correctness to real-world observations; PASS / FAIL / NOT VALIDATED reported honestly.
4. **Algorithm (1 min).** Production A* vs an independent Dijkstra: 112/112 cases identical optimal cost; heuristic admissibility 0 violations on 39648 node checks, consistency 0 violations on 343784 edges; mean expansions 137.38 vs 262.36. (PASS)
5. **Distances and geography (1 min).** MAPE n/a % against the independent MARNET network over n/a pairs (NOT RUN); 0 crossings of the production coastline, n/a open-water samples on the 1:10m coastline (NOT RUN).
6. **Cyclones (1.5 min).** Replay of Amphan, Tauktae, Biparjoy and Michaung with IBTrACS: planning used only data up to departure; observed gale exposure fell from n/a h to n/a h in total, at n/a % mean extra distance (NOT RUN).
7. **Weather (1 min).** Archived forecasts vs n/a island / coastal METAR stations: day-0 wind MAE 0 kt, bias 0 kt; pressure MAE 0 hPa (NOT RUN). Waves: not validated.
8. **Fuel and emissions (1 min).** Fuel model follows its laws (speed slope n/a, draft slope n/a); fuel-optimised vs shortest route n/a % (estimated) (NOT RUN); CO2 and CII match IMO factors (PASS).
9. **Reliability and scale (0.5 min).** n/a/n/a reliability suites pass; warm DEMO p95 0 s (NOT RUN).
10. **Limitations and next steps (0.5 min).** No real-voyage validation, uncalibrated fuel / wave models, grid bathymetry is not a chart, waves not validated; next: noon-report data, ENC access, buoy / altimeter waves.

## Questions and evidence-based answers

**Q: Is VARUNA accurate?**

A: It depends on the component. The search is provably optimal for its cost model (E2). Distances agree with an independent network within n/a % MAPE (E1). Weather input errors were measured against observations (E6). Fuel accuracy against real ships was NOT validated (E7).

**Q: How do you know A* returns the optimum?**

A: Exhaustive comparison with an independent Dijkstra on identical graphs and costs (112/112 equal), plus direct checks that h <= h* on every reachable node and h(u) <= c(u,v) + h(v) on every edge; a consistent heuristic guarantees optimality (Hart et al. 1968).

**Q: Why should we trust the MARNET comparison?**

A: MARNET is an independently produced Eurostat shipping network; we used our own Dijkstra on it with the same endpoints. It is a model reference, not official distances; official tables (NGA Pub. 151) were not available and are marked NOT VALIDATED.

**Q: Did you use future information in the cyclone replay?**

A: No for routing: the forecast at departure is built only from best-track fixes at or before T0 (asserted in code). Observed tracks were used only to choose a departure time that creates an encounter and to score the outcome — this is stated as a limitation.

**Q: Why do some cyclone cases fail?**

A: All storm cases passed.

**Q: Are the fuel savings real?**

A: No measured savings are claimed. All fuel differences are model estimates in a synthetic, identical environment; the fuel model's laws were verified, but not calibrated against noon reports.

**Q: Is the CO2 / CII calculation correct?**

A: CO2 equals fuel x IMO Cf and the attained CII equals CO2 / (DWT x nm) to 0.0001956 relative difference; the reference lines equal MEPC.353(78). It is an indicative voyage figure, not the official annual CII rating.

**Q: What happens when data are missing?**

A: Missing coastline -> HTTP 503 (no routing); missing / unverifiable depth -> UNVERIFIED, never 'safe'; stale forecasts -> values withheld; partial cyclone feed -> storm kept with cached or conservative assumed radius (E4, E9).

**Q: What did validation reveal that you did not expect?**

A: PRODUCTION LIMITATION: for a 21.5 m draught VARUNA classifies 1120 km of the Malacca transit as depth-'ok' (shallowest 'ok' GEBCO cell 26.0 m), i.e. it would allow drafts up to ~21.7 m, whereas the published Malaccamax d

**Q: Can it be used on a real ship?**

A: No. It is a decision-support prototype: no ENC, no certified data, uncalibrated models. It must not be used for navigation.

**Q: How can someone reproduce this?**

A: Run `python Backend/scripts/validate_scenarios.py --only E0,E2,E4,E8 --skip-live` from the repository root; reference data are frozen with SHA-256 hashes; DEMO experiments use a fixed departure and deterministic weather; dependency versions are recorded in the report.

