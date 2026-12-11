# Varuna end-to-end report

Generated 2026-10-11T18:22:34.306931+00:00 by `Backend/scripts/e2e_check.py` through the HTTP API (A: live server, B: mock failing provider, C: offline instance, D: missing-key configuration).

**68 PASS, 0 FAIL** (only executed checks are listed).

| Part | Check | Result | Evidence |
|---|---|---|---|
| A | health | PASS | {"status":"ok","service":"Varuna Routing Backend","version":"2.2.0"} |
| A | status endpoint | PASS | mode=LIVE weather=LIVE cyclones=LIVE demo_cyclone_mode=True |
| A | provider registry lists all sources | PASS | {'open_meteo_marine': 'LIVE', 'open_meteo_forecast': 'LIVE', 'gdacs': 'LIVE', 'jtwc_rss': 'LIVE', 'ibtracs_active': 'LIVE', 'imd_rsmc': 'NOT_INTEGRATED', 'map_tiles': 'LIVE', 'natural_earth': 'LOCAL', 'gebco': 'LOCAL', 'vessel_profiles': 'STATIC', 'imo_cii': 'STATIC', 'fuel_prices': 'STATIC', 'ports': 'STATIC', 'geocoding': 'NOT_INTEGRATED', 'copernicus_marine': 'NOT_INTEGRATED', 'ais': 'NOT_INTEG |
| A | GEBCO + Natural Earth datasets loaded | PASS | {'open_meteo_marine': 'LIVE', 'open_meteo_forecast': 'LIVE', 'gdacs': 'LIVE', 'jtwc_rss': 'LIVE', 'ibtracs_active': 'LIVE', 'imd_rsmc': 'NOT_INTEGRATED', 'map_tiles': 'LIVE', 'natural_earth': 'LOCAL', 'gebco': 'LOCAL', 'vessel_profiles': 'STATIC', 'imo_cii': 'STATIC', 'fuel_prices': 'STATIC', 'ports': 'STATIC', 'geocoding': 'NOT_INTEGRATED', 'copernicus_marine': 'NOT_INTEGRATED', 'ais': 'NOT_INTEG |
| A | port registry | PASS | 26 ports |
| A | vessel registry | PASS | ['container', 'bulk', 'tanker', 'vlcc', 'general_cargo', 'lng_carrier', 'lpg_carrier'] |
| A | map config (no secrets) | PASS | esri |
| A | frontend served | PASS | 201509 bytes |
| A | bundled Leaflet (offline fallback) served | PASS | 200 |
| A | offline coastline GeoJSON | PASS | 155543 bytes |
| A | weather point: live model values with provenance | PASS | {'source': 'forecast', 'wave_height_m': 1.58, 'swell_wave_height_m': 1.42, 'wind_speed_kt': 11.5, 'wind_gusts_kt': 15.9, 'visibility_m': 18640.0, 'forecast_valid_time_utc': '2026-10-11T18:00:00+00:00', 'retrieved_at_utc': '2026-10-11T17:42:06.585127+00:00'} |
| A | chennai -> singapore: route computed | PASS | HTTP 200 in 0.5s |
| A | chennai -> singapore: distance = sum of segments = sum of directions legs | PASS | 2937.9 km, segments 2937.9 km, legs 2937.8 km |
| A | chennai -> singapore: ETA = plan arrival (simulator uses the same plan) | PASS | 91.5 h |
| A | chennai -> singapore: no land-mask crossings | PASS |  |
| A | chennai -> singapore: forecast read at each waypoint ETA | PASS | 36/36 waypoints with forecast; max /valid time - ETA/ 1.05 h; coverage 1.0; sources {'forecast': 36} |
| A | chennai -> singapore: fuel / cost / CO2 / CII present | PASS | fuel 358.6 t, cost 336745 USD, CO2 1116.6 t, CII 7.039 (D) |
| A | chennai -> singapore: alternatives are distinct candidates | PASS | 3 candidates |
| A | mumbai -> singapore: route computed | PASS | HTTP 200 in 0.8s |
| A | mumbai -> singapore: distance = sum of segments = sum of directions legs | PASS | 4560.3 km, segments 4560.3 km, legs 4560.4 km |
| A | mumbai -> singapore: ETA = plan arrival (simulator uses the same plan) | PASS | 142.5 h |
| A | mumbai -> singapore: no land-mask crossings | PASS |  |
| A | mumbai -> singapore: forecast read at each waypoint ETA | PASS | 51/51 waypoints with forecast; max /valid time - ETA/ 0.94 h; coverage 1.0; sources {'forecast': 51} |
| A | mumbai -> singapore: fuel / cost / CO2 / CII present | PASS | fuel 558.3 t, cost 524291 USD, CO2 1738.4 t, CII 7.06 (D) |
| A | mumbai -> singapore: alternatives are distinct candidates | PASS | 4 candidates |
| A | mumbai -> colombo: route computed | PASS | HTTP 200 in 0.2s |
| A | mumbai -> colombo: distance = sum of segments = sum of directions legs | PASS | 1679.4 km, segments 1679.4 km, legs 1679.4 km |
| A | mumbai -> colombo: ETA = plan arrival (simulator uses the same plan) | PASS | 51.8 h |
| A | mumbai -> colombo: no land-mask crossings | PASS |  |
| A | mumbai -> colombo: forecast read at each waypoint ETA | PASS | 18/18 waypoints with forecast; max /valid time - ETA/ 0.49 h; coverage 1.0; sources {'forecast': 18} |
| A | mumbai -> colombo: fuel / cost / CO2 / CII present | PASS | fuel 202.8 t, cost 190464 USD, CO2 631.5 t, CII 6.964 (D) |
| A | mumbai -> colombo: alternatives are distinct candidates | PASS | 4 candidates |
| A | singapore -> colombo: route computed | PASS | HTTP 200 in 0.2s |
| A | singapore -> colombo: distance = sum of segments = sum of directions legs | PASS | 2972.5 km, segments 2972.5 km, legs 2972.3 km |
| A | singapore -> colombo: ETA = plan arrival (simulator uses the same plan) | PASS | 90.4 h |
| A | singapore -> colombo: no land-mask crossings | PASS |  |
| A | singapore -> colombo: forecast read at each waypoint ETA | PASS | 35/35 waypoints with forecast; max /valid time - ETA/ 0.49 h; coverage 1.0; sources {'forecast': 35} |
| A | singapore -> colombo: fuel / cost / CO2 / CII present | PASS | fuel 354.2 t, cost 332622 USD, CO2 1102.9 t, CII 6.872 (D) |
| A | singapore -> colombo: alternatives are distinct candidates | PASS | 4 candidates |
| A | ship type change: fuel, ETA, CII reference all change | PASS | container 91.5 h / 358.6 t / req 6.338 vs bulk 127.9 h / 159.9 t / req 3.709 |
| A | speed change: slower = later and less fuel | PASS | 12/18/24 kn: 138.7/91.5/68.6 h, 177.2/358.6/621.5 t |
| A | draft change: required depth and fuel follow the draft | PASS | 10 m: 283.2 t, needs 12.0 m; 14.5 m: 358.6 t, needs 17.4 m |
| A | departure +3 d: forecast re-read 72 h later along the voyage | PASS | waypoint 6 forecast valid 2026-10-12T08:00:00+00:00 -> 2026-10-15T08:00:00+00:00 (72.0 h) |
| A | cyclone feed retrieved + cross-checked | PASS | GDACS LIVE, live IO cyclones 0, cross-check CONSISTENT (JTWC IO [], IBTrACS IO []) |
| A | controlled severe cyclone injected (labelled controlled) | PASS | {'lat': 1.248, 'lon': 90.119, 'r34_km': 300, 'r50_km': 180, 'r64_km': 90} |
| A | severe cyclone detected on future segments | PASS | max risk 100.0, 13 affected segments, 20.82 h in gale field; first affected 2026-10-13T02:44:53.287193+00:00 |
| A | alternatives evaluated | PASS | ['re-plan: fastest', 're-plan: efficient', 're-plan: recommended', 're-plan: safest', 'slow steam 75% on current track', 'slow steam 60% on current track', 'divert: Chennai', 'divert: Trincomalee', 'divert: Tuticorin'] |
| A | reroute decided and justified | PASS | REROUTE: Severe hazard: current route reaches cyclone risk 100.0/100 (20.82 h in the gale field). 're-plan: recommended' cuts exposure by 68% (max risk 38.8) for +27.4% remaining ETA. (2.8 s) |
| A | new voyage: geometry, directions and every metric refreshed | PASS | {'distance_km': [2937.9, 3941.8], 'eta_hours': [96.8, 121.9], 'fuel_tons': [377.4, 477.5], 'cost_usd': [354979, 448434], 'safety_score': [69.4, 84.7], 'max_cyclone_risk': [100.0, 38.8], 'gale_exposure_hours': [20.82, 0.0]} |
| A | new voyage continues the sailed plan (same clock) | PASS | position elapsed 5.31 h |
| A | re-planning with the cyclone avoids it | PASS | recommended max cyclone risk 39.4, distance 2937.9 -> 3921.9 km |
| A | cyclone cleared: route returns to the cyclone-free plan | PASS | 2937.9 km |
| A | invalid speed / draft / departure / ship type rejected (422) | PASS | ['Operating speed 18 kn is outside the Bulk carrier (Kamsarmax ~82,000 DWT) range 7-15 kn', 'Draft 16 m is outside the Container ship (~8,500 TEU) range 9 m (ballast) - 14.5 m (summer draft)', 'validation error', "Unknown ship type 'submarine'. Supported: bulk, container, general_cargo, lng_carrier, lpg_carrier, tanker, vlcc"] |
| A | outage: routing still works, cached data labelled CACHED | PASS | weather status DEGRADED, GDACS DEGRADED, point sources {'cached_forecast': 36} |
| A | recovery: provider back, data labelled live forecast again | PASS | weather status LIVE, sources {'forecast': 36} |
| B | route still computed while every provider fails | PASS | HTTP 200, 2937.9 km, weather coverage 0.0, sources {'unavailable': 36} |
| B | no invented weather: every waypoint 'unavailable' | PASS | {'unavailable': 36} |
| B | HTTP 429 reported as RATE_LIMITED | PASS | RATE_LIMITED: 429 Too Many Requests (Minutely API request limit exceeded) |
| B | malformed JSON counted as schema issues, not used | PASS | schema issues 7, recent ['expected 50 location(s), got dict', 'expected 50 location(s), got dict'], marine status DEGRADED |
| B | cyclone feed HTTP 500 reported as UNAVAILABLE | PASS | UNAVAILABLE: 500 Server Error: Internal Server Error for url: http://127.0.0.1:8099/gdacs?eventlist=TC&fromDate=2026-10-01&toDate=2026-10-11&alertlevel=Green%3BOrange%3BRed |
| B | recovery: forecasts flow again (validated mock data) | PASS | coverage 1.0, sources {'forecast': 36} |
| B | recovery: provider statuses back to LIVE | PASS | {'open_meteo_marine': 'LIVE', 'open_meteo_forecast': 'LIVE', 'gdacs': 'LIVE'} |
| C | local routing, distance, ETA, fuel, depth check work offline | PASS | 2937.9 km, 88.1 h, 345.2 t, depth PASS_OPEN_WATER, data mode OFFLINE |
| C | offline status reported, nothing claimed live | PASS | overall OFFLINE, weather OFFLINE, cyclones OFFLINE |
| C | map-click weather offline: null values, 'unavailable' | PASS | unavailable |
| D | actionable missing-key error at start-up / in /api/providers | PASS | [{'level': 'error', 'key': 'MAPTILER_API_KEY', 'message': 'VARUNA_MAP_TILE_PROVIDER=maptiler but MAPTILER_API_KEY is not set: create a key at https://cloud.maptiler.com/account/keys/ and put it in .env (falling back to esri)'}] |
| D | safe fallback to the keyless basemap | PASS | esri |
| D | tile proxy refuses without a key | PASS | MapTiler is not configured (set MAPTILER_API_KEY) |
