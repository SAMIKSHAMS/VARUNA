"""
Single source of truth for a route's geometry and timing.

route coordinates -> waypoints -> segments -> distance -> speed -> ETA -> legs
(and, with fuel, the voyage cost). The API, the voyage simulator, the monitor
and the validation scripts all read these numbers instead of recomputing them.
"""
import math
from datetime import datetime, timezone

from services import config


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km on a sphere of radius 6371 km (same formula as routing_engine.engine)."""
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def bearing_deg(lat1, lon1, lat2, lon2):
    """Initial great-circle course from point 1 to point 2, in degrees true (0 = north, 90 = east)."""
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(math.radians(lat2))
    x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2))
         - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(dlon))
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _fmt_pos(lat, lon):
    return f"{abs(lat):.2f}°{'N' if lat >= 0 else 'S'} {abs(lon):.2f}°{'E' if lon >= 0 else 'W'}"


def build_plan(route, speed_kn, departure_epoch, elapsed_offset_h=0.0, km_offset=0.0, segment_speeds=None):
    """
    Waypoints (cumulative km / ETA), segments and course-change legs for `route`
    sailed at `speed_kn` (or at `segment_speeds[i]` knots over ground on segment i)
    from `departure_epoch`. Offsets let a plan continue an already-sailed portion.
    """
    waypoints, segments = [], []
    cum = 0.0
    hours = elapsed_offset_h
    for i, p in enumerate(route):
        if i > 0:
            a = route[i - 1]
            d = haversine_km(a["lat"], a["lon"], p["lat"], p["lon"])
            sog = segment_speeds[i - 1] if segment_speeds else speed_kn
            dur = d / max(0.1, sog * 1.852)
            segments.append({
                "index": i - 1, "from_wp": i - 1, "to_wp": i,
                "from": {"lat": a["lat"], "lon": a["lon"]}, "to": {"lat": p["lat"], "lon": p["lon"]},
                "distance_km": round(d, 3), "distance_nm": round(d / 1.852, 3),
                "bearing_deg": round(bearing_deg(a["lat"], a["lon"], p["lat"], p["lon"]), 1),
                "start_km": round(km_offset + cum, 3), "end_km": round(km_offset + cum + d, 3),
                "eta_start_h": round(hours, 3), "eta_end_h": round(hours + dur, 3),
                "duration_h": round(dur, 3), "sog_kn": round(sog, 2),
            })
            cum += d
            hours += dur
        waypoints.append({"index": i, "lat": p["lat"], "lon": p["lon"], "cum_km": round(km_offset + cum, 3),
                          "eta_hours": round(hours, 3), "eta_epoch": departure_epoch + hours * 3600.0,
                          "eta_utc": _iso(departure_epoch + hours * 3600.0)})

    # Legs: merge consecutive segments whose course differs by < 2 degrees
    legs = []
    for s in segments:
        if legs and abs(((s["bearing_deg"] - legs[-1]["_last_bearing"]) + 180) % 360 - 180) < 2.0:
            leg = legs[-1]
            leg["to_wp"] = s["to_wp"]
            leg["distance_km"] += s["distance_km"]
            leg["_last_bearing"] = s["bearing_deg"]
        else:
            legs.append({"from_wp": s["from_wp"], "to_wp": s["to_wp"], "course_deg": s["bearing_deg"],
                         "distance_km": s["distance_km"], "_last_bearing": s["bearing_deg"]})
    for n, leg in enumerate(legs, 1):
        leg.pop("_last_bearing")
        a, b = waypoints[leg["from_wp"]], waypoints[leg["to_wp"]]
        leg.update({
            "leg": n, "distance_km": round(leg["distance_km"], 1), "distance_nm": round(leg["distance_km"] / 1.852, 1),
            "start_eta_utc": a["eta_utc"], "end_eta_utc": b["eta_utc"],
            "start": {"lat": a["lat"], "lon": a["lon"]}, "end": {"lat": b["lat"], "lon": b["lon"]},
            "instruction": f"Steer {leg['course_deg']:05.1f}° for {leg['distance_km'] / 1.852:,.0f} NM to {_fmt_pos(b['lat'], b['lon'])}",
        })

    gaps = [s["distance_km"] for s in segments]
    return {
        "speed_kn": round(speed_kn, 2),
        "total_km": round(cum, 3),
        "total_hours": round(hours - elapsed_offset_h, 3),
        "waypoint_count": len(waypoints),
        "segment_count": len(segments),
        "max_segment_km": round(max(gaps), 1) if gaps else 0.0,
        "mean_segment_km": round(sum(gaps) / len(gaps), 1) if gaps else 0.0,
        "waypoints": waypoints,
        "segments": segments,
        "legs": legs,
    }


def voyage_cost(fuel_tons, hours, vessel):
    """Indicative voyage cost = bunker fuel + time-charter hire (MODEL ESTIMATE)."""
    price = config.FUEL_PRICE_USD_PER_T.get(vessel.get("fuel_type", "hfo"), config.FUEL_PRICE_USD_PER_T_DEFAULT)
    hire = float(vessel.get("daily_hire_usd", 0.0))
    fuel_usd = (fuel_tons or 0.0) * price
    hire_usd = (hours or 0.0) / 24.0 * hire
    return {
        "total_usd": round(fuel_usd + hire_usd),
        "fuel_usd": round(fuel_usd),
        "hire_usd": round(hire_usd),
        "assumptions": {"fuel_price_usd_per_t": price, "fuel_type": vessel.get("fuel_type", "hfo"),
                        "daily_hire_usd": hire, "basis": "model estimate (indicative prices, not quotes)"},
    }
