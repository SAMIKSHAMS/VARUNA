"""
Marine weather from Open-Meteo, read at the time the vessel reaches each point.

Providers (verified 2026-10-11 by direct requests; docs: https://open-meteo.com/en/docs/marine-weather-api,
https://open-meteo.com/en/docs):
  Marine API   wave_height, wave_direction, wave_period, swell_wave_height / direction / period,
               wind_wave_height, ocean_current_velocity, ocean_current_direction (hourly).
               Data run 240 h from 00:00 UTC of the current day (~9-10 days ahead).
  Forecast API wind_speed_10m, wind_direction_10m, wind_gusts_10m, precipitation, visibility,
               pressure_msl (hourly; 10 days requested, 16 available).
Both are model output (analysis + forecast), not observations. 9 and 6 variables per request
keep each location at one counted API call (Open-Meteo counts > 10 variables as more).

Response validation: every series is checked before use - 'hourly.time' present and hourly, every
variable array as long as 'time', values numeric or null, units as requested (knots, m, s, mm, m,
hPa; km/h, m/s, mph and ft are converted, anything else is dropped). Problems are counted and
exposed in the status (schema), never silently patched.

Design
- One hourly series per 0.25 deg cell (marine + wind) serves every use: route forecasts at
  waypoint ETAs, routing-graph edge costs, the map-click "now" value and the 24 h outlook.
- Calls go through services.net with a shared budget below the free-tier limits (each location
  of a multi-location request counts as one call). The start-up "prefetch every graph node"
  burst that triggered HTTP 429 has been removed.
- Series are cached in memory and on disk for FORECAST_TTL_S (default 3 h). If a refresh fails,
  the older series is still served for up to FORECAST_STALE_MAX_S and labelled cached_forecast.
  Beyond FORECAST_STALE_MAX_S the values are WITHHELD and the point is labelled stale_expired
  (the series is kept only so the age can be reported).
- No invented values: a field the provider does not cover (e.g. near-shore marine cells) is
  None; a time past the end of the series is None and the point is labelled beyond_horizon;
  no series at all -> unavailable. Current conditions are never substituted for a future time.
  Downstream models treat None explicitly (calm-water performance, 'unknown' risk).
- DEMO_MODE=true: no external calls; a deterministic field labelled 'demo' is used instead.

Point record
  wind_speed_kt, wind_direction_deg, wave_height_m, wave_direction_deg, current_speed_kt,
  current_direction_deg   float or None
  source           forecast | forecast_partial | cached_forecast | stale_expired | beyond_horizon |
                   unavailable | demo
  data_class       live_model | cached_model | stale | synthetic | none  (provenance class for the UI;
                   'live_model' = current provider model output, never an observation)
  fields_available list of the fields with data
  forecast_valid_time_utc   the forecast hour used (the hour nearest the ETA)
  retrieved_at_utc, data_age_s, marine_horizon_end_utc, wind_horizon_end_utc
"""
import math
import os
import pickle
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from services import config, net

MARINE_API_URL = config.MARINE_API_URL
WEATHER_API_URL = config.WEATHER_API_URL
MARINE_SOURCE = "open_meteo_marine"
FORECAST_SOURCE = "open_meteo_forecast"
FC_DISK_CACHE = os.path.join(config.CACHE_DIR, "forecast_cache_v3.pkl")

CHUNK_SIZE = 50              # locations per request
REQUEST_TIMEOUT_S = config.WEATHER_TIMEOUT_S   # 50 locations x 240-384 hourly values take a few seconds
DATA_CLASS = {"forecast": "live_model", "forecast_partial": "live_model", "cached_forecast": "cached_model",
              "stale_expired": "stale", "demo": "synthetic", "beyond_horizon": "none", "unavailable": "none"}
MARINE_FORECAST_DAYS = 10    # the marine model ends ~240 h after 00:00 UTC today
WIND_FORECAST_DAYS = 10      # wind is available for 16 days but marine data stop at ~10 anyway

# Core fields drive the models (speed loss, currents, safety, routing) and the provenance label.
CORE_FIELDS = (
    ("wave_height_m", "marine", "wave_height"),
    ("wave_direction_deg", "marine", "wave_direction"),
    ("current_speed_kt", "marine", "ocean_current_velocity"),
    ("current_direction_deg", "marine", "ocean_current_direction"),
    ("wind_speed_kt", "wind", "wind_speed_10m"),
    ("wind_direction_deg", "wind", "wind_direction_10m"),
)
# Extra fields: gusts and visibility feed the safety score; the rest are shown to the user.
EXTRA_FIELDS = (
    ("wave_period_s", "marine", "wave_period"),
    ("swell_wave_height_m", "marine", "swell_wave_height"),
    ("swell_wave_direction_deg", "marine", "swell_wave_direction"),
    ("swell_wave_period_s", "marine", "swell_wave_period"),
    ("wind_wave_height_m", "marine", "wind_wave_height"),
    ("wind_gusts_kt", "wind", "wind_gusts_10m"),
    ("precipitation_mm", "wind", "precipitation"),
    ("visibility_m", "wind", "visibility"),
    ("pressure_hpa", "wind", "pressure_msl"),
)
FIELDS = CORE_FIELDS + EXTRA_FIELDS
FIELD_NAMES = tuple(f for f, _, _ in CORE_FIELDS)
EXTRA_NAMES = tuple(f for f, _, _ in EXTRA_FIELDS)
MARINE_VARS = ",".join(v for _, src, v in FIELDS if src == "marine")
WIND_VARS = ",".join(v for _, src, v in FIELDS if src == "wind")

# unit Open-Meteo must return for each variable (requested with wind_speed_unit=kn)
EXPECTED_UNITS = {"wave_height": "m", "wave_period": "s", "swell_wave_height": "m", "swell_wave_period": "s",
                  "wind_wave_height": "m", "ocean_current_velocity": "kn", "wind_speed_10m": "kn",
                  "wind_gusts_10m": "kn", "precipitation": "mm", "visibility": "m", "pressure_msl": "hPa"}
UNIT_CONVERSIONS = {("km/h", "kn"): 1 / 1.852, ("m/s", "kn"): 1.943844, ("mp/h", "kn"): 0.868976,
                    ("mph", "kn"): 0.868976, ("ft", "m"): 0.3048}

BUDGET = net.RateBudget("open_meteo", config.OM_BUDGET_PER_MIN, config.OM_BUDGET_PER_HOUR, config.OM_BUDGET_PER_DAY)

_cache = {}                  # key -> {"fetched": epoch|0, "attempted": epoch, "marine": series, "wind": series}
_cache_lock = threading.Lock()
_fetch_lock = threading.Lock()
_executor = ThreadPoolExecutor(max_workers=4)
_last = {"time": None, "error": None, "requested_cells": 0, "fetched_cells": 0, "failed_cells": 0}
_schema = {"issues": 0, "dropped_variables": 0, "recent": []}


def _schema_issue(msg):
    _schema["issues"] += 1
    _schema["recent"] = (_schema["recent"] + [msg])[-10:]


def cell_key(lat: float, lon: float) -> tuple:
    s = config.WEATHER_CELL_DEG
    return (round(round(lat / s) * s, 3), round(round(lon / s) * s, 3))


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat() if epoch else None


# ----------------------------------------------------------------- demo field (DEMO_MODE only)

def demo_weather(lat: float, lon: float, eta: str = "N/A") -> dict:
    """Deterministic controlled field for DEMO_MODE. Always labelled 'demo', never used as a fallback."""
    return {
        "lat": round(lat, 4), "lon": round(lon, 4), "eta": eta,
        "wind_speed_kt": round(10.0 + abs(math.cos(lon * 0.1)) * 12.0, 2), "wind_direction_deg": 225.0,
        "wave_height_m": round(1.5 + abs(math.sin(lat * 0.1)) * 1.8, 2), "wave_direction_deg": 225.0,
        "current_speed_kt": round(0.5 + abs(math.sin(lon * 0.15)) * 1.2, 2), "current_direction_deg": 90.0,
        "source": "demo", "data_class": "synthetic", "fields_available": list(FIELD_NAMES),
        **{f: None for f in EXTRA_NAMES}, "extra_fields_available": [],
    }


# ----------------------------------------------------------------- fetching

def _parse_series(item):
    """
    Validated (t0_epoch, hourly dict, {var: last_valid_index}) or None. Variables with a wrong
    length, unknown unit or non-numeric content are dropped or nulled (and counted), never guessed.
    """
    if not isinstance(item, dict):
        _schema_issue("location entry is not an object")
        return None
    hourly = item.get("hourly")
    units = item.get("hourly_units") or {}
    if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list) or not hourly["time"]:
        _schema_issue("missing hourly.time")
        return None
    times = hourly["time"]
    try:
        t0 = datetime.fromisoformat(times[0]).replace(tzinfo=timezone.utc).timestamp()
        t1 = datetime.fromisoformat(times[1]).replace(tzinfo=timezone.utc).timestamp() if len(times) > 1 else t0 + 3600
    except (TypeError, ValueError):
        _schema_issue("unparseable hourly.time")
        return None
    if abs(t1 - t0 - 3600) > 1:
        _schema_issue("hourly.time is not hourly")
        return None
    clean, last = {"time": times}, {}
    for var, vals in hourly.items():
        if var == "time":
            continue
        if not isinstance(vals, list) or len(vals) != len(times):
            _schema_issue(f"{var}: length mismatch")
            _schema["dropped_variables"] += 1
            continue
        factor = 1.0
        want, got = EXPECTED_UNITS.get(var), units.get(var)
        if want and got and got != want:
            factor = UNIT_CONVERSIONS.get((got, want))
            if factor is None:
                _schema_issue(f"{var}: unexpected unit {got!r} (expected {want!r})")
                _schema["dropped_variables"] += 1
                continue
        out, bad = [], 0
        for v in vals:
            if v is None:
                out.append(None)
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                out.append(v * factor)
            else:
                out.append(None)
                bad += 1
        if bad:
            _schema_issue(f"{var}: {bad} non-numeric value(s) set to null")
        idx = len(out) - 1
        while idx >= 0 and out[idx] is None:
            idx -= 1
        clean[var] = out
        last[var] = idx
    return t0, clean, last


def _request(name, url, chunk, hourly, days, max_wait_s=60.0):
    params = {"latitude": ",".join(f"{k[0]:.3f}" for k in chunk),
              "longitude": ",".join(f"{k[1]:.3f}" for k in chunk),
              "hourly": hourly, "wind_speed_unit": "kn", "forecast_days": days, "timezone": "GMT"}
    if config.OPEN_METEO_API_KEY:
        params["apikey"] = config.OPEN_METEO_API_KEY
    return net.get_json(name, url, params, timeout=REQUEST_TIMEOUT_S, retries=config.HTTP_RETRIES, budget=BUDGET, weight=len(chunk),
                        budget_wait_s=max_wait_s)


def _as_list(res, n):
    """Open-Meteo returns an object for one location and a list for several; anything else is invalid."""
    if isinstance(res, dict) and n == 1:
        return [res]
    if isinstance(res, list) and len(res) == n:
        return res
    got = type(res).__name__ + (f" of {len(res)}" if isinstance(res, list) else "")
    _schema_issue(f"expected {n} location(s), got {got}")
    return []


def _fetch(keys, max_wait_s=60.0):
    out, errors = {}, []
    for i in range(0, len(keys), CHUNK_SIZE):
        chunk = keys[i:i + CHUNK_SIZE]
        jobs = {
            "marine": _executor.submit(_request, MARINE_SOURCE, MARINE_API_URL, chunk, MARINE_VARS,
                                       MARINE_FORECAST_DAYS, max_wait_s),
            "wind": _executor.submit(_request, FORECAST_SOURCE, WEATHER_API_URL, chunk, WIND_VARS,
                                     WIND_FORECAST_DAYS, max_wait_s),
        }
        res, answered = {}, set()
        for kind, fut in jobs.items():
            try:
                res[kind] = _as_list(fut.result(), len(chunk))
                answered.add(kind)
            except Exception as e:
                res[kind] = []
                errors.append(f"{kind}: {e}")
        for j, key in enumerate(chunk):
            out[key] = {"marine": _parse_series(res["marine"][j]) if j < len(res["marine"]) else None,
                        "wind": _parse_series(res["wind"][j]) if j < len(res["wind"]) else None}
        # an answer without a single valid series is a provider failure, not a success
        for kind, name in (("marine", MARINE_SOURCE), ("wind", FORECAST_SOURCE)):
            if kind in answered and not any(out[k][kind] for k in chunk):
                net.mark_invalid(name, (_schema["recent"] or ["no valid series"])[-1])
                errors.append(f"{kind}: invalid response")
    return out, errors


def ensure_forecast(keys, max_wait_s=60.0):
    """
    Make sure every cell has a usable (fresh or stale-but-allowed) series; fetch the rest.
    max_wait_s: how long a request may wait for call budget (0 = best effort, skip if busy).
    """
    if config.DEMO_MODE or not keys:
        return
    now = time.time()
    with _cache_lock:
        need = []
        for k in dict.fromkeys(keys):
            e = _cache.get(k)
            fresh = e and all(e.get(f"{kind}_at") and now - e[f"{kind}_at"] < config.FORECAST_TTL_S
                              for kind in ("marine", "wind"))
            retry_wait = e and now - e.get("attempted", 0) < 60     # don't hammer a failing cell
            if not fresh and not retry_wait:
                need.append(k)
    if not need:
        return
    with _fetch_lock:     # one fetch wave at a time keeps the budget predictable
        fetched, errors = _fetch(need, max_wait_s)
    got = 0
    with _cache_lock:
        for k in need:
            f = fetched.get(k) or {}
            entry = dict(_cache.get(k) or {"marine": None, "wind": None}, attempted=now)
            for kind in ("marine", "wind"):          # a failed kind keeps its older series and time
                if f.get(kind):
                    entry[kind], entry[f"{kind}_at"] = f[kind], now
            times = [entry[f"{kind}_at"] for kind in ("marine", "wind") if entry.get(f"{kind}_at")]
            entry["fetched"] = min(times) if times else 0      # age of the OLDEST part
            if f.get("marine") or f.get("wind"):
                got += 1
            _cache[k] = entry
    _last.update(time=_iso(now), error="; ".join(dict.fromkeys(errors))[:400] or None,
                 requested_cells=len(need), fetched_cells=got, failed_cells=len(need) - got)
    if got:
        _save_cache()


# ----------------------------------------------------------------- sampling

def _sample(series, var, epoch):
    """(value or None, beyond_horizon, valid_epoch)."""
    if not series:
        return None, False, None
    t0, hourly, last = series
    vals = hourly.get(var) or []
    end = last.get(var, -1)
    if end < 0:
        return None, False, None
    idx = int(round((epoch - t0) / 3600.0))
    if idx > end:
        return None, True, None
    idx = max(0, idx)
    for j in (idx, idx - 1, idx + 1):          # tolerate an isolated missing hour
        if 0 <= j <= end and vals[j] is not None:
            return float(vals[j]), False, t0 + j * 3600.0
    return None, False, None


def _horizon_end(series, var):
    if not series:
        return None
    t0, _, last = series
    return t0 + last.get(var, -1) * 3600.0 if last.get(var, -1) >= 0 else None


def _point(lat, lon, epoch, label, entry, now, provider_ok=True):
    rec = {"lat": round(lat, 4), "lon": round(lon, 4), "eta": label}
    if entry is None or not (entry.get("marine") or entry.get("wind")):
        rec.update({f: None for f in FIELD_NAMES + EXTRA_NAMES})
        rec.update(source="unavailable", data_class="none", fields_available=[], extra_fields_available=[],
                   forecast_valid_time_utc=None, retrieved_at_utc=None, data_age_s=None)
        return rec
    age = now - entry["fetched"] if entry.get("fetched") else None
    if age is not None and age > config.FORECAST_STALE_MAX_S:
        # too old to be used for decisions: report the age, withhold every value
        rec.update({f: None for f in FIELD_NAMES + EXTRA_NAMES})
        rec.update(source="stale_expired", data_class="stale", fields_available=[], extra_fields_available=[],
                   forecast_valid_time_utc=None, retrieved_at_utc=_iso(entry.get("fetched")), data_age_s=round(age))
        return rec
    beyond_any, valid = False, None
    for field, src, var in FIELDS:
        v, beyond, t = _sample(entry.get(src), var, epoch)
        rec[field] = round(v, 2) if v is not None else None
        if field in FIELD_NAMES:
            beyond_any = beyond_any or beyond
            valid = valid or t
    avail = [f for f in FIELD_NAMES if rec[f] is not None]
    rec["extra_fields_available"] = [f for f in EXTRA_NAMES if rec[f] is not None]
    if beyond_any and not avail:
        source = "beyond_horizon"
    elif not avail:
        source = "unavailable"
    elif (age is not None and age > config.FORECAST_TTL_S) or not provider_ok:
        source = "cached_forecast"          # old data, or the provider is failing right now
    elif len(avail) < len(FIELD_NAMES):
        source = "beyond_horizon" if beyond_any else "forecast_partial"
    else:
        source = "forecast"
    rec.update(source=source, data_class=DATA_CLASS[source], fields_available=avail, forecast_valid_time_utc=_iso(valid),
               retrieved_at_utc=_iso(entry.get("fetched")), data_age_s=round(age) if age is not None else None,
               marine_horizon_end_utc=_iso(_horizon_end(entry.get("marine"), "wave_height")),
               wind_horizon_end_utc=_iso(_horizon_end(entry.get("wind"), "wind_speed_10m")))
    if beyond_any:
        rec["beyond_horizon"] = True
    return rec


def get_route_forecast_batch(points: list, max_wait_s: float = 60.0) -> list:
    """
    Forecast at each point's own time. Each point: dict with lat, lon, eta_epoch (UNIX s, UTC)
    and an optional eta label. Returns records in the same order (see module doc).
    """
    if not points:
        return []
    if config.DEMO_MODE:
        net.note_served(MARINE_SOURCE, "demo")
        out = []
        for i, p in enumerate(points):
            pt = demo_weather(float(p["lat"]), float(p["lon"]), p.get("eta", f"Waypoint {i + 1}"))
            pt["forecast_valid_time_utc"] = _iso(round(float(p["eta_epoch"]) / 3600.0) * 3600)
            out.append(pt)
        return out
    keys = [cell_key(float(p["lat"]), float(p["lon"])) for p in points]
    keys, offsets = _reuse_neighbours(keys)
    ensure_forecast(keys, max_wait_s)
    now = time.time()
    with _cache_lock:
        entries = [_cache.get(k) for k in keys]
    ok = all(net.status(n)["mode"] in ("LIVE", "IDLE") for n in (MARINE_SOURCE, FORECAST_SOURCE))
    out = [_point(float(p["lat"]), float(p["lon"]), float(p["eta_epoch"]), p.get("eta", f"Waypoint {i + 1}"), e, now, ok)
           for i, (p, e) in enumerate(zip(points, entries))]
    for rec, k, off in zip(out, keys, offsets):
        rec["forecast_cell"] = list(k)
        if off:
            rec["cell_reused_km"] = off
    srcs = {r["source"] for r in out}
    # 'live' only when every point with data is current provider output; any cached / stale point
    # makes the served data 'mixed' (never reported as live)
    live = srcs & {"forecast", "forecast_partial"}
    old = srcs & {"cached_forecast", "stale_expired"}
    served = "mixed" if live and old else "live" if live else "cache" if "cached_forecast" in srcs else "none"
    for name in (MARINE_SOURCE, FORECAST_SOURCE):
        net.note_served(name, served)
    return out


def _fresh(entry, now):
    return bool(entry) and all(entry.get(f"{kind}_at") and now - entry[f"{kind}_at"] < config.FORECAST_TTL_S
                               for kind in ("marine", "wind"))


def _reuse_neighbours(keys):
    """
    Call-budget saver: a cell with no fresh series uses a fresh neighbouring cell (<= 1 cell,
    0.25 deg, away) if one is cached - the same spacing as the global wave models' grids. The
    offset is reported per point (cell_reused_km). Cells without a fresh neighbour are fetched.
    """
    s = config.WEATHER_CELL_DEG
    now = time.time()
    out, offsets = [], []
    with _cache_lock:
        for k in keys:
            if _fresh(_cache.get(k), now):
                out.append(k)
                offsets.append(None)
                continue
            best = None
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    nb = (round(k[0] + di * s, 3), round(k[1] + dj * s, 3))
                    if (di or dj) and _fresh(_cache.get(nb), now):
                        d = math.hypot(di * 111.0, dj * 111.0 * math.cos(math.radians(k[0])))
                        if best is None or d < best[0]:
                            best = (d, nb)
            out.append(best[1] if best else k)
            offsets.append(round(best[0]) if best else None)
    return out, offsets


def warm_cells(keys, chunk=50, pause_s=12.0):
    """Background warm-up of forecast cells, throttled well inside the call budget."""
    keys = list(dict.fromkeys(keys))
    for i in range(0, len(keys), chunk):
        try:
            ensure_forecast(keys[i:i + chunk])
        except Exception:
            pass
        time.sleep(pause_s)


def get_route_weather_batch(points: list) -> list:
    """Weather for the current hour at each point (same forecast series, valid time = now)."""
    now = time.time()
    return get_route_forecast_batch([dict(p, eta_epoch=now) for p in points])


def get_waypoint_weather(lat, lon, eta="now"):
    return get_route_forecast_batch([{"lat": lat, "lon": lon, "eta_epoch": time.time(), "eta": eta}])[0]


def get_point_outlook(lat: float, lon: float, hours: int = 24) -> dict:
    """Max waves / wind expected at a position over the next `hours` (3-hourly samples)."""
    now = time.time()
    samples = get_route_forecast_batch([{"lat": lat, "lon": lon, "eta_epoch": now + h * 3600, "eta": f"+{h}h"}
                                        for h in range(0, hours + 1, 3)])
    waves = [s["wave_height_m"] for s in samples if s["wave_height_m"] is not None]
    winds = [s["wind_speed_kt"] for s in samples if s["wind_speed_kt"] is not None]
    if not waves and not winds:
        return {"hours": hours, "available": False, "source": samples[0]["source"] if samples else "unavailable"}
    return {"hours": hours, "available": True,
            "max_wave_m": round(max(waves), 2) if waves else None,
            "max_wind_kt": round(max(winds), 1) if winds else None,
            "source": samples[0]["source"]}


def summarize(points: list) -> dict:
    """Coverage of a list of weather records: counts by source, horizon and data age."""
    by = {}
    for p in points:
        by[p.get("source", "unavailable")] = by.get(p.get("source", "unavailable"), 0) + 1
    ages = [p["data_age_s"] for p in points if p.get("data_age_s") is not None]
    horizons = [p["marine_horizon_end_utc"] for p in points if p.get("marine_horizon_end_utc")]
    retrieved = [p["retrieved_at_utc"] for p in points if p.get("retrieved_at_utc")]
    n = len(points)
    with_data = sum(1 for p in points if p.get("fields_available"))
    return {
        "points": n, "by_source": by,
        "points_with_data": with_data,
        "coverage_fraction": round(with_data / n, 3) if n else 0.0,
        "beyond_horizon_points": sum(1 for p in points if p.get("beyond_horizon")),
        "unavailable_points": by.get("unavailable", 0),
        "stale_expired_points": by.get("stale_expired", 0),
        "synthetic_points": by.get("demo", 0),
        "oldest_data_age_s": max(ages) if ages else None,
        "retrieved_at_utc": min(retrieved) if retrieved else None,
        "marine_horizon_end_utc": min(horizons) if horizons else None,
    }


# ----------------------------------------------------------------- disk cache

_save_lock = threading.Lock()
_last_save = [0.0]


def _save_cache():
    """Persist series so a restart during an outage still has recent data."""
    if time.time() - _last_save[0] < 60:
        return
    _last_save[0] = time.time()

    def _write():
        with _save_lock:
            with _cache_lock:
                snap = {k: v for k, v in _cache.items() if v.get("fetched")}
            tmp = FC_DISK_CACHE + ".tmp"
            try:
                with open(tmp, "wb") as f:
                    pickle.dump(snap, f, protocol=pickle.HIGHEST_PROTOCOL)
                os.replace(tmp, FC_DISK_CACHE)
            except OSError:
                pass

    threading.Thread(target=_write, daemon=True).start()


def _load_cache():
    try:
        with open(FC_DISK_CACHE, "rb") as f:
            snap = pickle.load(f)
    except (OSError, pickle.UnpicklingError, EOFError, AttributeError):
        return 0
    now = time.time()
    n = 0
    for k, v in snap.items():
        if isinstance(v, dict) and v.get("fetched") and now - v["fetched"] < config.FORECAST_STALE_MAX_S:
            _cache[k] = dict(v, attempted=0)
            n += 1
    return n


def clear_cache():
    """Drop the in-memory cache (tests)."""
    with _cache_lock:
        _cache.clear()


# ----------------------------------------------------------------- status

def get_weather_status() -> dict:
    marine = net.status(MARINE_SOURCE, demo=config.DEMO_MODE, max_fresh_s=config.FORECAST_STALE_MAX_S)
    wind = net.status(FORECAST_SOURCE, demo=config.DEMO_MODE, max_fresh_s=config.FORECAST_STALE_MAX_S)
    modes = {marine["mode"], wind["mode"]}
    if config.DEMO_MODE:
        mode = "DEMO"
    elif modes <= {"LIVE"}:
        mode = "LIVE"
    elif modes <= {"IDLE"}:
        # no request made by this process yet: data (if any) come from the disk cache
        mode = "CACHED" if any(_fresh(v, time.time()) for v in list(_cache.values())) else "IDLE"
    elif "RATE_LIMITED" in modes:
        mode = "RATE_LIMITED"
    elif modes <= {"OFFLINE", "IDLE"} and not any(v.get("fetched") for v in _cache.values()):
        mode = "OFFLINE"
    else:
        mode = "DEGRADED"
    with _cache_lock:
        cells = len(_cache)
        fresh = sum(1 for v in _cache.values() if v.get("fetched") and time.time() - v["fetched"] < config.FORECAST_TTL_S)
    return {
        "mode": mode,
        "provider": "Open-Meteo Marine API + Forecast API (model data, hourly, read at each waypoint ETA)",
        "key_configured": bool(config.OPEN_METEO_API_KEY),
        "sources": {"marine": marine, "wind": wind},
        "last_fetch": dict(_last),
        "cache": {"cells": cells, "fresh_cells": fresh, "cell_size_deg": config.WEATHER_CELL_DEG,
                  "ttl_s": config.FORECAST_TTL_S, "stale_max_s": config.FORECAST_STALE_MAX_S},
        "budget": BUDGET.usage(),
        "schema": dict(_schema),
        "variables": {"marine": MARINE_VARS.split(","), "forecast": WIND_VARS.split(",")},
        "forecast_horizon": "marine ~240 h from 00:00 UTC today; wind 10 days requested",
        "fallback": "none: missing data is reported as unavailable (DEMO_MODE uses a labelled demo field)",
    }


_load_cache()
