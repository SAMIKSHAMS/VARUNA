# Legacy prototypes (not used by the running application)

Everything here was moved out of the active code base after confirming that nothing in `Backend/`
or `Frontend/` imports, serves or reads it. It is kept for reference only, is not tested and is not
maintained.

| Path | Origin | What it is |
|---|---|---|
| `routing_prototype/` | `Backend/varuna_girl1/` (+ `safe_reroute.py` from `Backend/varuna_girl3/`) | grid A*, NSGA-II optimiser, route ranker, old weather-penalty calculator and CLI demo, superseded by `Backend/routing_engine/engine.py` and `Backend/services/` |
| `data_pipeline_prototype/` | `Data/` | the original standalone weather / safety / routing modules and their tests |
| `frontend_design_mockup/` | `Frontend/Project/stitch_indian_ocean_ship_navigator/` | static design mock-up (HTML, design notes, screenshot) |
| `unused_data/land_union.json` | `Backend/land_union.json` | land polygon union not read by any code |
| `README_previous_local.md` | `README.local-backup.md` | earlier local copy of the README |

Imports inside `routing_prototype/` were updated to the new package names (`routing_engine`,
`safety_engine`, `routing_prototype`); running them needs `Backend/` and `legacy/` on `PYTHONPATH`
and, for the NSGA-II module, `pymoo` (see `routing_prototype/requirements.txt`).
