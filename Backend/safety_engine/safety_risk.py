"""
Per-waypoint and per-route safety risk (0-100, higher = riskier). A PROTOTYPE SCORING MODEL:
the component scales and weights are engineering choices for ranking routes, not a validated
probability of loss.

Components (each 0-100):
  wave      significant wave height relative to the vessel's limit (hs_limit_m)
  wind      10 m wind relative to the vessel's limit (wind_limit_kt), or gusts relative to
            GUST_FACTOR x that limit, whichever is worse
  visibility  forecast visibility: < 1 NM (restricted, COLREG rule 19 conditions) / < 2 NM
  cyclone   cyclone risk at the waypoint ETA (services.cyclone_service: wind radii + 1-2-3 rule)
  current   absolute current speed
  depth     gridded depth vs draft + UKC (services.bathymetry): conflict / unverified / margin
  coastal   distance to the coastline (sea room)
  piracy    static, illustrative watch boxes (not live IMB/ReCAAP data)
Missing data is UNKNOWN, not safe: unknown wave / wind score UNKNOWN_SCORE.

Waypoint risk = max( weighted average, 0.85 x the largest of wave / wind / cyclone / depth )
so a single critical hazard cannot be diluted by benign components.
Route risk = mean waypoint risk (+ a small passage-level sea-room term in routing_service).
"""
from services import config as _config


WEIGHTS = {"wave": 0.25, "wind": 0.15, "cyclone": 0.20, "current": 0.08, "depth": 0.05, "coastal": 0.13,
           "piracy": 0.09, "visibility": 0.05}
GUST_FACTOR = _config.GUST_FACTOR   # typical gust / mean-wind ratio over open sea (assumption)
DOMINANT = ("wave", "wind", "cyclone", "depth")
DOMINANT_FACTOR = 0.85
UNKNOWN_SCORE = 35.0

# Illustrative piracy-watch boxes (lat/lon). Replace with live NAVAREA / ReCAAP data for operations.
PIRACY_HOTSPOTS = [
    {"name": "Gulf of Aden", "lat_min": 11, "lat_max": 15, "lon_min": 43, "lon_max": 52},
    {"name": "Malacca Strait", "lat_min": 1, "lat_max": 6, "lon_min": 98, "lon_max": 104},
]

# Restricted / exclusion zones (lat/lon boxes). Empty by default; any waypoint inside one scores 100.
RESTRICTED_ZONES = []


def _ratio_score(value, limit):
    if value is None:
        return UNKNOWN_SCORE
    r = value / limit
    if r >= 1.2:
        return 100.0
    if r >= 1.0:
        return 80.0
    if r >= 0.8:
        return 60.0
    if r >= 0.5:
        return 30.0
    return 10.0


def visibility_score(visibility_m):
    if visibility_m is None:
        return 15.0
    if visibility_m < 1852.0:
        return 60.0
    if visibility_m < 3704.0:
        return 35.0
    return 10.0


def current_score(current_kt):
    if current_kt is None:
        return 20.0
    if current_kt >= 4.5:
        return 100.0
    if current_kt >= 3.5:
        return 75.0
    if current_kt >= 2.5:
        return 50.0
    if current_kt >= 1.5:
        return 25.0
    return 10.0


def coastal_score(clearance_km):
    if clearance_km is None:
        return 10.0
    if clearance_km < 10:
        return 80.0
    if clearance_km < 25:
        return 55.0
    if clearance_km < 50:
        return 30.0
    if clearance_km < 100:
        return 18.0
    return 10.0


def depth_score(depth_status, grid_depth_m, required_m):
    if depth_status == "conflict":
        return 100.0
    if depth_status != "ok" or grid_depth_m is None:
        return 30.0          # unverified: unknown, not safe
    r = grid_depth_m / required_m
    return 10.0 if r >= 2.0 else 20.0 if r >= 1.5 else 50.0


def piracy_score(lat, lon):
    return 70.0 if any(z["lat_min"] <= lat <= z["lat_max"] and z["lon_min"] <= lon <= z["lon_max"]
                       for z in PIRACY_HOTSPOTS) else 10.0


def in_restricted_zone(lat, lon):
    return any(z["lat_min"] <= lat <= z["lat_max"] and z["lon_min"] <= lon <= z["lon_max"] for z in RESTRICTED_ZONES)


def get_safety_level(score):
    return "High" if score >= 70 else "Medium" if score >= 40 else "Low"


def assess_point(w, vessel):
    """w: weather/route record (lat, lon, wave_height_m, wind_speed_kt, current_speed_kt, cyclone_risk,
    coast_clearance_km, depth_status, depth_m, required_depth_m)."""
    comp = {
        "wave": _ratio_score(w.get("wave_height_m"), vessel["hs_limit_m"]),
        "wind": max(_ratio_score(w.get("wind_speed_kt"), vessel["wind_limit_kt"]),
                    _ratio_score(w.get("wind_gusts_kt"), GUST_FACTOR * vessel["wind_limit_kt"])
                    if w.get("wind_gusts_kt") is not None else 0.0),
        "visibility": visibility_score(w.get("visibility_m")),
        "cyclone": float(w.get("cyclone_risk") or 0.0),
        "current": current_score(w.get("current_speed_kt")),
        "depth": depth_score(w.get("depth_status"), w.get("depth_m"), w.get("required_depth_m") or 1.0),
        "coastal": coastal_score(w.get("coast_clearance_km")),
        "piracy": piracy_score(w["lat"], w["lon"]),
    }
    weighted = sum(comp[k] * WEIGHTS[k] for k in WEIGHTS)
    dominant_key = max(DOMINANT, key=lambda k: comp[k])
    score = max(weighted, DOMINANT_FACTOR * comp[dominant_key])
    restricted = in_restricted_zone(w["lat"], w["lon"])
    if restricted:
        score = 100.0
    score = round(min(score, 100.0), 1)
    unknown = [k for k in ("wave", "wind") if w.get(f"{k}_height_m" if k == "wave" else f"{k}_speed_kt") is None]
    out = {
        "lat": w["lat"], "lon": w["lon"], "eta": w.get("eta"),
        "wind_speed_kt": w.get("wind_speed_kt"), "wave_height_m": w.get("wave_height_m"),
        "current_speed_kt": w.get("current_speed_kt"),
        "wind_gusts_kt": w.get("wind_gusts_kt"), "visibility_m": w.get("visibility_m"),
        "risk_score": score, "safety_level": get_safety_level(score),
        "risk_components": {k: round(v, 1) for k, v in comp.items()},
        "dominant_factor": dominant_key if DOMINANT_FACTOR * comp[dominant_key] >= weighted else "weighted",
        "unknown_factors": unknown,
        "restricted_zone_flag": restricted,
    }
    for k, name in (("wave", "wave_risk"), ("wind", "wind_risk"), ("current", "current_risk"),
                    ("depth", "shallow_water_risk"), ("piracy", "piracy_risk"), ("coastal", "coastal_risk"),
                    ("cyclone", "cyclone_risk_level")):
        out[name] = get_safety_level(comp[k])
    return out


def assess_route(points, vessel):
    """Score every waypoint with assess_point() and summarise the route.

    route_risk_score is the mean waypoint score; route_worst_risk_score and route_safety_level come
    from the worst waypoint, so one dangerous point is never averaged away. Scores are a prototype
    weighted index (0-100), not a probability of loss.
    """
    if not points:
        return {"route_risk_score": 0, "route_worst_risk_score": 0, "route_safety_level": "Low",
                "any_restricted_zone": False, "worst_point": None, "waypoints": []}
    results = [assess_point(p, vessel) for p in points]
    scores = [r["risk_score"] for r in results]
    worst = max(results, key=lambda r: r["risk_score"])
    return {
        "route_risk_score": round(sum(scores) / len(scores), 1),
        "route_worst_risk_score": worst["risk_score"],
        "route_safety_level": get_safety_level(worst["risk_score"]),
        "any_restricted_zone": any(r["restricted_zone_flag"] for r in results),
        "unknown_weather_points": sum(1 for r in results if r["unknown_factors"]),
        "worst_point": worst,
        "waypoints": results,
        "model": "prototype weighted risk score (see safety_engine/safety_risk.py); not a probability of loss",
    }
