# Changelog

All notable changes to VARUNA are recorded here. The project follows [Conventional Commits](https://www.conventionalcommits.org/).

## API documentation — 2026-12-15

No endpoint, request or response structure, status code or other behaviour was changed.

- **API reference (`docs/API.md`):** every one of the 15 API operations now has its parameters, validation
  rules, status codes and errors, and a curl example. The examples come with real responses from a local
  DEMO_MODE server, shortened to selected fields, and every bash example was run unchanged against such a
  server. Also new: both error formats, authentication, response headers and CORS, the `priority` aliases,
  the monitor response and its decisions, and the full controlled-cyclone request.
- **Corrections:** `DEMO_MODE=true` also enables controlled cyclones (`docs/API.md`, `docs/SETUP.md`); the
  status-code lists now include 400 / 502 (map-tile proxy) and 403 (README, `docs/API.md`).
- **Docstrings:** added to the five endpoint handlers that had none (`/health`, `/`, `/api/route/calculate`,
  `GET /api/hazards`, `DELETE /api/hazards/cyclones/controlled`). They also become the descriptions in the
  optional interactive docs.

## Maintenance — 2026-12-14

No algorithm, threshold, dataset, UI design, API behaviour or committed validation result was changed.

- **Tests:** new offline suite `Backend/tests/test_astar_search.py` checks the A* search on small hand-built
  graphs against an independent Dijkstra: cheapest rather than fewest-leg path, zero heuristic, unreachable
  destination, direct leg, edges too shallow for the draft, and 60 seeded random graphs. CI runs it.
- **Code quality:** removed 10 unused imports (`services/providers.py`, `services/voyage_model.py`, a test and
  the validation-suite scripts) and one f-string without placeholders. CI's Ruff step now also rejects unused
  imports (`F401`).

## Release quality assurance — 2026-12-12

No application code, algorithm, threshold, UI design, API behaviour or committed validation result was changed.

- **Archived reports:** the 11 broken graph links in `docs/archive/` now resolve. The graphs were extracted
  unmodified from each run's own archived PDF; the archived reports were not edited (`docs/archive/README.md`).
- **Screenshots:** ten current screenshots of every main view, captured with live data
  (`docs/screenshots/`), produced by the new `Backend/scripts/capture_screenshots.py`. The README uses them;
  the 2026-10-11 test screenshots stay in `docs/evidence/` as evidence.
- **End-to-end verification:** `e2e_check.py` (69/69) and `ui_e2e.py` (11/11) executed in an isolated clone
  with the latest dependency releases; committed evidence untouched.
- **Validation findings:** root-cause analysis of the failed experiments E3, E4, E5 and E7
  (`docs/VALIDATION_FINDINGS.md`), with proposed fixes awaiting approval.
- **Continuous integration:** GitHub Actions for code-quality and repository checks, a dependency
  vulnerability audit, offline tests on Ubuntu and Windows, and a manual live end-to-end workflow; Dependabot.
- **Reproducibility:** `Backend/constraints.txt` pins the verified dependency set (optional).
- **Licensing:** `THIRD_PARTY_NOTICES.md` reproduces the Leaflet (BSD-2-Clause) and Tailwind CSS (MIT) licence
  texts and lists the redistribution terms of every bundled dataset. VARUNA itself remains unlicensed.

## Repository publication — 2026-12-11

No application code, algorithm, UI or API behaviour was changed.

- Published as the GitHub repository `VARUNA`, continuing the history of the earlier `SIH-1` prototype repository.
- Now tracked (previously untracked, see "Unresolved limitations" under 2.3.0): `Backend/routes/system_api.py`,
  `Backend/routes/security.py`, `Backend/services/providers.py`, `Backend/services/cyclone_crosscheck.py`,
  `Backend/data/bathymetry/gebco2020_indian_ocean.npz`, the validation suite (`Backend/scripts/validation_suite/`,
  `e2e_check.py`, `ui_e2e.py`), the newer test suites, `Backend/requirements-dev.txt`, and the reports,
  evidence and frozen reference data in `docs/`.
- Documentation: restructured `README.md`; new `docs/ARCHITECTURE.md`, `docs/API.md`, `docs/SETUP.md`,
  `docs/TESTING.md`, `CONTRIBUTING.md`, `SECURITY.md`; GitHub issue and pull-request templates.
- Repository configuration: extended `.gitignore` (packaging artifacts, OS/editor files), new `.gitattributes`
  (line endings, byte-exact datasets, vendored-code statistics).

## 2.3.0 — 2026-12-07 — production-quality refactoring and bug fixes

Varuna remains a maritime **decision-support prototype, not a certified navigation system**.
Architecture, UI design and features are unchanged; existing API fields are kept (new fields only added).

### Repository restructuring

| Before | After |
|---|---|
| `Backend/varuna_girl1/` | `Backend/routing_engine/` (engine, land_mask, clearance, weather_penalty, cii_calculator, imo_cii_constants) |
| `Backend/varuna_girl3/` | `Backend/safety_engine/` (safety_risk, safety_recommendations, safe_ports) |
| `Backend/varuna_girl1/{astar_router,cost_model,nsga_optimizer,ocean_grid,route_ranker,test_routing,weather_penalty_calculator}.py`, `main.py`, `requirements.txt`; `Backend/varuna_girl3/safe_reroute.py` | `legacy/routing_prototype/` (`main.py` → `cli_demo.py`) — confirmed unreferenced by the app |
| `Data/` (incl. `GIRL2_README.md`) | `legacy/data_pipeline_prototype/` (`README.md`); empty file `Data/git` removed |
| `Frontend/Project/stitch_indian_ocean_ship_navigator/` | `legacy/frontend_design_mockup/` |
| `Frontend/Project/index.html` + `Frontend/index.html` (byte-identical) | one canonical `Frontend/index.html` |
| `Frontend/Project/vendor/` | `Frontend/vendor/` |
| `Backend/varuna_girl1/data/land_50m.json` + `Backend/land_50m_indian_ocean.json` (byte-identical) | one `Backend/data/coastline/land_50m_indian_ocean.json` |
| `Backend/land_union.json` (unused) | `legacy/unused_data/land_union.json` |
| `check_ids.js` | `Frontend/tools/check_dom_ids.js` (path fixed) |
| `README.local-backup.md` | `legacy/README_previous_local.md` |
| `Project_Varuna_Technical_Documentation.pdf` | `docs/Project_Varuna_Technical_Documentation.pdf` (untracked, unchanged) |
| `.GITIGNORE` | `.gitignore` (adds venvs, secrets, tool caches, logs, `.claude/`) |

All imports, tests, scripts and docs were updated. "Girl N" labels in the legacy code were replaced by
module names. Bytecode (`*.pyc`), `Backend/data/cache/*` and the deleted ETOPO1 file were removed from the
Git index (files on disk untouched). The `/project` URL still serves the frontend for old links.
Top-level `Backend/` and `Frontend/` keep their capitalisation (renaming them only changes case and would
break existing launchers and links on case-insensitive file systems).

### Critical fixes

- **Land mask** — a missing, unreadable or empty coastline file used to become empty geometry, so every
  route (including over land) validated as water-only. It now raises `LandMaskUnavailable`; the server
  starts degraded, `/health` and `/api/status` report it, routing endpoints answer **503**. A candidate that
  crosses the mask can no longer be labelled even as a fallback; if all do, the API answers 422.
- **Cyclone service** — when one storm's GDACS geometry request failed the storm was silently dropped and the
  previous good data overwritten. Now the previous geometry is reused (`cached_geometry`, source
  `cached_gdacs`) or the listed storm is kept with a conservative assumed 34-kt radius (`assumed_radius`).
  Status reports `incomplete`, `failed_events`, `data_quality_counts`, `stale`, and mode `DEGRADED`.
- **Voyage monitoring** — elapsed time and fuel of the *sailed* part were recomputed by replaying the whole
  route at the *current* speed, so a speed change or slow-steaming reroute rewrote history. The client now
  sends `progress` (elapsed h, fuel); sailed distance is recomputed from geometry. The legacy replay is
  kept only as a labelled fallback (`position.history_source`).
- **API security** — `/api/admin/outage` was open to anyone: now disabled by default (404) and protected by
  a Bearer token (constant-time compare). CORS restricted from `*` to configured local origins. Interactive
  docs off by default. 500 responses no longer echo exception text; provider error texts are redacted
  (API keys appeared in stored `last_error` values via request URLs); the tile proxy no longer returns the
  key-bearing URL; `/api/providers` no longer exposes server paths. Inputs bounded: route length and
  coordinates, `current_index`, string lengths, controlled-cyclone parameters, vessel overrides (NaN/∞/
  implausible values rejected). `DELETE /api/hazards/cyclones/controlled` now requires `DEMO_CYCLONE_MODE`.
- **Weather service** — configurable timeouts, one bounded retry (existing circuit breaker and budget
  kept). Data older than the stale limit were served indefinitely as "cached"; now values are withheld and
  labelled `stale_expired`. "Served from" was reported as live when live and cached points were mixed and
  only for the marine source; now `mixed` and set for both sources. Each point carries `data_class`.
- **Dynamic rerouting** — weather-only hazards were detected but alternatives were compared only on
  cyclone exposure, so they could never be chosen. They are now compared on hours at/above the vessel's
  Hs/wind limits (`WEATHER_REROUTE_*`). Track identity used exact vertex equality, so a re-planned copy of
  the current track could count as a new route; it now uses a Hausdorff tolerance (25 km). Candidates must
  also be water-only. Comparisons now include CO₂, CII and weather-limit hours.
- **Frontend synchronisation** — a distance/speed unit toggle re-rendered headline stats from the original
  pre-reroute response (stale values). After a reroute only distance/ETA/fuel were updated (not safety,
  CII/CO₂, advisory). Changing the speed mid-voyage restarted planning from the origin. Now one render path
  uses the current voyage's metrics for all headline values, panels and banner; an en-route speed change
  re-plans only the remainder; the 10-minute auto-refresh no longer resets a paused voyage.
- **Dataset labels** — UI and `/api/status` said "ETOPO1"; the bundled dataset is GEBCO 2020.

### Scientific reliability

- A* heuristic: the fixed 0.6 × great-circle factor was inadmissible with strong favourable currents
  (e.g. 8 kn ship, 6 kn current → 0.57). The current credit is now clamped and the heuristic is a
  per-profile proven lower bound (admissible and consistent); tested over extreme cases.
- Unknown depth is no longer a pass: a route with no verifiable sample is `UNVERIFIED`. Port registry
  depths are compared with draft + 10 % port UKC (`insufficient_ukc`).
- Route responses add `route_validity` (`INDICATIVE_PASS` / `NOT_ACCEPTABLE`, problems, unverified parts),
  `data_provenance` (live model / cached / stale / synthetic / unavailable; estimated quantities),
  `demo_mode` and a decision-support `disclaimer`. `/api/status` labels DEMO mode explicitly.
- Centralised in `services/config.py`: security settings, land-mask path, timeouts/retries, cyclone cache
  and assumed radius, port UKC, default weather limits, gust factor, weather-reroute and same-track thresholds.

### Validation (all executed on 2026-12-06/07, Windows 11, Python 3.13.15; live providers reachable)

| Suite | Before changes | After changes |
|---|---|---|
| test_cii_proper | 9/9 pass | 9/9 pass |
| test_voyage_model | 8/8 pass | 8/8 pass |
| test_data_resilience | 10/10 pass | 10/10 pass |
| test_integrations | 9/9 pass | 9/9 pass |
| test_rerouting | 6/6 pass | 6/6 pass |
| test_routes (4 live voyages incl. Chennai→Singapore, 2,938 km) | pass | pass |
| test_graph_and_api (incl. the two 325-port-pair graph validations) | pass | pass (96 % distinct alternatives, 74 % four tracks) |
| **new** test_regressions | — | 14/14 pass |
| **new** test_api_security (two real server processes, DEMO_MODE) | — | 26/26 checks pass |
| **new** Frontend/tools/ui_sync_check.html (headless Edge, DEMO_MODE, Chennai→Singapore) | — | 16/16 checks pass |

Not run: `scripts/validate_scenarios.py` and `scripts/e2e_check.py` (they regenerate the committed reports
in `docs/`), `scripts/ui_e2e.py` (needs `websocket-client`, not installed; it also overwrites
`docs/evidence/`). The reports in `docs/` therefore describe the previous version.

### Unresolved limitations

- Weather inputs are numerical model output, not observations; the added-resistance, speed-loss and fuel
  models are uncalibrated; ETA/fuel are point estimates without uncertainty bounds.
- Wind does not enter added resistance (waves only).
- GEBCO and the 1:50m coastline are not charts; port approaches and narrow straits stay unverified.
- `assumed_radius` storms have no forecast track; the 300 km radius is an assumption, not data.
- The sailed history is supplied by the client (no server-side voyage log / AIS).
- Admin auth is a single shared token; there is no user management or rate limiting.
- The Git index was only adjusted for moves and exclusions; several runtime files (e.g.
  `routes/system_api.py`, `services/providers.py`, the GEBCO `.npz`) were already untracked and remain so.
