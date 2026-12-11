"""
Registry of every external source / dataset / reference table Varuna depends on, with its live
status. Status vocabulary:
  LIVE          last request to the provider succeeded
  CACHED        no request needed yet in this process; fresh data served from cache
  DEGRADED      provider failing (or rate-limited) but recent data still served, labelled
  RATE_LIMITED  provider answered HTTP 429; serving cache / nothing until Retry-After
  UNAVAILABLE   provider failing and no usable data
  IDLE          not used yet in this process
  LOCAL         bundled dataset / internal algorithm, no network needed
  STATIC        reference table or documented assumption (no live source)
  NOT_CONFIGURED   optional provider that needs a developer credential
  NOT_INTEGRATED   evaluated, deliberately not ingested (reason given)
"""
import threading
import time
from datetime import datetime, timezone

import requests

from services import bathymetry, config, net
from services.cyclone_service import SOURCE as GDACS_SOURCE, hazard_status
from services.weather_service import FORECAST_SOURCE, MARINE_SOURCE, get_weather_status

_tile_probe = {"checked": 0.0, "status": "IDLE", "detail": None}
_tile_lock = threading.Lock()
TILE_PROBE_TTL_S = 1800


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat() if t else None


def _net_mode(name, stale_s=86400):
    st = net.status(name, max_fresh_s=stale_s)
    mode = {"OFFLINE": "UNAVAILABLE"}.get(st["mode"], st["mode"])
    return mode, st


def map_config():
    prov = config.MAP_TILE_PROVIDER
    if prov not in ("esri", "osm", "maptiler", "offline") or (prov == "maptiler" and not config.MAPTILER_API_KEY):
        prov = "esri"
    esri = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas"
    cfg = {
        "esri": {"tile_url": f"{esri}/World_Dark_Gray_Base/MapServer/tile/{{z}}/{{y}}/{{x}}",
                 "labels_url": f"{esri}/World_Dark_Gray_Reference/MapServer/tile/{{z}}/{{y}}/{{x}}",
                 "attribution": "Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors, and the GIS user community",
                 "max_native_zoom": 16, "class_name": "basemap-tiles",
                 "licence": "Keyless Esri basemap service; attribution required. Confirm Esri terms of use for your deployment."},
        "osm": {"tile_url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png", "labels_url": None,
                "attribution": "&copy; OpenStreetMap contributors", "max_native_zoom": 19, "class_name": "basemap-osm",
                "licence": "OSM tile usage policy: light use only, attribution required (operations.osmfoundation.org/policies/tiles/)."},
        "maptiler": {"tile_url": "/api/tiles/maptiler/{z}/{x}/{y}.png", "labels_url": None,
                     "attribution": "&copy; MapTiler &copy; OpenStreetMap contributors", "max_native_zoom": 18,
                     "class_name": "basemap-maptiler",
                     "licence": "MapTiler Cloud plan terms; key kept on the server (tiles proxied)."},
        "offline": {"tile_url": None, "labels_url": None, "attribution": "Coastline: Natural Earth (public domain)",
                    "max_native_zoom": 10, "class_name": None, "licence": "Natural Earth: public domain."},
    }[prov]
    return dict(cfg, provider=prov, offline_geojson_url="/api/land",
                offline_attribution="Coastline: Natural Earth 1:50m (public domain)")


def _probe_tiles():
    """Backend-side check that the configured tile service answers (one tile, every 30 min, async)."""
    cfg = map_config()
    if cfg["provider"] == "offline":
        st, detail = "LOCAL", "offline coastline only"
    else:
        url = cfg["tile_url"].replace("{z}", "4").replace("{x}", "11").replace("{y}", "7")
        if url.startswith("/api/tiles/maptiler"):
            url = (f"https://api.maptiler.com/maps/{config.MAPTILER_STYLE}/256/4/11/7.png?key={config.MAPTILER_API_KEY}")
        try:
            r = requests.get(url, timeout=10, headers={"User-Agent": "Varuna-prototype/2.2"})
            ok = r.ok and r.headers.get("content-type", "").startswith("image")
            st, detail = ("LIVE" if ok else "UNAVAILABLE"), f"HTTP {r.status_code} {r.headers.get('content-type', '')}"
        except requests.RequestException as e:
            st, detail = "UNAVAILABLE", str(e)[:120]
    with _tile_lock:
        _tile_probe.update(checked=time.time(), status=st, detail=detail)


def tile_status():
    if time.time() - _tile_probe["checked"] > TILE_PROBE_TTL_S:
        _tile_probe["checked"] = time.time()           # avoid duplicate probes
        threading.Thread(target=_probe_tiles, daemon=True).start()
    return dict(_tile_probe, checked_utc=_iso(_tile_probe["checked"]))


def registry():
    wx = get_weather_status()
    hz = hazard_status()
    marine_mode, marine = _net_mode(MARINE_SOURCE)
    wind_mode, wind = _net_mode(FORECAST_SOURCE)
    if wx["mode"] == "CACHED":
        marine_mode = wind_mode = "CACHED"
    if wx["mode"] == "DEMO":
        marine_mode = wind_mode = "DEMO"
    jt_mode, jt = _net_mode("jtwc_rss")
    ib_mode, ib = _net_mode("ibtracs_active")
    cc = hz.get("crosscheck", {})
    tiles = tile_status()
    mc = map_config()
    return [
        {"id": "open_meteo_marine", "name": "Open-Meteo Marine API", "kind": "live API",
         "capability": "waves, swell, wave period, wind-sea, ocean currents (hourly, ~10 days)",
         "status": marine_mode, "last_success_utc": marine["last_success_utc"], "last_error": marine["last_error"],
         "key": "optional (OPEN_METEO_API_KEY for commercial use)", "key_configured": bool(config.OPEN_METEO_API_KEY),
         "docs": "https://open-meteo.com/en/docs/marine-weather-api", "licence": "CC BY 4.0 data; free API non-commercial",
         "used_by": ["ETA/speed loss", "fuel", "safety", "routing edge costs", "map click", "weather panel"]},
        {"id": "open_meteo_forecast", "name": "Open-Meteo Forecast API", "kind": "live API",
         "capability": "10 m wind, gusts, precipitation, visibility, MSL pressure (hourly, 10 of 16 days)",
         "status": wind_mode, "last_success_utc": wind["last_success_utc"], "last_error": wind["last_error"],
         "key": "optional (OPEN_METEO_API_KEY)", "key_configured": bool(config.OPEN_METEO_API_KEY),
         "docs": "https://open-meteo.com/en/docs", "licence": "CC BY 4.0 data; free API non-commercial",
         "used_by": ["safety (wind, gusts, visibility)", "voluntary speed reduction", "routing edge costs"]},
        {"id": "gdacs", "name": "GDACS tropical cyclones (JTWC/NOAA advisories)", "kind": "live API",
         "capability": "storm position, forecast track, 34/50/64-kt wind radii, uncertainty cone, alert level",
         "status": {"OFFLINE": "UNAVAILABLE"}.get(hz["mode"], hz["mode"]), "last_success_utc": hz.get("last_success_utc"),
         "last_error": hz.get("last_error"), "key": "none", "key_configured": None,
         "docs": "https://www.gdacs.org/Knowledge/models_tc.aspx", "licence": "GDACS terms (EC JRC / UN OCHA); attribution",
         "used_by": ["cyclone risk at ETA", "routing", "rerouting", "map"]},
        {"id": "jtwc_rss", "name": "JTWC warning feed (RSS)", "kind": "live feed (cross-check)",
         "capability": "list of active tropical-cyclone warnings by basin", "status": jt_mode,
         "last_success_utc": jt["last_success_utc"], "last_error": jt["last_error"], "key": "none", "key_configured": None,
         "docs": "https://www.metoc.navy.mil/jtwc/jtwc.html", "licence": "US Government public information",
         "used_by": [f"cyclone cross-check ({cc.get('status', '-')})"]},
        {"id": "ibtracs_active", "name": "NOAA IBTrACS ACTIVE (provisional best tracks)", "kind": "dataset (cross-check)",
         "capability": "recent storm positions / intensities - research data, not a warning feed", "status": ib_mode,
         "last_success_utc": ib["last_success_utc"], "last_error": ib["last_error"], "key": "none", "key_configured": None,
         "docs": "https://www.ncei.noaa.gov/products/international-best-track-archive", "licence": "NOAA public domain",
         "used_by": [f"cyclone cross-check ({cc.get('status', '-')})"]},
        {"id": "imd_rsmc", "name": "IMD RSMC New Delhi", "kind": "official bulletins (HTML/PDF)",
         "capability": "official North Indian Ocean cyclone warnings", "status": "NOT_INTEGRATED",
         "last_success_utc": None, "last_error": None, "key": "none", "key_configured": None,
         "docs": "https://rsmcnewdelhi.imd.gov.in/", "licence": "IMD",
         "used_by": ["linked for official warnings (no machine-readable feed found, checked 2026-10-11)"]},
        {"id": "map_tiles", "name": f"Basemap tiles ({mc['provider']})", "kind": "client-side tiles",
         "capability": "basemap for the map view", "status": tiles["status"], "last_success_utc": tiles["checked_utc"],
         "last_error": tiles["detail"] if tiles["status"] != "LIVE" else None,
         "key": "MapTiler only (MAPTILER_API_KEY, proxied)", "key_configured": bool(config.MAPTILER_API_KEY),
         "docs": "https://developers.arcgis.com/documentation/mapping-apis-and-services/maps/basemaps/",
         "licence": mc["licence"], "used_by": ["map (falls back to the offline Natural Earth coastline)"]},
        {"id": "natural_earth", "name": "Natural Earth 1:50m land polygons", "kind": "dataset (bundled)",
         "capability": "land mask, distance to coast, offline basemap (/api/land)", "status": "LOCAL",
         "last_success_utc": None, "last_error": None, "key": "none", "key_configured": None,
         "docs": "https://www.naturalearthdata.com/", "licence": "public domain",
         "used_by": ["land-crossing checks", "graph", "coastal risk", "offline basemap"]},
        {"id": "gebco", "name": "GEBCO 2020 bathymetry (NOAA ERDDAP subset)", "kind": "dataset (bundled)",
         "capability": "seabed depth for draft / UKC checks (indicative, not for navigation)",
         "status": "LOCAL" if bathymetry.available() else "UNAVAILABLE", "last_success_utc": None, "last_error": None,
         "key": "none", "key_configured": None, "docs": "https://www.gebco.net/",
         "licence": "free with attribution; not for navigation", "used_by": ["draft feasibility", "graph edges", "safety"]},
        {"id": "vessel_profiles", "name": "Vessel class profiles", "kind": "static reference table",
         "capability": "DWT, drafts, speeds, fuel curve, weather limits (documented assumptions, overridable)",
         "status": "STATIC", "last_success_utc": None, "last_error": None, "key": "none", "key_configured": None,
         "docs": "Backend/data/vessel_profiles.json", "licence": "project assumptions",
         "used_by": ["fuel", "ETA", "routing (draft, limits)", "CII", "cost"]},
        {"id": "imo_cii", "name": "IMO CII constants (MEPC.352/353/354(78), Z factors)", "kind": "static reference table",
         "capability": "CO2 factors, reference lines, rating boundaries", "status": "STATIC",
         "last_success_utc": None, "last_error": None, "key": "none", "key_configured": None,
         "docs": "https://www.imo.org/en/OurWork/Environment/Pages/Air-Pollution.aspx",
         "licence": "IMO resolutions (verified 2026-10-11)", "used_by": ["CO2", "indicative voyage CII"]},
        {"id": "fuel_prices", "name": "Bunker prices", "kind": "static (configurable)",
         "capability": "USD/t per fuel type for the cost estimate", "status": "STATIC", "last_success_utc": None,
         "last_error": None, "key": "a live price feed would need a commercial subscription", "key_configured": None,
         "docs": ".env.example (VARUNA_PRICE_*)", "licence": "indicative values, not quotes", "used_by": ["voyage cost"]},
        {"id": "ports", "name": "Port registry (26 ports)", "kind": "static reference table",
         "capability": "port coordinates; indicative depths", "status": "STATIC", "last_success_utc": None,
         "last_error": "NGA World Port Index cross-check blocked: JSON API returned an incomplete list and the CSV "
                       "download answered HTTP 503 (2026-10-11)",
         "key": "none", "key_configured": None, "docs": "https://msi.nga.mil/Publications/WPI",
         "licence": "registry values are indicative", "used_by": ["origin / destination", "port-depth warnings"]},
        {"id": "geocoding", "name": "Geocoding", "kind": "not required",
         "capability": "place names to coordinates", "status": "NOT_INTEGRATED", "last_success_utc": None,
         "last_error": None, "key": "none (Open-Meteo geocoding is keyless if ever needed)", "key_configured": None,
         "docs": "https://open-meteo.com/en/docs/geocoding-api", "licence": "-",
         "used_by": ["not needed: voyages use the fixed port registry"]},
        {"id": "copernicus_marine", "name": "Copernicus Marine Service", "kind": "optional",
         "capability": "ocean physics / currents", "status": "NOT_INTEGRATED", "last_success_utc": None, "last_error": None,
         "key": "free account required", "key_configured": False, "docs": "https://data.marine.copernicus.eu/",
         "licence": "Copernicus licence", "used_by": ["not needed: currents come from the Open-Meteo Marine API"]},
        {"id": "ais", "name": "AIS vessel positions", "kind": "optional",
         "capability": "real vessel tracking", "status": "NOT_INTEGRATED", "last_success_utc": None, "last_error": None,
         "key": "provider key required (e.g. aisstream.io)", "key_configured": False, "docs": "https://aisstream.io/documentation",
         "licence": "provider terms", "used_by": ["not implemented: the simulator replays the planned voyage"]},
        {"id": "routing_engine", "name": "Varuna routing engine", "kind": "internal algorithm",
         "capability": "weighted A* candidates, voyage model, selection, rerouting", "status": "LOCAL",
         "last_success_utc": None, "last_error": None, "key": "none", "key_configured": None,
         "docs": "README.md#models-and-formulas", "licence": "project code", "used_by": ["all route outputs"]},
    ]
