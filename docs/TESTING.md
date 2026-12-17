# VARUNA — Testing and Validation

VARUNA is verified at three levels:

1. **Test suites** (`Backend/tests/`) — fast, mostly offline checks of algorithms, models, resilience and the API.
2. **End-to-end checks** (`Backend/scripts/e2e_check.py`, `ui_e2e.py`, `Frontend/tools/`) — the real HTTP API
   and the real UI in a headless browser.
3. **Validation suite** (`Backend/scripts/validate_scenarios.py`) — 13 experiments (E0–E12) against formulas,
   independent datasets and observations, producing the [validation report](VALIDATION_REPORT.md).

No pytest is required: every suite is a plain Python script that exits non-zero on the first failure.

## 1. Test suites

Install the runtime dependencies (`pip install -r Backend/requirements.txt`) and run from `Backend/`:

| Suite | Network | What it covers |
|---|---|---|
| `tests/test_regressions.py` | offline | Missing coastline / depth data, land-crossing routes, UKC, partial GDACS failure, secret redaction, stale cache, speed changes during a voyage, reroute metrics, weather-only hazards, anti-oscillation, A* heuristic admissibility, vessel-threshold validation, module renames |
| `tests/test_astar_search.py` | offline | A* search on small hand-built graphs, checked against an independent Dijkstra: cheapest rather than fewest-leg path, zero heuristic (plain Dijkstra), unreachable destination, direct leg, edges too shallow for the draft, 60 seeded random graphs |
| `tests/test_cii_proper.py` | offline | IMO CII maths with hand-checked cases, including the MEPC.354(78) worked example |
| `tests/test_voyage_model.py` | offline | Speed / ETA / fuel / currents / speed loss with a stubbed weather provider; wave added-resistance multiplier, route-plan legs and offsets, voyage cost |
| `tests/test_data_resilience.py` | offline | HTTP 429, 5xx, timeouts, stale cache, forecast horizon, partial data, API key handling, call budget, GDACS parser |
| `tests/test_integrations.py` | offline | Provider response validation, recovery after outage, GDACS cone and malformed data, JTWC / IBTrACS parsers, config loading, map-config secrecy, GEBCO sanity, port registry |
| `tests/test_rerouting.py` | offline | Controlled cyclones on Chennai → Singapore: far / near / across / no-escape / planning-time |
| `tests/test_graph_and_api.py` | mixed* | Land safety of the routing graph and all 325 port pairs, API contract |
| `tests/test_api_security.py` | offline | Two real server processes in DEMO_MODE on ports **8031 / 8032**: admin auth, CORS, invalid input, 503 without coastline, frontend serving, Chennai → Singapore route + monitoring |
| `tests/test_routes.py` | **live** | Four reference voyages end to end with live Open-Meteo / GDACS data |

\* the graph and port-pair checks use local data only; the API-contract check runs one full route
calculation (Mumbai/JNPT → Singapore) with live providers when they are reachable.

Run everything (bash):

```bash
cd Backend
for t in regressions astar_search cii_proper voyage_model data_resilience integrations rerouting graph_and_api api_security routes; do
  echo "== $t"; python tests/test_$t.py || break
done
```

PowerShell:

```powershell
cd Backend
foreach ($t in "regressions","astar_search","cii_proper","voyage_model","data_resilience","integrations","rerouting","graph_and_api","api_security","routes") {
  Write-Host "== $t"; python "tests/test_$t.py"; if ($LASTEXITCODE -ne 0) { break }
}
```

## 2. End-to-end checks

| Check | Requirements | Output |
|---|---|---|
| `python scripts/e2e_check.py` | a running server (start it with `DEMO_CYCLONE_MODE=true`); outage checks only when `VARUNA_ADMIN_TOKEN` is exported and the server was started with the admin API enabled | `docs/E2E_REPORT.md`, `docs/e2e_results.json` |
| `python scripts/ui_e2e.py` | a running server with `DEMO_CYCLONE_MODE=true`, Microsoft Edge or Chrome, `pip install -r requirements-dev.txt` (`websocket-client`) | screenshots and `docs/evidence/ui_e2e_results.json` |
| `node Frontend/tools/check_dom_ids.js` | Node.js | lists element ids used by the script but missing from the page |
| `Frontend/tools/ui_sync_check.html` | a running server (DEMO_MODE recommended) | open `http://127.0.0.1:8000/project/tools/ui_sync_check.html`; prints `RESULT {...}` |

Headless variant of the synchronisation check:

```bash
msedge --headless --disable-gpu --virtual-time-budget=3600000 --dump-dom http://127.0.0.1:8000/project/tools/ui_sync_check.html
```

> `e2e_check.py` and `ui_e2e.py` **overwrite** the committed evidence in `docs/` (they write next to the
> script, under `../docs/`). To verify a build without touching the committed evidence, run them from a
> separate clone, as the [end-to-end workflow](#5-continuous-integration) does. Commit regenerated evidence only
> together with the code change it documents.

**Test-only dependencies** (`Backend/requirements-dev.txt`): `websocket-client` (DevTools connection used by
`ui_e2e.py` and `capture_screenshots.py`) and `matplotlib` (validation graphs). Neither is needed to run
VARUNA. The browser checks also need a local Microsoft Edge or Google Chrome.

Documentation screenshots are produced the same way by `python scripts/capture_screenshots.py` (see
[screenshots/README.md](screenshots/README.md)).

## 3. Validation suite (E0–E12)

```bash
pip install -r Backend/requirements-dev.txt      # matplotlib for the graphs
python Backend/scripts/validate_scenarios.py     # from the repository root
#   --skip-live            skip the live-provider experiments (E11, E12)
#   --only E1,E2           run a subset (reports are still regenerated)
#   --refresh-references   re-download the independent reference datasets
```

Outputs: `docs/VALIDATION_REPORT.md` (+ `.pdf` when Edge/Chrome is available), `docs/validation_results.json`,
`docs/FORMULA_VALIDATION.md`, `docs/SPARC_VIVA.md`, CSV evidence in `docs/evidence/validation/` and graphs in
`docs/evidence/graphs/`. Previous outputs are archived to `docs/archive/validation_<timestamp>/` first.

Independent reference datasets are frozen in `docs/reference_data/` with provenance (source URL, retrieval
time, SHA-256 of the raw download, licence) in `docs/reference_data/PROVENANCE.json`. Raw downloads are
cached in `Backend/data/cache/validation_raw/` (git-ignored) and only fetched with `--refresh-references`.

### Recorded results (validation run of 2026-12-07)

From [VALIDATION_REPORT.md](VALIDATION_REPORT.md): **9 PASS, 4 FAIL** experiments; 93 / 106 individual
checks passed, 5 failed, 8 not validated.

| ID | Experiment | Status | Key result (quoted from the report) |
|---|---|---|---|
| E0 | Formula verification and classification | PASS | 17 formulas classified (established, published constant, engineering approximation, self-designed) |
| E1 | Route accuracy vs. MARNET maritime network | PASS | Mean absolute percentage error 6.0 % |
| E2 | Production A* vs. independent Dijkstra | PASS | Dijkstra optimum reached in 112/112 cases; 137 vs 262 mean expansions |
| E3 | Geography vs. Natural Earth 1:10m coastline | FAIL | 2 open-water samples on 1:10m land (eastern Strait of Malacca, off Johor) — land absent from the 1:50m routing mask |
| E4 | Depth: draft, UKC, unknown depth | FAIL | UKC rule exact; Malacca transit accepted up to ~21.7 m draught vs. the published 20.5 m Malaccamax limit |
| E5 | Historical cyclone replay (IBTrACS) | FAIL | Gale-force hours 42.8 h → 0.0 h over 4 storms, but mean extra distance 16.67 % |
| E6 | Weather forecasts vs. METAR observations | PASS | Day-0 wind MAE 2.68 kt over 1,715 matched hours |
| E7 | Fuel comparison and sensitivity | FAIL | "Fuel-efficient" profile is a weighted heuristic, not a fuel minimiser (mean +1.69 % vs. shortest route) |
| E8 | CO₂ and indicative CII | PASS | Agrees with IMO factors to rounding precision |
| E9 | Reliability (existing suites) | PASS | 7/7 suites passed |
| E10 | Scalability | PASS | Warm DEMO requests p50 0.27 s / p95 0.71 s; cold start 2.4 s |
| E11 | Live scenario matrix | PASS | 35/35 directional checks |
| E12 | Controlled-cyclone baseline | PASS | 8/8 baseline checks |

The failing experiments document real limitations of the prototype; they are reported, not hidden. No
experiment validates VARUNA against real voyages (sailed tracks, noon-report fuel, AIS); every fuel or
exposure "saving" is a model estimate. Root causes, classification (model, data or test issue) and proposed
fixes for E3, E4, E5 and E7: **[VALIDATION_FINDINGS.md](VALIDATION_FINDINGS.md)**.

### Release verification (2026-12-11)

Executed on a fresh clone of the repository (Windows 11, Python 3.13.15, live providers reachable) before
publication:

| Check | Result |
|---|---|
| `test_regressions` · `test_cii_proper` · `test_voyage_model` | 14/14 · 9/9 · 8/8 pass |
| `test_data_resilience` · `test_integrations` · `test_rerouting` | 10/10 · 9/9 · 6/6 pass |
| `test_graph_and_api` (325 port pairs) | pass |
| `test_api_security` (two server processes) | 26/26 checks pass |
| `test_routes` (4 live voyages, 100 % of waypoints with live forecast) | pass |
| `node Frontend/tools/check_dom_ids.js` | no missing ids |
| `validate_scenarios.py` (full, incl. live E11/E12) | 9 PASS, 4 FAIL (E3, E4, E5, E7 — same findings as above); 94/107 checks; E11 36/36 |

The committed reports in `docs/` remain those of the 2026-12-07 run; the 2026-12-11 re-run reproduced the
same experiment outcomes.

Second pass (2026-12-11/12), in an isolated clone with a clean virtual environment holding the **latest**
releases of every dependency (the set recorded in `Backend/constraints.txt`, e.g. FastAPI 0.167.0, NumPy
2.5.5, SciPy 1.18.1):

| Check | Result |
|---|---|
| All nine test suites (same as above) | all pass |
| `e2e_check.py` — A live server, B mock provider failures (malformed JSON, HTTP 429 / 500) and recovery, C offline instance, D missing MapTiler key | **69 / 69 pass** |
| `ui_e2e.py` — headless Edge, Chennai → Singapore, simulation, severe controlled cyclone, offline basemap | **11 / 11 pass** |
| `pip check` · `pip-audit` | no broken requirements · no known vulnerabilities |

The end-to-end scripts wrote their reports inside that clone only; the committed `docs/E2E_REPORT.md` and
`docs/evidence/` (2026-10-11) were not changed.

## 4. Data used by tests

| Data | Location | Tracked |
|---|---|---|
| Coastline (Natural Earth 1:50m) | `Backend/data/coastline/` | yes — required; routing is disabled without it |
| Bathymetry (GEBCO 2020 subsets) | `Backend/data/bathymetry/` | yes — depth checks become `UNVERIFIED` without it |
| Vessel profiles, demo cyclones | `Backend/data/*.json` | yes |
| Frozen validation references | `docs/reference_data/` | yes |
| Forecast / cyclone caches, raw validation downloads | `Backend/data/cache/` | no — regenerated on demand |

## 5. Continuous integration

GitHub Actions workflows in `.github/workflows/`:

| Workflow | Trigger | What it runs |
|---|---|---|
| `ci.yml` → *Code quality and repository checks* | push to `main`, pull requests, manual | `pip check`; byte-compilation of all Python; Ruff limited to syntax errors, undefined names and unused imports (`E9,F63,F7,F82,F401`); the frontend DOM-id check; Markdown link / anchor check; repository hygiene (no secrets, caches, keys or user-specific paths tracked; required datasets present; `.env.example` consistent with the code) |
| `ci.yml` → *Dependency vulnerability audit* | same | `pip-audit` of `requirements.txt` and `requirements-dev.txt` |
| `ci.yml` → *Tests* | same | the offline suites, plus `test_graph_and_api.py` with `DEMO_MODE=true`, on Ubuntu (Python 3.11 and 3.13, latest dependencies; Python 3.13 with the pinned `constraints.txt`) and Windows (Python 3.13) |
| `e2e.yml` → *End-to-end (live providers)* | manual only | `test_routes.py`, `e2e_check.py` and `ui_e2e.py` (headless Chrome) against a fresh backend; reports and screenshots are uploaded as an artifact, nothing is committed |

The live-provider checks are manual because their results depend on the availability and rate limits of
Open-Meteo, GDACS, JTWC and IBTrACS. Ruff runs only on error classes because the code base has not been
formatted to a lint style; style-only rules would require changes to production code. `.github/dependabot.yml`
proposes monthly, grouped updates for GitHub Actions and the Python dependencies.

Helper scripts used by CI (standard library only, also runnable locally from the repository root):
`python .github/scripts/check_markdown_links.py` and `python .github/scripts/check_repository.py`.
