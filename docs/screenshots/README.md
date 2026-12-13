# Screenshots

Current screenshots of VARUNA 2.3.0, captured on **2026-12-11 (18:05 UTC)** from a running backend with
**live data** (Open-Meteo forecasts, GDACS cyclones; the UI status badge read *Data LIVE* in every view),
1920 × 1080 viewport, headless Microsoft Edge. Voyage: Chennai → Singapore, container ship, 18 kn, 14.5 m
draft, departing at capture time. The rerouting view uses an injected **controlled** test cyclone
(`DEMO_CYCLONE_MODE=true`); every other storm shown is live GDACS data. Capture details: [`capture.json`](capture.json).

| # | View | File |
|---|---|---|
| 1 | Route planning — four labelled candidates, headline metrics, route cards | [`01_route_planning.png`](01_route_planning.png) |
| 2 | Indicative voyage CII and CO₂ | [`02_cii_rating.png`](02_cii_rating.png) |
| 3 | Weather penalty per segment | [`03_weather_penalty.png`](03_weather_penalty.png) |
| 4 | Model forecast at each waypoint ETA | [`04_weather_forecast.png`](04_weather_forecast.png) |
| 5 | Turn-by-turn directions | [`05_directions.png`](05_directions.png) |
| 6 | Decision explanation and data-source status | [`06_decision_and_data.png`](06_decision_and_data.png) |
| 7 | Voyage simulator under way | [`07_voyage_simulator.png`](07_voyage_simulator.png) |
| 8 | Dynamic rerouting — diversion to a port of refuge after a severe controlled cyclone | [`08_dynamic_rerouting.png`](08_dynamic_rerouting.png) |
| 9 | Event log and captain advisory | [`09_event_log.png`](09_event_log.png) |
| 10 | Automatic offline-coastline basemap when tile servers are unreachable | [`10_offline_basemap.png`](10_offline_basemap.png) |

## Reproducing

```bash
cd Backend
DEMO_CYCLONE_MODE=true python main.py                    # in one terminal
pip install -r requirements-dev.txt                      # websocket-client
python scripts/capture_screenshots.py                    # in another terminal; writes to docs/screenshots/
```

Options: `--base URL`, `--browser PATH` (auto-detects Edge / Chrome), `--out DIR`, `--width`, `--height`.
Live data change continuously, so a new capture shows different weather, storms and metrics.

Basemap tiles © Esri (Esri, HERE, Garmin, © OpenStreetMap contributors, and the GIS user community), shown
with the attribution visible in each image; screenshot 10 uses only the bundled Natural Earth coastline.

## Social preview

[`../assets/social-preview.png`](../assets/social-preview.png) (1280 × 640) is the image GitHub shows when the
repository link is shared. It is composed from screenshot 1. GitHub has no API for it: upload it under
*Settings → General → Social preview → Edit → Upload an image*.

## Historical screenshots

The screenshots taken by the browser end-to-end test on 2026-10-11 remain unchanged as test evidence in
[`../evidence/`](../evidence/) (`ui_chennai_singapore_plan.png`, `ui_chennai_singapore_reroute.png`,
`ui_offline_basemap.png`).
