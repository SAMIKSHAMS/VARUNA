"""
Runtime configuration (environment variables) and model assumptions.

Every number below is either a provider limit (with its source) or an explicit
MODEL ASSUMPTION that can be overridden with an environment variable. See
.env.example at the repository root for the full list.

DEMO_MODE=true           no external weather calls; deterministic controlled weather field (labelled DEMO)
DEMO_CYCLONE_MODE=true   allow operator-injected controlled cyclone scenarios (labelled 'controlled');
                         live GDACS data are still used and never replaced
VARUNA_WEATHER_MARINE_URL / VARUNA_WEATHER_FORECAST_URL / VARUNA_CYCLONE_URL
                         override provider endpoints (used by the outage tests)
OPEN_METEO_API_KEY       optional: commercial Open-Meteo key. Without it the free tier is used
                         (no key needed; 600 calls/min, 5,000/h, 10,000/day per open-meteo.com/en/pricing)
"""
import os

_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REPO = os.path.dirname(_BACKEND)
ISSUES = []          # configuration problems found while loading (see validate())
LOADED_ENV_FILES = []


def _load_env_files(paths=None):
    """
    Read KEY=VALUE lines from <repo>/.env and Backend/.env (if present). Real environment variables
    always win (os.environ.setdefault). Secrets stay on the server: nothing here is sent to the browser.
    """
    for path in paths or (os.path.join(_REPO, ".env"), os.path.join(_BACKEND, ".env")):
        if not os.path.isfile(path):
            continue
        LOADED_ENV_FILES.append(path)
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" not in line:
                    ISSUES.append({"level": "warning", "key": None, "message": f"{os.path.basename(path)} line {n}: not KEY=VALUE"})
                    continue
                k, v = line.split("=", 1)
                v = v.split(" #", 1)[0].strip().strip('"').strip("'")
                os.environ.setdefault(k.strip(), v)


_load_env_files()


def _flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, str(default)).strip().lower()
    if raw not in ("1", "true", "yes", "on", "0", "false", "no", "off", ""):
        ISSUES.append({"level": "warning", "key": name, "message": f"{name}={raw!r} is not a boolean; using {default}"})
        return default
    return raw in ("1", "true", "yes", "on")


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return float(default)
    try:
        return float(raw)
    except ValueError:
        ISSUES.append({"level": "error", "key": name, "message": f"{name}={raw!r} is not a number; using default {default}"})
        return float(default)


DEMO_MODE = _flag("DEMO_MODE", False)
DEMO_CYCLONE_MODE = _flag("DEMO_CYCLONE_MODE", False) or DEMO_MODE

# ---------------------------------------------------------------
# API security
# ---------------------------------------------------------------
# Administrative endpoints (/api/admin/*: simulated provider outages) are DISABLED unless
# VARUNA_ENABLE_ADMIN_API=true AND VARUNA_ADMIN_TOKEN is set; callers must then send
# "Authorization: Bearer <token>". Interactive API docs (/docs, /redoc, /openapi.json) are off
# unless VARUNA_ENABLE_API_DOCS=true.
ENABLE_ADMIN_API = _flag("VARUNA_ENABLE_ADMIN_API", False)
ADMIN_TOKEN = os.environ.get("VARUNA_ADMIN_TOKEN", "").strip() or None
ENABLE_API_DOCS = _flag("VARUNA_ENABLE_API_DOCS", False)
# Browser origins allowed to call the API (comma separated). The bundled UI is served by the
# backend itself (same origin), so only local origins are allowed by default.
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "VARUNA_CORS_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000").split(",") if o.strip()]
MAX_ROUTE_POINTS = 2000              # upper bound on client-supplied routes (request size / CPU)

# ---------------------------------------------------------------
# Reference datasets
# ---------------------------------------------------------------
# Natural Earth 1:50m land polygons clipped to the routing area. Without it no route can be
# validated against the coastline, so routing is refused (HTTP 503) instead of guessing.
LAND_MASK_PATH = os.environ.get("VARUNA_LAND_MASK_PATH") or os.path.join(
    _BACKEND, "data", "coastline", "land_50m_indian_ocean.json")

# ---------------------------------------------------------------
# Weather provider (Open-Meteo)
# ---------------------------------------------------------------
OPEN_METEO_API_KEY = os.environ.get("OPEN_METEO_API_KEY", "").strip() or None
_OM_MARINE_DEFAULT = ("https://customer-marine-api.open-meteo.com/v1/marine" if OPEN_METEO_API_KEY
                      else "https://marine-api.open-meteo.com/v1/marine")
_OM_FORECAST_DEFAULT = ("https://customer-api.open-meteo.com/v1/forecast" if OPEN_METEO_API_KEY
                        else "https://api.open-meteo.com/v1/forecast")
MARINE_API_URL = os.environ.get("VARUNA_WEATHER_MARINE_URL", _OM_MARINE_DEFAULT)
WEATHER_API_URL = os.environ.get("VARUNA_WEATHER_FORECAST_URL", _OM_FORECAST_DEFAULT)

# Free-tier limits are counted per location (a 40-location request = 40 calls). Varuna stays
# below them with a client-side budget; exceeding them returns HTTP 429 for every request.
OM_BUDGET_PER_MIN = _float("VARUNA_OM_BUDGET_PER_MIN", 550)      # provider limit 600
OM_BUDGET_PER_HOUR = _float("VARUNA_OM_BUDGET_PER_HOUR", 4000)   # provider limit 5,000
OM_BUDGET_PER_DAY = _float("VARUNA_OM_BUDGET_PER_DAY", 9000)     # provider limit 10,000
# A forecast series for a 0.25 deg cell is reused for this long before it is refreshed.
# Global wave/wind models are re-run every 6-12 h, so 3 h keeps data current while
# protecting the daily budget.
FORECAST_TTL_S = _float("VARUNA_FORECAST_TTL_S", 3 * 3600)
FORECAST_STALE_MAX_S = _float("VARUNA_FORECAST_STALE_MAX_S", 24 * 3600)  # cached data still served (labelled CACHED)
# Older than FORECAST_STALE_MAX_S: values are withheld and the point is labelled 'stale_expired'.
WEATHER_CELL_DEG = 0.25
WEATHER_TIMEOUT_S = _float("VARUNA_WEATHER_TIMEOUT_S", 25.0)    # per HTTP request (50 locations x 240 h)
CYCLONE_TIMEOUT_S = _float("VARUNA_CYCLONE_TIMEOUT_S", 15.0)
HTTP_RETRIES = 1                                                 # retries for transient failures (bounded)

# ---------------------------------------------------------------
# Tropical cyclones (GDACS)
# ---------------------------------------------------------------
CYCLONE_LIST_URL = os.environ.get("VARUNA_CYCLONE_URL", "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH")
CYCLONE_GEOMETRY_URL = os.environ.get("VARUNA_CYCLONE_GEOMETRY_URL", "https://www.gdacs.org/gdacsapi/api/polygons/getgeometry")

# Indian Ocean area of interest for cyclone hazards (lat_min, lat_max, lon_min, lon_max)
CYCLONE_REGION = (-40.0, 35.0, 30.0, 120.0)
CYCLONE_CACHE_MAX_S = 12 * 3600          # a cached GDACS storm is served (labelled) for at most this long
# A storm listed by GDACS whose wind-radii geometry cannot be downloaded is NOT dropped: it is
# kept at its listed position with this CONSERVATIVE assumed 34-kt radius (labelled
# 'assumed_radius') until the geometry is available again. 300 km is at the upper end of
# typical North Indian Ocean r34 values (MODEL ASSUMPTION).
CYCLONE_ASSUMED_R34_KM = _float("VARUNA_CYCLONE_ASSUMED_R34_KM", 300.0)

CACHE_DIR = os.environ.get("VARUNA_CACHE_DIR") or os.path.join(_BACKEND, "data", "cache")
os.makedirs(CACHE_DIR, exist_ok=True)

# ---------------------------------------------------------------
# Voyage cost model (MODEL ESTIMATES, not market quotes)
# ---------------------------------------------------------------
FUEL_PRICE_USD_PER_T = {   # indicative bunker prices; override per fuel type
    "hfo": _float("VARUNA_PRICE_HFO", 620),        # VLSFO is costed here (CO2 factor of HFO, see CII notes)
    "mgo": _float("VARUNA_PRICE_MGO", 780),
    "lng": _float("VARUNA_PRICE_LNG", 650),
}
FUEL_PRICE_USD_PER_T_DEFAULT = FUEL_PRICE_USD_PER_T["hfo"]

# ---------------------------------------------------------------
# Speed model (MODEL ASSUMPTIONS; see services/voyage_model.py)
# ---------------------------------------------------------------
# When forecast sea state exceeds the vessel's operating limit, the master is assumed to
# reduce speed voluntarily to this fraction of the ordered speed.
HEAVY_WEATHER_SPEED_FACTOR = _float("VARUNA_HEAVY_WEATHER_SPEED_FACTOR", 0.75)
MIN_SOG_KN = 2.0                      # floor on speed over ground (strong adverse current)

# ---------------------------------------------------------------
# Draft / under-keel clearance (MODEL ASSUMPTIONS)
# ---------------------------------------------------------------
UKC_OPEN_SEA_FRACTION = _float("VARUNA_UKC_FRACTION", 0.20)   # >= 20 % of draft in open water (swell/squat allowance)
UKC_MIN_M = _float("VARUNA_UKC_MIN_M", 2.0)
# IMO-adopted rules for the Straits of Malacca and Singapore: deep-draught vessels keep an
# under-keel clearance of at least 3.5 m during the passage.
UKC_MALACCA_SINGAPORE_M = 3.5
# Port berths / approaches: many port authorities require ~10 % of draft (rules vary by port;
# always verify locally). Compared against the indicative registry depth only.
UKC_PORT_FRACTION = _float("VARUNA_UKC_PORT_FRACTION", 0.10)
NEARSHORE_UNVERIFIED_KM = 10.0        # gridded bathymetry is not trusted this close to the coast

# ---------------------------------------------------------------
# Weather operating limits (MODEL ASSUMPTIONS)
# ---------------------------------------------------------------
# Each vessel class in data/vessel_profiles.json carries its own hs_limit_m / wind_limit_kt and
# both can be overridden per request (vessel_overrides). These defaults apply only when no
# vessel is known (e.g. graph diagnostics).
DEFAULT_HS_LIMIT_M = _float("VARUNA_DEFAULT_HS_LIMIT_M", 5.0)
DEFAULT_WIND_LIMIT_KT = _float("VARUNA_DEFAULT_WIND_LIMIT_KT", 40.0)
GUST_FACTOR = 1.3                     # typical gust / mean-wind ratio over open sea (assumption)

# ---------------------------------------------------------------
# Dynamic rerouting thresholds
# ---------------------------------------------------------------
REROUTE_SEVERE_RISK = 60.0       # cyclone risk (0-100) on a future segment that makes a route unacceptable
HAZARD_DETECT_RISK = 25.0        # cyclone risk that counts as a detected hazard (advisory)
REROUTE_MIN_EXPOSURE_CUT = 0.5   # alternative must cut hazard exposure by >= 50 %
REROUTE_MAX_ETA_INCREASE = 0.35  # ...and add no more than 35 % to the remaining ETA
MILD_REROUTE_MAX_ETA_INCREASE = 0.05  # for mild hazards only near-free detours are taken
# Weather-only hazards (no cyclone): an alternative must cut the hours sailed at or above the
# vessel's sea-state limits by this fraction, within WEATHER_REROUTE_MAX_ETA_INCREASE.
WEATHER_REROUTE_MIN_CUT = 0.5
WEATHER_REROUTE_MAX_ETA_INCREASE = 0.10
# Anti-oscillation: a re-planned track within this distance (Hausdorff, km) of the current
# remaining track is "the same route" and never triggers a reroute.
REROUTE_SAME_TRACK_KM = 25.0

# ---------------------------------------------------------------
# Recommended-route selection (POLICY WEIGHTS, not physical constants)
#   J = W_TIME * (T/Tmin - 1) * 100  +  W_COST * (C/Cmin - 1) * 100  +  W_RISK * (R - Rmin)
#       + W_CYCLONE * (E - Emin)
#   T = ETA (h), C = voyage cost (USD), R = route risk score (0-100),
#   E = cyclone exposure (risk-hours). Lowest J wins among feasible candidates.
# With these weights 1 risk point is traded against ~1.3 % extra time. Severe cyclone exposure
# (max risk >= REROUTE_SEVERE_RISK) is a hard constraint, not a weight.
# ---------------------------------------------------------------
SCORE_W_TIME = _float("VARUNA_SCORE_W_TIME", 0.30)
SCORE_W_COST = _float("VARUNA_SCORE_W_COST", 0.30)
SCORE_W_RISK = _float("VARUNA_SCORE_W_RISK", 0.40)
SCORE_W_CYCLONE = _float("VARUNA_SCORE_W_CYCLONE", 0.25)

# ---------------------------------------------------------------
# Map tiles (served to the browser via /api/config/map)
#   esri      Esri World Dark Gray Canvas, keyless (attribution required; check Esri terms for your use)
#   osm       OpenStreetMap standard tiles (light use only, tile usage policy applies)
#   maptiler  MapTiler (needs MAPTILER_API_KEY; tiles are proxied by the backend so the key stays secret)
#   offline   no tiles: Natural Earth 1:50m coastline from /api/land
# The frontend falls back to the offline coastline automatically if tiles fail to load.
# ---------------------------------------------------------------
MAP_TILE_PROVIDER = os.environ.get("VARUNA_MAP_TILE_PROVIDER", "esri").strip().lower()
MAPTILER_API_KEY = os.environ.get("MAPTILER_API_KEY", "").strip() or None
MAPTILER_STYLE = os.environ.get("VARUNA_MAPTILER_STYLE", "dataviz-dark").strip()


def validate():
    """Configuration issues (errors / warnings / info) with actionable messages. Logged at start-up."""
    out = list(ISSUES)
    if MAP_TILE_PROVIDER not in ("esri", "osm", "maptiler", "offline"):
        out.append({"level": "error", "key": "VARUNA_MAP_TILE_PROVIDER",
                    "message": f"unknown map provider {MAP_TILE_PROVIDER!r}; use esri | osm | maptiler | offline (falling back to esri)"})
    if MAP_TILE_PROVIDER == "maptiler" and not MAPTILER_API_KEY:
        out.append({"level": "error", "key": "MAPTILER_API_KEY",
                    "message": "VARUNA_MAP_TILE_PROVIDER=maptiler but MAPTILER_API_KEY is not set: create a key at "
                               "https://cloud.maptiler.com/account/keys/ and put it in .env (falling back to esri)"})
    if OPEN_METEO_API_KEY and (len(OPEN_METEO_API_KEY) < 8 or " " in OPEN_METEO_API_KEY):
        out.append({"level": "warning", "key": "OPEN_METEO_API_KEY", "message": "looks malformed (too short or contains spaces)"})
    if not OPEN_METEO_API_KEY:
        out.append({"level": "info", "key": "OPEN_METEO_API_KEY",
                    "message": "not set: using the free Open-Meteo tier (no key required; non-commercial use, 10,000 calls/day)"})
    if FORECAST_TTL_S > FORECAST_STALE_MAX_S:
        out.append({"level": "warning", "key": "VARUNA_FORECAST_TTL_S", "message": "TTL is longer than the stale-cache limit"})
    for k, v in (("VARUNA_OM_BUDGET_PER_MIN", OM_BUDGET_PER_MIN), ("VARUNA_OM_BUDGET_PER_DAY", OM_BUDGET_PER_DAY)):
        if v <= 0:
            out.append({"level": "error", "key": k, "message": "must be > 0"})
    if OM_BUDGET_PER_MIN > 600 and not OPEN_METEO_API_KEY:
        out.append({"level": "warning", "key": "VARUNA_OM_BUDGET_PER_MIN", "message": "above the free-tier limit (600/min): expect HTTP 429"})
    for k in ("SCORE_W_TIME", "SCORE_W_COST", "SCORE_W_RISK", "SCORE_W_CYCLONE"):
        if globals()[k] < 0:
            out.append({"level": "error", "key": "VARUNA_" + k, "message": "score weights must be >= 0"})
    if ENABLE_ADMIN_API and not ADMIN_TOKEN:
        out.append({"level": "error", "key": "VARUNA_ADMIN_TOKEN",
                    "message": "VARUNA_ENABLE_ADMIN_API=true but no VARUNA_ADMIN_TOKEN is set: admin endpoints stay disabled"})
    if ADMIN_TOKEN and len(ADMIN_TOKEN) < 16:
        out.append({"level": "warning", "key": "VARUNA_ADMIN_TOKEN", "message": "admin token is short (< 16 characters)"})
    if "*" in CORS_ORIGINS:
        out.append({"level": "warning", "key": "VARUNA_CORS_ORIGINS", "message": "'*' allows any website to call this API"})
    if not os.path.isfile(LAND_MASK_PATH):
        out.append({"level": "error", "key": "VARUNA_LAND_MASK_PATH",
                    "message": "coastline dataset not found: route calculation is disabled (HTTP 503)"})
    if not os.access(CACHE_DIR, os.W_OK):
        out.append({"level": "warning", "key": None, "message": f"cache directory {CACHE_DIR} is not writable: no disk cache"})
    return out   # R already contains cyclone risk; E adds duration
