from services import config
from safety_engine.safe_ports import nearest_safe_port_info


def _fmt(v, unit, digits=1):
    return f"{v:.{digits}f} {unit}" if v is not None else f"n/a {unit}"


def generate_safety_recommendations(route_assessment, start_lat=18.95, start_lon=72.95, destination_lat=1.29,
                                    destination_lon=103.85, ship_speed_kn=18.0, ship_draft_m=14.5,
                                    active_eta_hours=None, safe_alternative=None):
    """
    Captain advisory from a route safety assessment.

    safe_alternative: {"waypoints": [...], "eta_hours": float} of the already-computed safest
    alternative (land-validated). The recommended speed is an advisory rule of thumb:
      worst waypoint >= 85 or mean route risk >= 70 -> HEAVY_WEATHER_SPEED_FACTOR x ordered speed
      worst waypoint >= 70                            -> 0.85 x ordered speed
      otherwise                                       -> ordered speed
    """
    avoid_cells, critical, caution = [], [], []
    reroute_required = False
    for wp in route_assessment.get("waypoints", []):
        lat, lon = wp["lat"], wp["lon"]
        cond = f"waves {_fmt(wp.get('wave_height_m'), 'm')}, wind {_fmt(wp.get('wind_speed_kt'), 'kt', 0)}"
        if wp.get("restricted_zone_flag"):
            reroute_required = True
            avoid_cells.append((lat, lon))
            critical.append(f"Restricted zone near ({lat:.2f}, {lon:.2f})")
        if wp.get("depth_status") == "conflict":
            reroute_required = True
            critical.append(f"Gridded depth {wp.get('depth_m')} m below draft + UKC ({wp.get('required_depth_m')} m) "
                            f"near ({lat:.2f}, {lon:.2f})")
        level = wp.get("safety_level")
        if level == "High":
            reroute_required = True
            avoid_cells.append((lat, lon))
            critical.append(f"High-risk waypoint ({lat:.2f}, {lon:.2f}): {cond}"
                            + (f", cyclone {wp.get('cyclone_name')} {wp.get('cyclone_zone')}" if (wp.get("cyclone_risk") or 0) >= 25 else ""))
        elif level == "Medium":
            caution.append(f"Moderate risk ({lat:.2f}, {lon:.2f}): {cond}")

    worst = route_assessment.get("worst_point")
    worst_score = route_assessment.get("route_worst_risk_score", 0) or 0
    if worst is None:
        warning, alert = "No route assessed.", "NONE"
    else:
        names = {"wave_risk": "heavy seas", "wind_risk": "strong winds", "current_risk": "strong currents",
                 "piracy_risk": "piracy-watch area", "coastal_risk": "close to coast", "shallow_water_risk": "depth"}
        factors = [label for key, label in names.items() if worst.get(key) in ("Medium", "High")]
        if (worst.get("cyclone_risk") or 0) >= 25:
            factors.insert(0, f"cyclone {worst.get('cyclone_name') or ''} - {worst.get('cyclone_zone')}".strip())
        if worst.get("unknown_factors"):
            factors.append("no forecast data")
        when = f" at {worst['eta_utc'][:16].replace('T', ' ')} UTC" if worst.get("eta_utc") else ""
        where = f"near ({worst['lat']:.2f}, {worst['lon']:.2f}){when}" + (f" ({', '.join(factors)})" if factors else "")
        cond = f"waves {_fmt(worst.get('wave_height_m'), 'm')}, wind {_fmt(worst.get('wind_speed_kt'), 'kt', 0)}"
        if worst_score >= 70:
            alert, warning = "HIGH", f"High-risk area {where}: {cond}."
        elif worst_score >= 40:
            alert, warning = "MEDIUM", f"Moderate risk {where}: {cond}. Monitor conditions."
        else:
            alert, warning = "LOW", f"No high-risk waypoint. Highest-risk point {where}: {cond}."

    route_risk = route_assessment.get("route_risk_score", 0)
    if route_risk >= 70 or worst_score >= 85:
        rec = config.HEAVY_WEATHER_SPEED_FACTOR * ship_speed_kn
    elif worst_score >= 70:
        rec = 0.85 * ship_speed_kn
    else:
        rec = ship_speed_kn
    rec = round(rec * 2) / 2

    alt_route, delay = [], "0 hours"
    if reroute_required and safe_alternative:
        alt_route = safe_alternative.get("waypoints", [])
        if active_eta_hours is not None:
            delay = f"{round(max(0.0, safe_alternative.get('eta_hours', active_eta_hours) - active_eta_hours), 1)} hours"

    ref = worst or {"lat": start_lat, "lon": start_lon}
    port = nearest_safe_port_info(ref["lat"], ref["lon"])
    return {
        "alert_level": alert, "reroute_required": reroute_required, "avoid_cells": avoid_cells[:50],
        "warning_message": warning, "recommended_speed": f"{rec:g} knots", "recommended_speed_kn": rec,
        "recommended_speed_basis": "advisory rule of thumb from the route risk score",
        "estimated_delay": delay, "safe_alternative_route": alt_route,
        "nearest_safe_port": port["name"], "nearest_safe_port_info": port,
        "critical_alerts": critical[:12], "caution_alerts": caution[:10],
    }
