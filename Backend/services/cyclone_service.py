"""
Tropical-cyclone hazard input, separate from generic weather.

Sources, in order of preference:
  1. LIVE      GDACS tropical-cyclone feed (UN/EC), filtered to the Indian Ocean.
               Track + wind radii come from GDACS forecast wind-buffer polygons
               (60 / 90 / 120 km/h ~ 34 / 50 / 64 kt) at each forecast time.
  2. CACHE     last successful GDACS result (memory + disk, up to 12 h old).
  3. DEMO      scenario cyclones from data/demo_cyclones.json - only in DEMO_MODE (never as a
               fallback for a live-feed outage; an outage is reported as OFFLINE instead).
  +  CONTROLLED operator-injected scenarios (DEMO_CYCLONE_MODE), always labelled.

Partial provider failures: when the event list loads but the geometry of one storm cannot be
read, that storm is NOT dropped. Its last cached geometry is reused (data_quality
'cached_geometry', source 'cached_gdacs') or, without one, it is kept at its listed position
with a conservative assumed 34-kt radius (data_quality 'assumed_radius'). hazard_status()
reports the refresh as incomplete and lists the affected events.

Each cyclone carries a time-stamped track (centre + r34/r50/r64 radii). Risk at a
position and time uses the forecast position at that time and the mariner's
1-2-3 rule: stay clear of the 34-kt wind field plus 100/200/300 NM at 24/48/72 h
lead time (forecast-track uncertainty).
"""
import json
import math
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from services import config, net

SOURCE = "gdacs_cyclones"
LIVE_TTL_S = 20 * 60
RETRY_AFTER_FAILURE_S = 60
CACHE_MAX_S = config.CYCLONE_CACHE_MAX_S
DISK_CACHE = os.path.join(config.CACHE_DIR, "cyclones_live.json")
DEMO_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "demo_cyclones.json")
NM = 1.852

_lock = threading.Lock()
_live = {"checked_at": 0.0, "fetched_at": 0.0, "cyclones": [], "error": None}
_controlled = []


# ------------------------------------------------------------------ geometry helpers

def _hav_km(lat1, lon1, lat2, lon2):
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(min(1.0, a)))


def _destination(lat, lon, bearing_deg, dist_km):
    R = 6371.0
    b = math.radians(bearing_deg)
    p1, l1 = math.radians(lat), math.radians(lon)
    d = dist_km / R
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def _bearing(lat1, lon1, lat2, lon2):
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(math.radians(lat2))
    x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2))
         - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(dlon))
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def _poly_equiv_radius_km(coords):
    """Equivalent-circle radius and centroid of a lon/lat ring (local equirectangular projection)."""
    lat0 = sum(c[1] for c in coords) / len(coords)
    kx = 111.32 * math.cos(math.radians(lat0))
    ky = 110.57
    xs = [c[0] * kx for c in coords]
    ys = [c[1] * ky for c in coords]
    area = cx = cy = 0.0
    for i in range(len(xs) - 1):
        cross = xs[i] * ys[i + 1] - xs[i + 1] * ys[i]
        area += cross
        cx += (xs[i] + xs[i + 1]) * cross
        cy += (ys[i] + ys[i + 1]) * cross
    area *= 0.5
    if abs(area) < 1e-9:
        return 0.0, lat0, sum(c[0] for c in coords) / len(coords)
    cx /= (6 * area)
    cy /= (6 * area)
    return math.sqrt(abs(area) / math.pi), cy / ky, cx / kx


# ------------------------------------------------------------------ cyclone model

def _category(max_wind_kt):
    if max_wind_kt >= 64:
        return "Very Severe / Hurricane-force"
    if max_wind_kt >= 48:
        return "Severe Cyclonic Storm"
    if max_wind_kt >= 34:
        return "Cyclonic Storm"
    return "Depression"


def make_track(lat, lon, heading_deg, speed_kn, start_epoch, hours, r34_km, r50_km, r64_km, max_wind_kt, step_h=6):
    track = []
    for h in range(0, hours + 1, step_h):
        plat, plon = _destination(lat, lon, heading_deg, speed_kn * NM * h)
        track.append({"t": start_epoch + h * 3600.0, "lat": round(plat, 3), "lon": round(plon, 3),
                      "r34_km": r34_km, "r50_km": r50_km, "r64_km": r64_km, "max_wind_kt": max_wind_kt})
    return track


def position_at(cyc, t):
    """Interpolated centre / radii at time t (extrapolated up to 24 h past the last fix)."""
    tr = cyc["track"]
    if t <= tr[0]["t"]:
        return dict(tr[0])
    for a, b in zip(tr, tr[1:]):
        if a["t"] <= t <= b["t"]:
            f = (t - a["t"]) / max(1.0, b["t"] - a["t"])
            return {k: (a[k] + f * (b[k] - a[k]) if isinstance(a[k], (int, float)) else a[k]) for k in a} | {"t": t}
    last = tr[-1]
    if len(tr) >= 2:
        prev = tr[-2]
        dt_h = (last["t"] - prev["t"]) / 3600.0
        if dt_h > 0:
            spd = _hav_km(prev["lat"], prev["lon"], last["lat"], last["lon"]) / dt_h
            hdg = _bearing(prev["lat"], prev["lon"], last["lat"], last["lon"])
            extra_h = min(24.0, (t - last["t"]) / 3600.0)
            plat, plon = _destination(last["lat"], last["lon"], hdg, spd * extra_h)
            return dict(last, t=t, lat=plat, lon=plon)
    return dict(last, t=t)


def avoidance_buffer_km(lead_h):
    """1-2-3 rule: 100 / 200 / 300 NM added to the 34-kt radius at 24 / 48 / 72 h lead time."""
    lead_h = max(0.0, lead_h)
    nm = 50.0 + 50.0 * min(lead_h, 72.0) / 24.0 if lead_h < 24 else 100.0 * min(lead_h, 72.0) / 24.0
    return nm * NM


def risk_at(cyc, lat, lon, t, ref_epoch=None):
    """
    (risk 0-100, zone, distance_km) for one cyclone at a position and time.
    Forecast lead time is counted from the latest of the observation and the
    reference time (the voyage clock): during a voyage new advisories keep
    arriving, so uncertainty shrinks as the vessel approaches the storm.
    """
    pos = position_at(cyc, t)
    d = _hav_km(lat, lon, pos["lat"], pos["lon"])
    lead_h = (t - max(cyc["observed_epoch"], ref_epoch or 0.0)) / 3600.0
    r34, r50, r64 = pos["r34_km"] or 0.0, pos["r50_km"] or 0.0, pos["r64_km"] or 0.0
    # Wind-buffer polygons can be missing at early fixes: imply a minimum core from intensity
    if pos["max_wind_kt"] >= 64:
        r64 = max(r64, 30.0)
    if pos["max_wind_kt"] >= 50:
        r50 = max(r50, r64 + 20.0, 50.0)
    r34 = max(r34, r50 + 20.0, 60.0) if pos["max_wind_kt"] >= 34 else r34
    buffer = avoidance_buffer_km(lead_h)
    if r64 and d <= r64:
        risk, zone = 100.0, "core (>=64 kt)"
    elif r50 and d <= r50:
        risk, zone = 88.0, "storm (>=50 kt)"
    elif d <= r34:
        risk, zone = 72.0, "gale (>=34 kt)"
    elif d <= r34 + buffer:
        frac = (d - r34) / buffer
        risk, zone = 60.0 - 45.0 * frac, "1-2-3 avoidance area"
    else:
        risk, zone = 0.0, "clear"
    intensity = 1.0 if pos["max_wind_kt"] >= 64 else 0.85 if pos["max_wind_kt"] >= 34 else 0.5
    return round(risk * intensity * cyc.get("probability", 1.0), 1), zone, round(d, 1)


def max_risk_at(cyclones, lat, lon, t, ref_epoch=None):
    """Highest risk over all cyclones: (risk, zone, distance_km, cyclone) or (0, 'clear', None, None)."""
    best_r, best_zone, best_c = 0.0, "clear", None
    nearest_d, nearest_c = None, None
    for c in cyclones:
        r, zone, d = risk_at(c, lat, lon, t, ref_epoch)
        if nearest_d is None or d < nearest_d:
            nearest_d, nearest_c = d, c
        if r > best_r:
            best_r, best_zone, best_c = r, zone, c
    return best_r, best_zone, nearest_d, best_c or nearest_c


def wind_model_kt(cyc, lat, lon, t):
    """Modified Rankine vortex fitted to max wind and the 34-kt radius."""
    pos = position_at(cyc, t)
    d = max(1.0, _hav_km(lat, lon, pos["lat"], pos["lon"]))
    vmax = pos["max_wind_kt"]
    rmw = 40.0
    r34 = max(rmw + 10.0, pos["r34_km"] or rmw + 10.0)
    if vmax <= 34:
        return vmax * min(1.0, d / rmw) if d < rmw else vmax * (rmw / d) ** 0.5
    b = math.log(vmax / 34.0) / math.log(r34 / rmw)
    return vmax * (d / rmw) if d < rmw else vmax * (rmw / d) ** b


def public_view(cyc, now=None):
    """JSON-safe description for the API / map (track every 6 h with ISO times)."""
    now = now or time.time()
    pos = position_at(cyc, now)
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
    return {
        "id": cyc["id"], "name": cyc["name"], "source": cyc["source"], "category": _category(pos["max_wind_kt"]),
        "max_wind_kt": round(pos["max_wind_kt"], 1), "observed_utc": cyc["observed_utc"],
        "intensity_class": pos.get("intensity_class") or _category(pos["max_wind_kt"]),
        "current_category": cyc.get("current_category"),
        "lifetime_peak_wind_kt": cyc.get("lifetime_peak_wind_kt"),
        "intensity_note": cyc.get("intensity_note"),
        "data_provider": cyc.get("data_provider"),
        "data_quality": cyc.get("data_quality", "complete"),
        "data_note": cyc.get("data_note"),
        "position_time_utc": iso(now),
        "current": {"lat": round(pos["lat"], 3), "lon": round(pos["lon"], 3),
                    "r34_km": round(pos["r34_km"] or 0), "r50_km": round(pos["r50_km"] or 0), "r64_km": round(pos["r64_km"] or 0)},
        "movement": cyc.get("movement"),
        "track": [{"time_utc": iso(p["t"]), "lat": p["lat"], "lon": p["lon"], "is_forecast": p["t"] > cyc["observed_epoch"],
                   "max_wind_kt": round(p["max_wind_kt"], 1), "intensity_class": p.get("intensity_class"),
                   "r34_km": round(p["r34_km"] or 0), "r50_km": round(p["r50_km"] or 0), "r64_km": round(p["r64_km"] or 0)}
                  for p in cyc["track"]],
        "history": [{"time_utc": iso(h["t"]), "lat": h["lat"], "lon": h["lon"]} for h in cyc.get("history", [])],
        "uncertainty_cone": cyc.get("uncertainty_cone") or [],
        "alert_level": cyc.get("alert_level"),
    }


# ------------------------------------------------------------------ GDACS parsing

def _label_time(label, ref):
    """'11/10 15:00' or '11/10 15:00 UTC' -> epoch, choosing the year closest to the event date `ref`."""
    parts = label.replace(" UTC", "").split(" ")
    if len(parts) != 2 or "/" not in parts[0] or ":" not in parts[1]:
        return None
    try:
        day, month = (int(x) for x in parts[0].split("/"))
        hh, mm = (int(x) for x in parts[1].split(":"))
        cands = [datetime(y, month, day, hh, mm, tzinfo=timezone.utc) for y in (ref.year - 1, ref.year, ref.year + 1)]
    except ValueError:
        return None
    return min(cands, key=lambda d: abs((d - ref).total_seconds())).timestamp()


# GDACS wind-buffer polygons are drawn for 60 / 90 / 120 km/h (~34 / 50 / 64 kt) winds
_RADII_CLASS = {"Poly_Green": "r34_km", "Poly_Orange": "r50_km", "Poly_Red": "r64_km"}
_MIN_RADIUS_KM = 5.0


def _intensity_from_radii(r34, r50, r64, peak_kt):
    """
    GDACS gives the storm's LIFETIME PEAK wind only, not the wind at each fix. The intensity class
    at a fix is known from which wind radii exist; the value used inside a class is an estimate:
      r64 present -> >=64 kt   (64 + half the gap to the lifetime peak)
      r50 present -> 50-63 kt  (57)      r34 present -> 34-49 kt (42)      none -> <34 kt (30)
    """
    if r64 >= _MIN_RADIUS_KM:
        return ">=64 kt", round(64.0 + 0.5 * max(0.0, peak_kt - 64.0), 1)
    if r50 >= _MIN_RADIUS_KM:
        return "50-63 kt", 57.0
    if r34 >= _MIN_RADIUS_KM:
        return "34-49 kt", 42.0
    return "<34 kt", 30.0


def parse_gdacs_geometry(geo: dict, event_props: dict) -> dict:
    """
    Build a cyclone from a GDACS getgeometry FeatureCollection:
      featuretype WindRadii  ('DD/MM HH:MM')      current + forecast fixes with 34/50/64-kt radii
      featuretype PointRadii ('DD/MM HH:MM UTC')  observed past positions (history, no radii)
    """
    try:
        ref = datetime.fromisoformat(str(event_props.get("todate"))).replace(tzinfo=timezone.utc)
    except ValueError:
        ref = datetime.now(timezone.utc)
    if not isinstance(geo, dict) or not isinstance(geo.get("features"), list):
        raise ValueError("GDACS geometry is not a FeatureCollection")
    fixes, history, cone = {}, {}, []
    for f in geo["features"]:
        if not isinstance(f, dict):
            continue
        g = f.get("geometry") or {}
        p = f.get("properties") or {}
        if str(p.get("Class")) == "Poly_Cones":           # official forecast-track uncertainty cone
            polys = [g.get("coordinates")] if g.get("type") == "Polygon" else (g.get("coordinates") or []) \
                if g.get("type") == "MultiPolygon" else []
            for poly in polys:
                if poly and isinstance(poly[0], list) and len(poly[0]) >= 4:
                    ring = poly[0]
                    step = max(1, len(ring) // 150)
                    cone.append([[round(c[1], 3), round(c[0], 3)] for c in ring[::step]])   # [lat, lon]
            continue
        if g.get("type") != "Polygon" or not g.get("coordinates"):
            continue
        ftype = p.get("featuretype")
        ts = _label_time(str(p.get("polygonlabel") or ""), ref)
        if ts is None:
            continue
        radius, clat, clon = _poly_equiv_radius_km(g["coordinates"][0])
        if ftype == "PointRadii":
            history[ts] = (clat, clon)
        elif ftype == "WindRadii" or ftype is None:
            key = _RADII_CLASS.get(str(p.get("Class") or ""))
            if not key:
                continue
            slot = fixes.setdefault(ts, {})
            slot[key] = radius
            if key == "r34_km" or "lat" not in slot:
                slot["lat"], slot["lon"] = clat, clon

    sev = (event_props.get("severitydata") or {})
    try:
        peak_kt = float(sev.get("severity") or 0.0) / NM      # km/h -> kt; LIFETIME PEAK, not current
    except (TypeError, ValueError):
        peak_kt = 0.0
    current_category = str(sev.get("severitytext") or "").split("(")[0].strip() or None
    track = []
    for t in sorted(fixes):
        s = fixes[t]
        if "lat" not in s:
            continue
        r34, r50, r64 = (round(s.get(k, 0.0), 1) for k in ("r34_km", "r50_km", "r64_km"))
        cls, vmax = _intensity_from_radii(r34, r50, r64, peak_kt)
        track.append({"t": t, "lat": round(s["lat"], 3), "lon": round(s["lon"], 3), "r34_km": r34, "r50_km": r50,
                      "r64_km": r64, "max_wind_kt": vmax, "intensity_class": cls})
    if not track and history:            # no wind-radii fixes: use the last observed position only
        t = max(history)
        cls, vmax = _intensity_from_radii(0, 0, 0, peak_kt)
        track = [{"t": t, "lat": round(history[t][0], 3), "lon": round(history[t][1], 3), "r34_km": 0.0,
                  "r50_km": 0.0, "r64_km": 0.0, "max_wind_kt": vmax, "intensity_class": cls}]
    if not track:
        return None
    obs = track[0]["t"]                  # the current advisory fix; later fixes are forecasts
    movement = None
    if len(track) >= 2:
        a, b = track[0], track[1]
        dt_h = max(0.1, (b["t"] - a["t"]) / 3600.0)
        movement = {"heading_deg": round(_bearing(a["lat"], a["lon"], b["lat"], b["lon"])),
                    "speed_kn": round(_hav_km(a["lat"], a["lon"], b["lat"], b["lon"]) / dt_h / NM, 1)}
    return {
        "id": f"gdacs-{event_props.get('eventid')}-{event_props.get('episodeid')}",
        "event_id": str(event_props.get("eventid")),
        "name": event_props.get("name") or event_props.get("eventname") or "Tropical Cyclone",
        "source": "live_gdacs", "observed_epoch": obs, "data_quality": "complete",
        "geometry_fetched_epoch": time.time(),
        "observed_utc": datetime.fromtimestamp(obs, timezone.utc).isoformat(),
        "track": track, "movement": movement, "probability": 1.0,
        "alert_level": event_props.get("episodealertlevel") or event_props.get("alertlevel"),
        "current_category": current_category,
        "lifetime_peak_wind_kt": round(peak_kt, 1),
        "history": [{"t": t, "lat": round(history[t][0], 3), "lon": round(history[t][1], 3)} for t in sorted(history)],
        "data_provider": event_props.get("source"),
        "intensity_note": "Per-fix intensity estimated from GDACS wind-radii classes (GDACS publishes only the lifetime peak).",
        "uncertainty_cone": cone,
    }


def _in_region(lat, lon):
    la0, la1, lo0, lo1 = config.CYCLONE_REGION
    return la0 <= lat <= la1 and lo0 <= lon <= lo1


def _event_id(c):
    """GDACS event id of a cyclone record (older cache files only carry it inside 'id')."""
    if c.get("event_id"):
        return str(c["event_id"])
    parts = str(c.get("id", "")).split("-")
    return parts[1] if len(parts) >= 3 and parts[0] == "gdacs" else None


def _assumed_from_event(p, lat, lon, now):
    """
    A storm listed in the GDACS event list whose wind-radii geometry could not be read. It is
    kept (dropping it would hide a real hazard) at its listed position with a CONSERVATIVE
    assumed 34-kt radius and at least gale-force intensity, and labelled as such.
    """
    sev = p.get("severitydata") or {}
    try:
        peak_kt = float(sev.get("severity") or 0.0) / NM
    except (TypeError, ValueError):
        peak_kt = 0.0
    vmax = max(peak_kt, 34.0)
    try:
        obs = datetime.fromisoformat(str(p.get("todate"))).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        obs = now
    r34 = config.CYCLONE_ASSUMED_R34_KM
    return {
        "id": f"gdacs-{p.get('eventid')}-{p.get('episodeid')}", "event_id": str(p.get("eventid")),
        "name": p.get("name") or p.get("eventname") or "Tropical Cyclone",
        "source": "live_gdacs", "observed_epoch": obs,
        "observed_utc": datetime.fromtimestamp(obs, timezone.utc).isoformat(),
        "track": [{"t": obs, "lat": round(lat, 3), "lon": round(lon, 3), "r34_km": r34, "r50_km": 0.0, "r64_km": 0.0,
                   "max_wind_kt": round(vmax, 1), "intensity_class": _category(vmax)}],
        "movement": None, "probability": 1.0,
        "alert_level": p.get("episodealertlevel") or p.get("alertlevel"),
        "lifetime_peak_wind_kt": round(peak_kt, 1), "history": [], "uncertainty_cone": [],
        "data_provider": p.get("source"), "data_quality": "assumed_radius", "geometry_fetched_epoch": None,
        "data_note": (f"GDACS geometry unavailable: listed position only; 34-kt radius ASSUMED "
                      f"{r34:.0f} km (conservative), no forecast track."),
    }


def _fetch_live(previous=None):
    """
    (cyclones, events_seen, events_in_region, failed_events). `previous`: last known cyclones,
    used when one storm's geometry request fails (partial outage).
    """
    today = datetime.now(timezone.utc)
    now = time.time()
    events = net.get_json(SOURCE, config.CYCLONE_LIST_URL, {
        "eventlist": "TC", "fromDate": (today - timedelta(days=10)).strftime("%Y-%m-%d"),
        "toDate": today.strftime("%Y-%m-%d"), "alertlevel": "Green;Orange;Red"},
        timeout=config.CYCLONE_TIMEOUT_S, retries=config.HTTP_RETRIES)
    if not isinstance(events, dict) or not isinstance(events.get("features"), list):
        raise net.SourceUnavailable(f"{SOURCE}: event list is not a FeatureCollection")
    known = {}
    for c in previous or []:
        eid = _event_id(c)
        fetched = c.get("geometry_fetched_epoch")
        if eid and c.get("data_quality", "complete") in ("complete", "cached_geometry") and fetched \
                and now - fetched < CACHE_MAX_S:
            known[eid] = c
    cyclones, considered, failed = [], 0, []
    for f in events["features"]:
        if not isinstance(f, dict):
            _live["schema_issues"] = _live.get("schema_issues", 0) + 1
            continue
        p = f.get("properties") or {}
        if p.get("eventid") is None or p.get("episodeid") is None:
            _live["schema_issues"] = _live.get("schema_issues", 0) + 1
            continue
        if str(p.get("iscurrent")).lower() != "true":
            continue
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        lon, lat = (coords + [None, None])[:2]
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)) or not _in_region(lat, lon):
            continue
        considered += 1
        reason = None
        try:
            geo = net.get_json(SOURCE, config.CYCLONE_GEOMETRY_URL, {
                "eventtype": "TC", "eventid": p.get("eventid"), "episodeid": p.get("episodeid")},
                timeout=config.CYCLONE_TIMEOUT_S, retries=config.HTTP_RETRIES)
            c = parse_gdacs_geometry(geo, p)
            if c:
                cyclones.append(c)
                continue
            reason = "geometry contained no usable fix"
        except ValueError:
            _live["schema_issues"] = _live.get("schema_issues", 0) + 1
            reason = "malformed geometry"
        except net.SourceUnavailable as e:
            reason = f"geometry request failed: {str(e)[:120]}"
        # partial failure: never drop a listed storm
        eid = str(p.get("eventid"))
        prev = known.get(eid)
        if prev is not None:
            c = dict(prev, data_quality="cached_geometry", source="cached_gdacs",
                     data_note=f"Latest GDACS geometry unavailable ({reason}); previous geometry from "
                               f"{datetime.fromtimestamp(prev['geometry_fetched_epoch'], timezone.utc).isoformat()[:16]} UTC.")
            fallback = "cached_geometry"
        else:
            c = _assumed_from_event(p, lat, lon, now)
            fallback = "assumed_radius"
        cyclones.append(c)
        failed.append({"event_id": eid, "name": c["name"], "reason": reason, "fallback": fallback})
    return cyclones, len(events.get("features", [])), considered, failed


def _save_disk(payload):
    try:
        with open(DISK_CACHE, "w", encoding="utf-8") as f:
            json.dump(payload, f)
    except OSError:
        pass


def _load_disk():
    try:
        with open(DISK_CACHE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _demo_scenario(now):
    try:
        with open(DEMO_FILE, encoding="utf-8") as f:
            specs = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for s in specs:
        out.append(_build_controlled(s["name"], s["lat"], s["lon"], s["max_wind_kt"], s["r34_km"], s.get("r50_km", 0),
                                     s.get("r64_km", 0), s["heading_deg"], s["speed_kn"], now, source="demo_scenario"))
    return out


def refresh_live(force=False):
    """Update the live cyclone set (rate-limited); falls back to cache on failure."""
    now = time.time()
    if config.DEMO_MODE:
        net.note_served(SOURCE, "demo")
        return
    with _lock:
        if not force and now - _live["checked_at"] < LIVE_TTL_S:
            return
        _live["checked_at"] = now
    try:
        with _lock:
            previous = list(_live["cyclones"])
        if not previous:
            previous = (_load_disk() or {}).get("cyclones") or []
        cyclones, total, considered, failed = _fetch_live(previous)
        with _lock:
            _live.update(fetched_at=now, cyclones=cyclones, error=None, events_seen=total, events_in_region=considered,
                         failed_events=failed, incomplete=bool(failed))
        net.note_served(SOURCE, "partial" if failed else "live")
        _save_disk({"fetched_at": now, "cyclones": cyclones, "events_seen": total, "events_in_region": considered,
                    "failed_events": failed})
    except net.SourceUnavailable as e:
        with _lock:
            _live["error"] = str(e)[:200]
            _live["checked_at"] = now - LIVE_TTL_S + RETRY_AFTER_FAILURE_S   # retry soon, not in 20 min
            if not _live["cyclones"]:
                disk = _load_disk()
                if disk and now - disk.get("fetched_at", 0) < CACHE_MAX_S:
                    _live.update(fetched_at=disk["fetched_at"], cyclones=disk["cyclones"])
        net.note_served(SOURCE, "cache" if _live["fetched_at"] and now - _live["fetched_at"] < CACHE_MAX_S else "none")


def get_active_cyclones(now=None):
    """All cyclone hazards relevant now: live/cached + controlled (+ demo fallback)."""
    now = now or time.time()
    refresh_live()
    with _lock:
        live_age = now - _live["fetched_at"] if _live["fetched_at"] else None
        have_live = live_age is not None and live_age < CACHE_MAX_S
        live = [dict(c, source="cached_gdacs" if (live_age and live_age > LIVE_TTL_S * 1.5)
                     or c.get("data_quality") == "cached_geometry" else c["source"])
                for c in _live["cyclones"]] if have_live else []
        controlled = list(_controlled)
    demo = []
    if config.DEMO_MODE and not have_live:      # scripted scenario only in full DEMO_MODE, never as an outage fallback
        demo = _demo_scenario(now)
    return live + controlled + demo


def crosscheck(cyclones=None):
    """GDACS vs JTWC vs IBTrACS agreement; refreshed in the background (never blocks a request)."""
    from services import cyclone_crosscheck as X
    if time.time() - X._cache["checked"] >= X.TTL_S:
        threading.Thread(target=X.refresh, daemon=True).start()
    with _lock:
        live = [dict(c) for c in _live["cyclones"]]
    return X.compare(live if cyclones is None else cyclones)


def hazard_status(now=None):
    now = now or time.time()
    st = net.status(SOURCE, demo=config.DEMO_MODE, max_fresh_s=CACHE_MAX_S)
    with _lock:
        age = now - _live["fetched_at"] if _live["fetched_at"] else None
        if st["mode"] == "OFFLINE" and age is not None and age < CACHE_MAX_S:
            st["mode"] = "DEGRADED"          # provider failing, but a recent result (<12 h) is being served
        failed = list(_live.get("failed_events") or [])
        if st["mode"] == "LIVE" and failed:
            st["mode"] = "DEGRADED"          # event list fine, but some storm geometries are missing
        st["served_data_age_s"] = round(age) if age is not None else None
        quality = {}
        for c in _live["cyclones"]:
            q = c.get("data_quality", "complete")
            quality[q] = quality.get(q, 0) + 1
        st.update({
            "incomplete": bool(failed),
            "failed_events": failed,
            "data_quality_counts": quality,
            "stale": age is not None and age > LIVE_TTL_S * 1.5,
            "live_cyclones_in_region": len(_live["cyclones"]),
            "events_seen_worldwide": _live.get("events_seen"),
            "live_data_age_s": round(now - _live["fetched_at"]) if _live["fetched_at"] else None,
            "controlled_cyclones": len(_controlled),
            "demo_cyclone_mode": config.DEMO_CYCLONE_MODE,
            "demo_mode": config.DEMO_MODE,
            "provider": "GDACS tropical cyclone feed (gdacs.org)",
            "docs": "https://www.gdacs.org/Knowledge/models_tc.aspx",
            "region": config.CYCLONE_REGION,
            "schema_issues": _live.get("schema_issues", 0),
            "official_warnings": "IMD RSMC New Delhi https://rsmcnewdelhi.imd.gov.in/ (North Indian Ocean)",
        })
    st["crosscheck"] = crosscheck()
    return st


# ------------------------------------------------------------------ controlled scenarios

def _build_controlled(name, lat, lon, max_wind_kt, r34_km, r50_km, r64_km, heading_deg, speed_kn, now, source="controlled"):
    cyc = {
        "id": f"{source}-{uuid.uuid4().hex[:8]}", "name": name, "source": source,
        "observed_epoch": now, "observed_utc": datetime.fromtimestamp(now, timezone.utc).isoformat(),
        "track": make_track(lat, lon, heading_deg, speed_kn, now, 144, r34_km, r50_km, r64_km, max_wind_kt),
        "movement": {"heading_deg": heading_deg, "speed_kn": speed_kn}, "probability": 1.0, "alert_level": "Controlled",
    }
    return cyc


SCENARIO_PRESETS = {
    # name: (max wind kt, r34, r50, r64 km, lateral offset of the forecast centre from the route, km)
    "severe": (110.0, 300.0, 180.0, 90.0, 0.0),
    "segment": (70.0, 110.0, 55.0, 25.0, 0.0),
    "mild": (45.0, 100.0, 0.0, 0.0, 190.0),
}


def add_controlled(name="Controlled Cyclone", lat=None, lon=None, max_wind_kt=90.0, r34_km=250.0, r50_km=150.0,
                   r64_km=70.0, heading_deg=315.0, speed_kn=8.0, route=None, eta_epoch_at_fraction=None,
                   fraction=0.5, preset=None, now=None):
    """
    Add a controlled cyclone. Either give lat/lon (current centre), or give a route
    (list of {lat, lon, eta_epoch}) + fraction: the cyclone is then placed so that
    its forecast centre crosses the route point at that fraction exactly when the
    vessel is due there (optionally offset sideways by the preset).
    """
    if not config.DEMO_CYCLONE_MODE:
        raise PermissionError("Controlled cyclone scenarios require DEMO_CYCLONE_MODE=true")
    now = now or time.time()
    offset_km = 0.0
    if preset:
        max_wind_kt, r34_km, r50_km, r64_km, offset_km = SCENARIO_PRESETS[preset]
    if route:
        idx = max(1, min(len(route) - 2, int(round(fraction * (len(route) - 1)))))
        p = route[idx]
        course = _bearing(route[idx - 1]["lat"], route[idx - 1]["lon"], route[idx + 1]["lat"], route[idx + 1]["lon"])
        tlat, tlon = p["lat"], p["lon"]
        if offset_km:
            tlat, tlon = _destination(tlat, tlon, (course + 90) % 360, offset_km)
        hours_until = max(0.0, (p["eta_epoch"] - now) / 3600.0)
        # cyclone crosses the route roughly at right angles; back-track to its current position
        heading_deg = (course + 270) % 360
        lat, lon = _destination(tlat, tlon, (heading_deg + 180) % 360, speed_kn * NM * hours_until)
    cyc = _build_controlled(name, lat, lon, max_wind_kt, r34_km, r50_km, r64_km, heading_deg, speed_kn, now)
    with _lock:
        _controlled.append(cyc)
    return cyc


def clear_controlled():
    with _lock:
        n = len(_controlled)
        _controlled.clear()
    return n
