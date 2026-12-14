# Contributing to VARUNA

Thank you for your interest in improving VARUNA. This guide explains how to set up a development
environment, the conventions the code base follows, and what is expected in a pull request.

## Development setup

```bash
git clone https://github.com/SAMIKSHAMS/VARUNA.git
cd VARUNA
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r Backend/requirements-dev.txt
cp .env.example .env        # optional; no API key is required
cd Backend
python main.py              # http://127.0.0.1:8000
```

See [docs/SETUP.md](docs/SETUP.md) for platform-specific details and troubleshooting.

## Project layout

| Path | Responsibility |
|---|---|
| `Backend/routes/` | HTTP layer only: request/response models (`schemas.py`), admin auth (`security.py`) |
| `Backend/services/` | Domain services: routing pipeline, voyage model, weather, cyclones, bathymetry, rerouting, config |
| `Backend/routing_engine/` | Route graph, time-dependent A*, land mask, coast clearance, IMO CII maths |
| `Backend/safety_engine/` | Waypoint risk model, advisories, ports of refuge |
| `Backend/tests/` | Script-runnable test suites (no pytest needed) |
| `Backend/scripts/` | Validation suite (E0–E12) and end-to-end checks |
| `Frontend/` | Single-page app (`index.html`), vendored libraries, UI check tools |
| `legacy/` | Archived prototypes — **not imported by the app; do not add new code here** |

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Engineering conventions

These rules are relied on throughout the code base; please keep them:

1. **One source of truth.** Speed, ETA and fuel come only from `services/voyage_model.py`; route geometry
   and timing only from `services/route_plan.py`; configuration only from `services/config.py`.
2. **Never fabricate data.** Missing weather is `null` / `unavailable`, never a simulated value labelled live.
   Unknown depth is `UNVERIFIED`, never a pass. Every value carries its provenance (`source`, `data_class`).
3. **Fail safe.** Missing reference data (e.g. the coastline) disables routing (HTTP 503) rather than
   degrading silently.
4. **Assumptions are settings.** New thresholds, weights or prices go into `services/config.py` with an
   environment variable and a line in `.env.example`.
5. **API compatibility.** Existing response fields are not renamed or removed; add new fields instead.
6. **Secrets stay server-side.** Never send a key to the browser or include it in an error message.

Python style: standard library first, then third-party, then project imports; type hints on public
functions; docstrings explaining *why* a model or rule exists, with its source (paper, IMO resolution,
dataset) where applicable.

## Tests

All suites are plain scripts that exit non-zero on failure. From `Backend/`:

```bash
python tests/test_regressions.py
python tests/test_astar_search.py
python tests/test_cii_proper.py
python tests/test_voyage_model.py
python tests/test_data_resilience.py
python tests/test_integrations.py
python tests/test_rerouting.py
python tests/test_graph_and_api.py
python tests/test_api_security.py   # starts servers on ports 8031/8032
python tests/test_routes.py         # needs internet (live providers)
```

Changes to routing, the voyage model, safety or emissions should also be checked with the validation
suite (`python Backend/scripts/validate_scenarios.py`). It regenerates the reports in `docs/` and archives
the previous ones in `docs/archive/` — commit the regenerated reports together with the change.
Full details: [docs/TESTING.md](docs/TESTING.md).

## Continuous integration

Every push to `main` and every pull request runs `.github/workflows/ci.yml`: code-quality and repository
checks, a dependency vulnerability audit, and the offline test suites on Ubuntu (Python 3.11 and 3.13) and
Windows (Python 3.13). A pull request should be green before review. The checks can be run locally:

```bash
python .github/scripts/check_repository.py       # secrets, caches, local paths, required data, .env.example
python .github/scripts/check_markdown_links.py   # broken links / anchors in Markdown
node Frontend/tools/check_dom_ids.js             # must print: Missing IDs referenced in JS: []
```

The live-provider end-to-end workflow (`.github/workflows/e2e.yml`) is started manually from the *Actions* tab.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/):

```
feat: add wind-added resistance to the voyage model
fix: keep cached GDACS geometry when one event fails
docs: document the UKC rule for the Singapore Strait
test: cover weather-only reroute thresholds
refactor | chore | perf | ci: ...
```

## Pull requests

1. Create a branch from `main` (`feat/…`, `fix/…`, `docs/…`).
2. Keep each pull request focused on one change.
3. Run the relevant test suites and list them in the PR template.
4. Update `README.md`, `docs/` and `CHANGELOG.md` when behaviour or configuration changes.
5. Never commit `.env`, API keys, `Backend/data/cache/` or `__pycache__/`.

## Reporting issues

Use the issue templates. For security problems follow [SECURITY.md](SECURITY.md) instead of opening a
public issue.
