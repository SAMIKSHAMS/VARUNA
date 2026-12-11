# Varuna — Optimal Ship Routing System

AI-assisted voyage planning for the Indian Ocean: four Pareto route alternatives
(Recommended, Safest, Fastest, Fuel-Efficient), all validated against a 50 m coastline
mask, scored with **dynamic Open-Meteo weather (the hourly forecast at each waypoint's ETA)**,
IMO CII ratings, a per-segment weather penalty model and a captain advisory.

## Run it

**Windows:** double-click `run_varuna.bat`. It installs dependencies if needed, starts the
backend, and opens the app at <http://127.0.0.1:8000/>.

**Manual:**
```
cd Backend
pip install -r requirements.txt
python main.py            # serves API + frontend on http://127.0.0.1:8000
```
You can also open `Frontend/index.html` directly; it finds the backend on port 8000 (or 8080)
by itself, and reconnects automatically if the backend starts later.

An internet connection is required for map tiles (Esri), Tailwind/Leaflet CDNs and live weather.
If the weather API is unreachable, waypoints fall back to a simulated sea state and are labelled `SIM`.

## Features

| Area | What it does |
|---|---|
| Routing | Dijkstra over a land-verified Indian Ocean corridor graph, with storm-weighted edges per priority; zero land crossings across all 325 port pairs |
| Dynamic weather | Open-Meteo hourly forecast of waves, currents, and 10 m wind, sampled at the hour the ship reaches each waypoint (marine data ~9 days ahead; beyond that the last hour is held and flagged `HOLD`). Set a **Departure Time** up to 9 days ahead and the forecast is re-sampled. The route graph's storm and current costs also use the forecast. Auto-refreshes every 10 minutes. Click the map for live conditions plus a 24 h outlook |
| Route alternatives | Fastest hugs the coast (≥ 8 km), Fuel-Efficient follows currents (≥ 35 km), Recommended keeps ~70 km of sea room, and Safest uses a generated deep-water lane ~160 km out, avoiding piracy zones and storms |
| Safety | Per-waypoint risk from waves, wind, current, storm probability, shallow water, and piracy zones; hazard layer on the map |
| Weather penalty | Directional added-resistance model per segment (head/beam/following seas), with extra fuel and speed loss |
| IMO CII | Voyage CII estimate per MEPC.337/338(76), compared across all four routes |
| Captain advisory | Alert level, recommended speed, delay versus safest route, nearest port of refuge |
| Voyage sim | Animated passage along the selected route with sea state ahead |
| Export | Voyage plan JSON (route, weather, advisory, CII) |

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Service health |
| GET | `/api/ports` | Port registry used by the UI |
| POST | `/api/route/calculate` | Compute all four routes with weather, safety, CII, and advisory. Optional `departure_time` (ISO 8601; default now, max +9 days) |
| GET | `/api/weather/point?lat=&lon=` | Live sea state at a position, a 24 h forecast outlook, and the nearest port of refuge |
| GET | `/api/status` | Weather provider status / cache |

Interactive docs: <http://127.0.0.1:8000/docs>

## Tests
```
cd Backend
python tests/test_graph_and_api.py   # graph land-safety, all port pairs, API contract
python tests/test_cii_proper.py      # IMO CII maths
python tests/test_routes.py          # end-to-end route scenarios
python -m routing_engine.test_routing  # penalty model + grid A*
```

## Layout
```
Backend/   FastAPI app (main.py), routes/, services/, routing_engine/ (routing, CII, penalty), safety_engine/ (safety, advisory)
Frontend/  index.html (single-page app; Project/index.html is the copy served by the backend)
Data/      Original standalone module prototypes (not used by the running app)
```
