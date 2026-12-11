"""
Hazard engine: maps cyclone hazards onto a route at the times the vessel is there.

annotate_weather()      per-waypoint cyclone risk / zone / distance at the waypoint ETA,
                        and inside the 34-kt field overlays modelled cyclone wind and sea
                        state on the forecast (so the safety model sees the storm too).
route_hazard_summary()  per-segment exposure: affected segments, max risk, risk-hours,
                        hours inside the gale field, closest approach.
"""
from shapely.geometry import Point as _Point, Polygon as _Polygon

from services import config
from services import cyclone_service as C


def _cone_polygons(cyclones):
    polys = []
    for c in cyclones or []:
        for ring in c.get("uncertainty_cone") or []:
            try:
                p = _Polygon([(lon, lat) for lat, lon in ring])
                polys.append(p if p.is_valid else p.buffer(0))
            except (ValueError, TypeError):
                continue
    return polys


def annotate_weather(weather, cyclones, ref_epoch=None, eta_epochs=None):
    """
    Cyclone risk at each waypoint at its ETA. Inside a cyclone's modelled gale field the
    storm's wind (Rankine vortex) and an associated sea state replace the forecast values if
    they are higher; such points are flagged cyclone_model_applied=True (model, not forecast).
    """
    cones = _cone_polygons(cyclones)
    for i, w in enumerate(weather):
        w["cyclone_model_applied"] = False
        w["in_uncertainty_cone"] = any(poly.contains(_Point(w["lon"], w["lat"])) for poly in cones)
        if not cyclones:
            w.update(cyclone_risk=0.0, cyclone_zone="clear", cyclone_distance_km=None, cyclone_id=None, cyclone_name=None)
            continue
        t = eta_epochs[i] if eta_epochs is not None else w["eta_epoch"]
        risk, zone, dist, cyc = C.max_risk_at(cyclones, w["lat"], w["lon"], t, ref_epoch)
        w.update(cyclone_risk=risk, cyclone_zone=zone, cyclone_distance_km=dist,
                 cyclone_id=cyc["id"] if cyc and risk > 0 else None,
                 cyclone_name=cyc["name"] if cyc and risk > 0 else None)
        if cyc is None:
            continue
        wind = C.wind_model_kt(cyc, w["lat"], w["lon"], t)
        if wind >= 34.0:   # inside the gale field: the storm dominates the local sea state
            wave = min(14.0, 0.0048 * wind * wind)
            if w.get("wind_speed_kt") is None or wind > w["wind_speed_kt"]:
                w["wind_speed_kt"] = round(wind, 1)
            if w.get("wave_height_m") is None or wave > w["wave_height_m"]:
                w["wave_height_m"] = round(wave, 2)
            w["cyclone_model_applied"] = True
    return weather


def route_hazard_summary(weather, plan, cyclones, ref_epoch=None):
    """Exposure of a planned route to the cyclone hazards (segment-level)."""
    segs = plan["segments"]
    out = {"cyclones_considered": len(cyclones), "max_cyclone_risk": 0.0, "hazard_exposure_risk_hours": 0.0,
           "gale_exposure_hours": 0.0, "affected_segments": [], "min_cyclone_distance_km": None, "severity": "NONE"}
    if not cyclones or not segs:
        return out
    detect = config.HAZARD_DETECT_RISK
    for s in segs:
        a, b = weather[s["from_wp"]], weather[s["to_wp"]]
        mid_lat, mid_lon = (a["lat"] + b["lat"]) / 2, (a["lon"] + b["lon"]) / 2
        mid_t = (a["eta_epoch"] + b["eta_epoch"]) / 2
        r_mid, zone_mid, d_mid, cyc_mid = C.max_risk_at(cyclones, mid_lat, mid_lon, mid_t, ref_epoch)
        samples = [(a["cyclone_risk"], a["cyclone_zone"], a["cyclone_distance_km"]),
                   (r_mid, zone_mid, d_mid),
                   (b["cyclone_risk"], b["cyclone_zone"], b["cyclone_distance_km"])]
        risks = [x[0] for x in samples]
        seg_max = max(risks)
        out["hazard_exposure_risk_hours"] += (sum(risks) / 3.0) / 100.0 * s["duration_h"]
        in_gale = sum(1 for x in samples if x[1].startswith(("core", "storm", "gale"))) / 3.0
        out["gale_exposure_hours"] += in_gale * s["duration_h"]
        dists = [x[2] for x in samples if x[2] is not None]
        if dists:
            dmin = min(dists)
            if out["min_cyclone_distance_km"] is None or dmin < out["min_cyclone_distance_km"]:
                out["min_cyclone_distance_km"] = round(dmin, 1)
        out["max_cyclone_risk"] = max(out["max_cyclone_risk"], seg_max)
        if seg_max >= detect:
            worst = max(samples, key=lambda x: x[0])
            out["affected_segments"].append({
                "segment": s["index"], "from_wp": s["from_wp"], "to_wp": s["to_wp"],
                "eta_start_utc": a["eta_utc"], "eta_end_utc": b["eta_utc"],
                "max_risk": round(seg_max, 1), "zone": worst[1],
                "min_distance_km": round(min(dists), 1) if dists else None,
                "cyclone": (cyc_mid or {}).get("name"),
                "from": s["from"], "to": s["to"],
            })
    out["waypoints_in_uncertainty_cone"] = sum(1 for w in weather if w.get("in_uncertainty_cone"))
    out["hazard_exposure_risk_hours"] = round(out["hazard_exposure_risk_hours"], 2)
    out["gale_exposure_hours"] = round(out["gale_exposure_hours"], 2)
    out["max_cyclone_risk"] = round(out["max_cyclone_risk"], 1)
    out["severity"] = ("SEVERE" if out["max_cyclone_risk"] >= config.REROUTE_SEVERE_RISK
                       else "MILD" if out["max_cyclone_risk"] >= detect else "NONE")
    return out
