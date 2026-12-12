# Analysis of the failed validation experiments (E3, E4, E5, E7)

*Investigation of 2026-12-11. No threshold, acceptance criterion, algorithm, dataset or committed result was
changed: every proposed fix below needs the maintainers' approval and, for criteria, a new pre-registered
validation run.*

The [validation report](VALIDATION_REPORT.md) (run of 2026-12-07) and the re-run of 2026-12-11 on a fresh
clone give the same outcome: **9 PASS, 4 FAIL**. This document explains each failure. Sources: the report
sections, the evidence CSVs in [`evidence/validation/`](evidence/validation/), the experiment code in
`Backend/scripts/validation_suite/`, and read-only reproductions against a scratch copy of the repository
(the measurements quoted as "investigation" below).

## Summary

| ID | What failed | Classification | Severity for users |
|---|---|---|---|
| **E3** | 2 track samples (3.98 km) cross a ~6 km² island present at 1:10m but absent from the 1:50m routing mask | **Data limitation** (coastline resolution), exposed by unconstrained string-pulling in the Strait of Malacca | Medium — one track of 42 in the Strait of Malacca |
| **E4** | Malacca transit is depth-`ok` for a 21.5 m draught, above the published 20.5 m Malaccamax limit | **Data limitation** (GEBCO resolution, no charts) + **missing domain rule** (no Straits draught limit) | High for deep-draught vessels (drafts of 20.5–~21.7 m pass the Malacca lanes as depth-`ok`) |
| **E5** | AMPHAN: exposure removed but +37.6 % distance (limit 35 %); MICHAUNG: tie decided by 0.6 km | AMPHAN: **model limitation** (no departure-delay option); MICHAUNG: **test issue** (no tie tolerance) | Low — gale exposure fell from 42.75 h to 0 h across the four storms |
| **E7** | The `fuel_efficient` *search profile* burns 1.8–3.2 % more than the shortest route in 4/6 pairs | **Test issue** (measures the candidate generator, not the labelled output) + **model limitation** (heuristic profile) | Low — the user-facing *Fuel-efficient* label matched the shortest route's fuel in all 6 pairs |

None of the four failures is an implementation defect in the sense of code not doing what it documents.

---

## E3 — Geographical validation against a higher-resolution coastline

**Objective.** Check every route segment against an independent, higher-resolution coastline (Natural Earth
1:10m) and measure coastline clearance.

**Expected result.** 0 land crossings with the production 1:50m mask, and 0 track samples on 1:10m land
outside the 40 km port-approach zones (all four labels, 14 port pairs, 2 km sampling).

**Actual result.** 0 crossings at 1:50m (PASS), but **2 samples (3.98 km of track) on 1:10m land** outside the
port zones, on the *fastest* candidate of Paradip → Singapore, at 1.338°N 103.420°E and 1.329°N 103.435°E
(FAIL). Minimum clearance over all 42 tracks 0.01 km; median 123 km.

**Root cause (investigation).**

- The 1:10m polygon at that position is a small island of about 6 km² (bounds 103.416–103.437°E,
  1.310–1.343°N) off the Johor coast, consistent with Pulau Kukup. The 1:50m Natural Earth mask used for
  routing does not contain it: at those points the production mask reports water with 15.7 km clearance.
- The track segment is a **string-pulled shortcut** from (1.650°N, 102.897°E) straight to the
  `SINGAPORE_STRAIT` waypoint (1.20°N, 103.65°E). It bypasses the hand-placed `MALACCA_SE` waypoint
  (1.30°N, 103.30°E). Its minimum clearance against the 1:50m coast is 11.1 km, so it passes every
  production check.
- The samples are 46.5 km from the Singapore port point, just outside the 40 km port-approach exemption.

**Classification.** Data limitation (1:50m generalisation omits small islands), exposed by an algorithmic
choice: string-pulling validates shortcuts only against the 1:50m mask. The test behaved correctly.

**Proposed solutions** (require approval).

1. Use a higher-resolution land mask in the Straits of Malacca and Singapore, e.g. Natural Earth 1:10m (already
   frozen in `docs/reference_data/`) or OpenStreetMap land polygons, bundled under `Backend/data/coastline/`
   and performance-tested.
2. In the Straits, constrain string-pulling so tracks keep to the traffic-separation-scheme waypoints
   (`MALACCA_SE`, `SINGAPORE_STRAIT`) instead of cutting across coastal waters.
3. Add a 1:10m land check to the regression suite for every port pair through the Straits.

## E4 — Depth validation: draft, under-keel clearance and unknown depth

**Objective.** Verify the draft / under-keel-clearance (UKC) rules, rejection of real shallow water, that unknown
depth is never reported safe, and compare the implied Malacca draught limit with a published value.

**Expected result.** No sample in the Malacca box classified `ok` for a draught above the published
Malaccamax draught of 20.5 m (tested with 21.5 m).

**Actual result.** Every other E4 check passed: the UKC rule is exact, a real 4–11 m shelf rejects a 14.5 m
draft, and missing or unverifiable depth gives `UNVERIFIED`. But for 21.5 m, **1,120 km of the Malacca transit
is classified `ok`**. The shallowest `ok` GEBCO cell is 26.0 m, which implies an accepted maximum draught of
about 21.7 m (FAIL).

**Root cause.**

- Required depth for 21.5 m is 21.5 + max(2.0, 0.20 × 21.5, 3.5) = **25.8 m**. The gridded depth along the
  lanes is ≥ 26.0 m, so the documented rule correctly returns `ok`.
- GEBCO 2020 at 30″ / 2′ resolution does not resolve the charted shoals that set the real Malaccamax limit
  (about 25 m depth). The bundled-data notes in `services/bathymetry.py` record GEBCO lane depths of 31–42 m.
- The known shallow points (Phillip Channel about 21 m in GEBCO) lie in the Singapore Strait. VARUNA classifies
  that strait as an *unverified narrow channel*, so they never produce a conflict.
- The code has **no explicit maximum draught for the Straits**, so the only limit is the gridded depth. That
  admits drafts up to about 21.7 m in the Malacca lanes, close to the VLCC class's 22.0 m summer draft and
  above the published 20.5 m.

**Classification.** Data limitation (gridded bathymetry is not charted depth) combined with a missing domain
rule. The code implements its documented rule correctly; the rule is incomplete for the Straits.

**Proposed solutions** (require approval — they change routing outcomes for deep-draught vessels).

1. Add a configurable maximum transit draught for the Straits of Malacca and Singapore (for example
   `VARUNA_MALACCA_MAX_DRAFT_M`), taken from an authoritative source, with the 20.5 m Malaccamax figure as the
   documented interim value. Above it, routes through the Straits would be `CONFLICT` and the planner would
   seek alternatives (e.g. Lombok / Makassar for laden VLCCs).
2. Report the Straits depth status as `UNVERIFIED` rather than `ok` for drafts close to the limit.
3. Long term: charted (ENC) depths for the Straits and port approaches.

## E5 — Historical cyclone replay against IBTrACS best tracks

**Objective.** Replay four North Indian Ocean cyclones (AMPHAN 2020, TAUKTAE 2021, BIPARJOY 2023, MICHAUNG 2023).
Compare a cyclone-unaware baseline route with VARUNA's cyclone-aware route planned only with information
available at decision time T0, and score both against the observed tracks.

**Expected result** (per storm). Optimised gale-force hours below the baseline's (or, if both are 0, a larger
closest approach), **and** extra distance ≤ 35 %.

**Actual result.** TAUKTAE and BIPARJOY PASS. Over the four storms, observed gale exposure fell from
**42.75 h to 0.0 h**.

| Storm | Voyage | Gale h (baseline → VARUNA) | Closest approach | Extra distance | Status |
|---|---|---|---|---|---|
| AMPHAN 2020 | Port Blair → Vizag | 20.0 → 0.0 | 51 → 492 km | **+37.6 %** (+486 km, +14.6 h) | FAIL |
| TAUKTAE 2021 | Cochin → Salalah | 6.2 → 0.0 | 136 → 384 km | +9.3 % | PASS |
| BIPARJOY 2023 | Mumbai → Salalah | 16.5 → 0.0 | 67 → 450 km | +20.4 % | PASS |
| MICHAUNG 2023 | Colombo → Vizag | 0.0 → 0.0 | **251.6 → 251.0 km** | −0.6 % | FAIL |

**Root cause.**

- **AMPHAN.** The voyage is short (1,291 km). AMPHAN was very large and intense at T0 (130 kt, 34-kt radius
  315 km) and moving north across the route. Any water route that stays clear of its gale field and the
  mariner's 1-2-3 buffers must go around the storm, and that detour is 37.6 % of a short voyage. The safety
  half of the criterion was met completely. Two factors cause the efficiency failure: the planner has **no
  "delay departure / wait in port" option**, which is the usual seamanlike answer here, and the planning
  score J does not cap detour length (already listed under *Known limitations* in the README).
- **MICHAUNG.** The storm (50 kt, 34-kt radius 111 km) never brought gale-force wind to either route. The
  persistence forecast at T0 gave a negligible expected risk (0.7), so VARUNA correctly kept practically the
  same track. The tie-break rule "larger closest approach" then compared 251.0 km with 251.6 km, and a
  0.6 km difference decided FAIL.

**Classification.** AMPHAN — model limitation (no departure-delay alternative); the relative-distance criterion
also penalises short voyages. MICHAUNG — test issue: the criterion has no tolerance for ties, and the
encounter definition (closest approach < 300 km) admits a storm that posed no gale exposure.

**Proposed solutions** (require approval; criteria may only change before a new run, never after seeing results).

1. Add a *delayed departure* candidate to planning, so a short voyage facing a large storm can wait rather
   than detour.
2. For the next pre-registered run: a tolerance for closest-approach ties (e.g. ± 5 km) when both routes have
   0 gale hours, and a detour limit expressed against the avoided exposure or against a *wait-in-port*
   baseline rather than a fixed 35 %.

## E7 — Fuel validation: route comparison and sensitivity

**Objective.** Compare shortest-distance, weather-aware and fuel-optimised routes under identical (synthetic)
conditions and verify the fuel model's sensitivity to speed, draft, waves and currents.

**Expected result.** Fuel-optimised fuel ≤ shortest-route fuel × 1.01 in every pair, plus the sensitivity laws.

**Actual result.** All sensitivity checks pass: ME fuel ∝ v^3.0000 and ∝ T^0.6667, monotonic in head-sea Hs
and current, head seas ≥ following seas. The route comparison fails in 4 of 6 pairs, with the fuel-optimised
route burning **+1.8 % to +3.2 %** more (mean +1.69 %).

**Root cause (investigation).**

- The experiment evaluates the raw output of the A* engine's `fuel_efficient` **search profile**. Its edge
  cost is a heuristic: distance × weather / current / wave factors from node weather at approximate ETAs. It
  is not the voyage model's fuel. In the synthetic field, weather changes voyage fuel by only −8.7 to +8.8 t,
  less than the fuel cost of the extra distance, so the heuristic's detours cost fuel.
- In the application, labels are assigned **after** every candidate is analysed. *Fuel-efficient* is the
  minimum-fuel feasible candidate (`services/routing_service.select_routes`). Re-running the same six pairs
  under identical conditions (DEMO field, departure 2026-12-01T00:00Z), the production *Fuel-efficient* label
  chose the *fastest*-profile candidate. Its fuel **equals the shortest route's fuel in all six pairs
  (+0.00 %)**: 533.0, 340.0, 204.0, 247.1, 349.9 and 340.7 t.

**Classification.** Test issue: the experiment measures the internal candidate generator instead of the labelled
output the user sees. There is also a model limitation: the `fuel_efficient` profile is a proxy and rarely
supplies the minimum-fuel candidate. This is not a defect in user-facing results. The reproduction used the
synthetic DEMO field; with live weather the shortest-distance track is not always among the candidates.

**Proposed solutions** (require approval).

1. In the next pre-registered run, report both the raw profile and the production label in E7.
2. Use the voyage model's fuel rate (speed loss, current, cube law) as the `fuel_efficient` profile's edge
   cost — an algorithm change.
3. Always include a pure shortest-distance candidate, so the *Fuel-efficient* label is never worse than the
   shortest route under the voyage model.
