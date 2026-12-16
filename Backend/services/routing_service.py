"""
Route calculation pipeline (POST /api/route/calculate).

1. Vessel      resolve the class + overrides; impossible speed / draft -> HTTP 422.
2. Hazards     live / cached GDACS cyclones (+ controlled scenarios when enabled).
3. Candidates  four weighted-cost A* searches (engine.plan_route_variants) over the land-checked
               graph, using the forecast at each node's approximate ETA, the vessel's weather
               limits, cyclone positions at the passing time and the draft (shallow edges removed).
4. Analysis    every DISTINCT candidate geometry goes through the same pipeline
               (voyage_model.simulate): forecast at each waypoint ETA -> speed loss / current ->
               ETA -> fuel; cyclone exposure per segment; safety; gridded-depth check; CII; cost.
5. Selection   labels come from the metrics each candidate achieves, among feasible candidates
               (no gridded depth conflict, max cyclone risk below the severe threshold):
                 fastest        minimum ETA
                 fuel_efficient minimum fuel
                 safest         minimum composite risk = route risk + 1.25 x cyclone risk-hours
                 recommended    minimum J (see config: SCORE_W_*), a documented policy trade-off
               Two labels can point at the same geometry; this is reported, not hidden.
"""
import math
import time
from datetime import datetime, timezone

from services import config
from services.bathymetry import route_draft_check, required_depth_m
from services.cyclone_service import get_active_cyclones, hazard_status, public_view
from services.hazard_engine import route_hazard_summary
from services.ports import PORTS
from services.route_plan import haversine_km, voyage_cost
from services.safety_service import add_depth, calculate_route_safety
from services.vessel_profiles import VesselError, resolve, validate_operating
from services.voyage_model import penalty_table, simulate
from services.weather_service import get_weather_status, summarize
from routing_engine.cii_calculator import compute_voyage_cii_estimate
from routing_engine.clearance import clearance_km
from routing_engine.engine import (PORT_ZONE_KM, ROUTE_PROFILES, _get_layer, forecast_node_weather, plan_route_variants,
                                 route_clearance_stats, weather_severity)
from routing_engine.land_mask import validate_route_land_safety
from safety_engine.safety_recommendations import generate_safety_recommendations
from services import bathymetry

# API slot -> engine search profile that generates its first candidate
ROUTE_VARIANTS = [
    ("recommended", "recommended_route", "recommended"),
    ("safest", "safest_route", "safest"),
    ("fastest", "fastest_route", "fastest"),
    ("efficient", "fuel_efficient_route", "fuel_efficient"),
]
SLOTS = [k for k, _, _ in ROUTE_VARIANTS]
ENGINE_PROFILE = {k: prof for k, _, prof in ROUTE_VARIANTS}
PRIORITY_ALIASES = {"fuel_efficient": "efficient", "eco": "efficient", "safe": "safest", "fast": "fastest"}
CYCLONE_RISK_HOURS_WEIGHT = 1.25


class InputError(ValueError):
    """Invalid request for this vessel (reported as HTTP 422)."""


class NoNavigableRoute(RuntimeError):
    """Every candidate crosses the land mask: nothing may be presented as a route (HTTP 422)."""


DISCLAIMER = ("Maritime decision-support PROTOTYPE - not a certified navigation system. Land mask Natural Earth "
              "1:50m, depths GEBCO 2020 grid (not a chart), weather Open-Meteo model output, cyclones GDACS. "
              "Verify against official ENCs, notices to mariners and RSMC/IMD warnings.")


def get_risk_label(score):
    return "HIGH" if score >= 70 else "MEDIUM" if score >= 40 else "LOW"


def _apply_sea_room(safety, clearance):
    """Passage-level sea-room term (per-waypoint scoring only sees points within 100 km of the coast)."""
    avg_clear = clearance.get("avg_clearance_km")
    if avg_clear is None or "route_risk_score" not in safety:
        return safety
    term = round(3.0 * math.exp(-avg_clear / 150.0), 2)
    safety["waypoint_risk_score"] = safety["route_risk_score"]
    safety["sea_room_risk"] = term
    safety["route_risk_score"] = round(min(100.0, safety["route_risk_score"] + term), 1)
    return safety


def _weather_stats(waypoints):
    if not waypoints:
        return {}
    def vals(k):
        return [w[k] for w in waypoints if w.get(k) is not None]
    waves, winds, currents = vals("wave_height_m"), vals("wind_speed_kt"), vals("current_speed_kt")
    n = len(waypoints)
    srcs = [w.get("source", "unavailable") for w in waypoints]
    return {
        "points": n,
        "forecast_points": sum(1 for s in srcs if s in ("forecast", "forecast_partial")),
        "cached_points": srcs.count("cached_forecast"),
        "beyond_horizon_points": srcs.count("beyond_horizon"),
        "unavailable_points": srcs.count("unavailable"),
        "stale_expired_points": srcs.count("stale_expired"),
        "demo_points": srcs.count("demo"),
        "partial_points": srcs.count("forecast_partial"),
        "cyclone_model_points": sum(1 for w in waypoints if w.get("cyclone_model_applied")),
        "avg_wave_m": round(sum(waves) / len(waves), 2) if waves else None,
        "max_wave_m": round(max(waves), 2) if waves else None,
        "avg_wind_kt": round(sum(winds) / len(winds), 1) if winds else None,
        "max_wind_kt": round(max(winds), 1) if winds else None,
        "avg_current_kt": round(sum(currents) / len(currents), 2) if currents else None,
        "max_current_kt": round(max(currents), 2) if currents else None,
        "high_risk_points": sum(1 for w in waypoints if w.get("safety_level") == "High"),
        "medium_risk_points": sum(1 for w in waypoints if w.get("safety_level") == "Medium"),
        "unknown_weather_points": sum(1 for w in waypoints if w.get("unknown_factors")),
    }


def _port_depth(lat, lon):
    """Indicative depth from the port registry for a port within 30 km, else None."""
    best = min(PORTS, key=lambda p: haversine_km(lat, lon, p["lat"], p["lng"]))
    if haversine_km(lat, lon, best["lat"], best["lng"]) > 30.0:
        return None
    try:
        return {"name": best["name"], "depth_m": float(str(best.get("depth", "")).rstrip("m"))}
    except ValueError:
        return None


def analyze_route(route, *, vessel, speed_kn, draft, departure_epoch, cyclones, start, dest,
                  elapsed_offset_h=0.0, km_offset=0.0, fuel_offset_t=0.0, safe_alt=None):
    """
    Full analysis of one route from one source of truth (voyage_model.simulate).
    Offsets let the analysis continue a voyage whose first part has already been sailed
    (route[0] is then the vessel's position at sea, not a port).
    """
    ref_epoch = departure_epoch + elapsed_offset_h * 3600.0
    sim = simulate(route, vessel, speed_kn, draft, departure_epoch, cyclones, ref_epoch,
                   elapsed_offset_h, km_offset, fuel_offset_t)
    plan, weather, totals = sim["plan"], sim["weather"], sim["totals"]
    start_is_port = elapsed_offset_h == 0.0
    s0, s1 = route[0], route[-1]
    flags = []
    for w in weather:
        w["coast_clearance_km"] = round(clearance_km(w["lat"], w["lon"]), 1)
        flags.append((start_is_port and haversine_km(w["lat"], w["lon"], s0["lat"], s0["lon"]) < PORT_ZONE_KM)
                     or haversine_km(w["lat"], w["lon"], s1["lat"], s1["lon"]) < PORT_ZONE_KM)
    ports = [p for p in ((_port_depth(*start) if start_is_port else None), _port_depth(*dest)) if p]
    draft_chk = route_draft_check(route, draft, clearance_fn=clearance_km, ports=ports,
                                  port_ends=(start_is_port, True), port_zone_km=PORT_ZONE_KM)
    add_depth(weather, draft, flags, draft_chk["conflicts"])
    clear = route_clearance_stats(route)
    safety = _apply_sea_room(calculate_route_safety(weather, vessel), clear)
    hazard = route_hazard_summary(weather, plan, cyclones, ref_epoch)
    year = datetime.fromtimestamp(departure_epoch, timezone.utc).year
    cii = compute_voyage_cii_estimate(vessel, totals["distance_km"], totals["fuel_t"], year)
    cost = voyage_cost(totals["fuel_t"], totals["hours"], vessel)
    land_ok, land_bad = validate_route_land_safety(route)

    safety_score = round(100 - safety.get("route_risk_score", 0), 1)
    entry = {
        "distance_km": round(totals["distance_km"], 1),
        "distance_nm": round(totals["distance_km"] / 1.852, 1),
        "eta_hours": round(totals["hours"], 1),
        "fuel_tons": round(totals["fuel_t"], 1),
        "speed_kn": speed_kn,
        "ordered_speed_kn": speed_kn,
        "mean_sog_kn": totals["mean_sog_kn"],
        "mean_stw_kn": totals["mean_stw_kn"],
        "calm_water_hours": round(elapsed_offset_h + totals["calm_water_hours"], 1),
        "calm_water_fuel_tons": round(fuel_offset_t + totals["calm_water_fuel_t"], 1),
        "weather_effect_hours": round(totals["weather_effect_hours"], 1),
        "weather_extra_fuel_tons": round(totals["weather_effect_fuel_t"], 1),
        "voluntary_reduction_segments": totals["voluntary_reduction_segments"],
        "safety_score": safety_score,
        "route_risk_score": safety.get("route_risk_score"),
        "risk_label": get_risk_label(safety.get("route_risk_score", 0)),
        "departure_time_utc": datetime.fromtimestamp(departure_epoch, timezone.utc).isoformat(),
        "arrival_time_utc": datetime.fromtimestamp(departure_epoch + totals["hours"] * 3600, timezone.utc).isoformat(),
        "min_clearance_km": clear.get("min_clearance_km"),
        "avg_clearance_km": clear.get("avg_clearance_km"),
        "cii_grade": cii.get("grade"),
        "attained_cii": cii.get("attained_cii"),
        "co2_emissions_tons": cii.get("co2_emissions_tons"),
        "cost_usd": cost["total_usd"],
        "cost_breakdown": cost,
        "max_cyclone_risk": hazard["max_cyclone_risk"],
        "hazard_exposure_risk_hours": hazard["hazard_exposure_risk_hours"],
        "gale_exposure_hours": hazard["gale_exposure_hours"],
        "draft_status": draft_chk["status"],
        "draft_conflicts": len(draft_chk["conflicts"]),
        "land_crossings": len(land_bad),
        "land_ok": land_ok,
        "weather_coverage": summarize(weather)["coverage_fraction"],
        "eta_forecast_mismatch_h": totals["eta_forecast_mismatch_h"],
    }
    analysis = {
        "safety": safety,
        "weather_penalty_analysis": penalty_table(sim),
        "weather_stats": _weather_stats(safety.get("waypoints", [])),
        "weather_coverage": summarize(weather),
        "hazard": hazard,
        "plan": plan,
        "performance": totals,
        "draft_check": draft_chk,
        "land_validation": {"water_only": land_ok, "invalid_segments": land_bad[:5],
                            "mask": "Natural Earth 1:50m land polygons (not a navigational chart)"},
    }
    analysis["captain_advisory"] = build_advisory(safety, hazard, entry, safe_alt or {"waypoints": route,
                                                                                      "eta_hours": totals["hours"]},
                                                  start, dest, draft)
    return analysis, entry, cii


_ALERT_ORDER = {"NONE": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}


def build_advisory(safety, hazard, entry, safe_alt, start, dest, draft):
    """Captain advisory for a route, raised by any cyclone exposure on its future segments."""
    adv = generate_safety_recommendations(
        safety, start_lat=start[0], start_lon=start[1], destination_lat=dest[0], destination_lon=dest[1],
        ship_speed_kn=entry["ordered_speed_kn"], ship_draft_m=draft, active_eta_hours=entry["eta_hours"],
        safe_alternative=safe_alt)
    if hazard["severity"] != "NONE":
        seg = hazard["affected_segments"][0]
        adv["cyclone_warning"] = (
            f"{seg['cyclone']}: {len(hazard['affected_segments'])} future segment(s) affected from "
            f"{seg['eta_start_utc'][:16].replace('T', ' ')} UTC; max cyclone risk {hazard['max_cyclone_risk']}/100 "
            f"({hazard['severity']}), {hazard['gale_exposure_hours']} h inside the gale field.")
        target = "HIGH" if hazard["severity"] == "SEVERE" else "MEDIUM"
        if _ALERT_ORDER.get(adv.get("alert_level"), 0) < _ALERT_ORDER[target]:
            adv["alert_level"] = target
        adv["warning_message"] = adv["cyclone_warning"] + " " + adv["warning_message"]
    if entry.get("draft_status") == "CONFLICT":
        adv["alert_level"] = "HIGH"
        adv["warning_message"] = (f"Draft {draft:g} m: gridded depth below draft + UKC at {entry['draft_conflicts']} "
                                  f"location(s) on this route. " + adv["warning_message"])
    return adv


def _composite_risk(e):
    return (e["route_risk_score"] or 0.0) + CYCLONE_RISK_HOURS_WEIGHT * (e["hazard_exposure_risk_hours"] or 0.0)


def feasibility(e):
    reasons = []
    if e["draft_status"] == "CONFLICT":
        reasons.append("gridded depth below draft + UKC")
    if e["max_cyclone_risk"] >= config.REROUTE_SEVERE_RISK:
        reasons.append(f"cyclone risk {e['max_cyclone_risk']:.0f} >= severe threshold {config.REROUTE_SEVERE_RISK:g}")
    if not e["land_ok"]:
        reasons.append("crosses the land mask")
    return reasons


def select_routes(cands):
    """
    cands: list of {"id", "profiles", "entry", ...}. Returns ({slot: candidate}, selection report).
    """
    for c in cands:
        c["infeasible_reasons"] = feasibility(c["entry"])
    feasible = [c for c in cands if not c["infeasible_reasons"]]
    # A land crossing is never acceptable, even as a "least bad" fallback (depth / cyclone
    # infeasibility is reported and the candidates are still shown, flagged).
    water_only = [c for c in cands if c["entry"]["land_ok"]]
    if not water_only:
        raise NoNavigableRoute("No water-only route found: every candidate crosses the coastline mask.")
    pool = feasible or water_only
    tmin = min(c["entry"]["eta_hours"] for c in pool)
    cmin = min(c["entry"]["cost_usd"] for c in pool)
    rmin = min(c["entry"]["route_risk_score"] for c in pool)
    emin = min(c["entry"]["hazard_exposure_risk_hours"] for c in pool)
    for c in water_only:
        e = c["entry"]
        parts = {
            "time": config.SCORE_W_TIME * (e["eta_hours"] / tmin - 1.0) * 100.0,
            "cost": config.SCORE_W_COST * (e["cost_usd"] / cmin - 1.0) * 100.0,
            "risk": config.SCORE_W_RISK * (e["route_risk_score"] - rmin),
            "cyclone": config.SCORE_W_CYCLONE * (e["hazard_exposure_risk_hours"] - emin),
        }
        c["score_parts"] = {k: round(v, 2) for k, v in parts.items()}
        c["score"] = round(sum(parts.values()), 2)
    slots = {
        "fastest": min(pool, key=lambda c: (c["entry"]["eta_hours"], c["entry"]["fuel_tons"])),
        "efficient": min(pool, key=lambda c: (c["entry"]["fuel_tons"], c["entry"]["eta_hours"])),
        "safest": min(pool, key=lambda c: (_composite_risk(c["entry"]), c["entry"]["eta_hours"])),
        "recommended": min(pool, key=lambda c: (c["score"], c["entry"]["eta_hours"])),
    }
    report = {
        "method": ("Candidates from 4 weighted A* searches; labels assigned from computed metrics among feasible "
                   "candidates. Recommended = lowest J = w_time*(T/Tmin-1)*100 + w_cost*(C/Cmin-1)*100 + "
                   "w_risk*(R-Rmin) + w_cyclone*(E-Emin)."),
        "weights": {"w_time": config.SCORE_W_TIME, "w_cost": config.SCORE_W_COST, "w_risk": config.SCORE_W_RISK,
                    "w_cyclone": config.SCORE_W_CYCLONE},
        "safest_metric": f"route risk score + {CYCLONE_RISK_HOURS_WEIGHT} x cyclone risk-hours",
        "feasible_candidates": len(feasible),
        "no_feasible_candidate": not feasible,
        "candidates": [{"id": c["id"], "generated_by": c["profiles"], "eta_hours": c["entry"]["eta_hours"],
                        "fuel_tons": c["entry"]["fuel_tons"], "cost_usd": c["entry"]["cost_usd"],
                        "route_risk_score": c["entry"]["route_risk_score"],
                        "cyclone_risk_hours": c["entry"]["hazard_exposure_risk_hours"],
                        "max_cyclone_risk": c["entry"]["max_cyclone_risk"],
                        "draft_status": c["entry"]["draft_status"], "score": c.get("score"),
                        "score_parts": c.get("score_parts"), "infeasible_reasons": c["infeasible_reasons"],
                        "labels": [s for s, sc in slots.items() if sc is c]} for c in cands],
    }
    return slots, report


def _same(a, b):
    return len(a) == len(b) and all(abs(p["lat"] - q["lat"]) < 1e-4 and abs(p["lon"] - q["lon"]) < 1e-4
                                    for p, q in zip(a, b))


def _explanations(vessel, speed, draft, cands, slots, weather_by_node, meta):
    """Per-request, factual statements of what the vessel parameters changed."""
    layer = _get_layer()
    blocked = sum(1 for u, nbrs in layer["adj"].items() for v, *_, depth in nbrs
                  if u < v and bathymetry.edge_blocked(depth, draft))
    sev = [weather_severity(w, vessel) for w in (weather_by_node or {}).values()]
    sev = [s for s in sev if s is not None]
    worst = max(sev) if sev else None
    node_total = len(weather_by_node or {})
    node_with = sum(1 for w in (weather_by_node or {}).values() if w.get("fields_available"))
    msgs = [
        f"All alternatives sail at the ordered {speed:g} kn through the water; ETA differences come from "
        f"track length, currents and weather speed loss, not from different speed settings. The speed also "
        f"sets WHEN each point is reached, so forecasts and cyclone positions are read at different times "
        f"for different speeds.",
        f"Search edge costs used forecast data at {node_with} of {node_total} corridor nodes"
        + ("." if node_with == node_total else " (nodes without data get no weather term; see data status)."),
        f"Draft {draft:g} m needs {required_depth_m(draft):.1f} m of water in open sea "
        f"({required_depth_m(draft, 3.0, 100.0):.1f} m in the Malacca/Singapore straits). "
        + (f"{blocked} routing-graph edge(s) are excluded as too shallow for this draft."
           if blocked else "No routing-graph edge is too shallow for this draft, so draft did not change the tracks."),
        (f"{vessel['label']} limits: Hs {vessel['hs_limit_m']:g} m, wind {vessel['wind_limit_kt']:g} kt. "
         + (f"Worst forecast along the voyage corridor reaches {worst * 100:.0f}% of a limit"
            + (" - heavy-weather costs pushed the searches away from those areas." if worst >= 0.6 else
               ", below the 60% at which the weather cost starts, so weather limits did not change the tracks.")
            if worst is not None else "No forecast available for the corridor: weather limits were not applied.")),
        "Ship type always changes fuel, CO2, cost and the CII reference line; it changes the track only through "
        "draft (vs gridded depth) and weather limits (vs forecast sea state).",
    ]
    if any(m["method"] == "corridor_fallback" for m in meta.values()):
        msgs.append("At least one search found no path (e.g. too shallow everywhere); its candidate is the fixed "
                    "corridor path, which is not draft-checked by the search and is shown with its depth conflicts.")
    same = [f"{a} = {b}" for i, a in enumerate(SLOTS) for b in SLOTS[i + 1:] if slots[a] is slots[b]]
    if same:
        msgs.append("Same track under several labels: " + ", ".join(same) + ".")
    return msgs


def port_access(start, dest):
    """Ports whose coordinate is not on open water (e.g. river ports): the inland transit is excluded."""
    from routing_engine.engine import snap_to_water
    out = []
    for role, (lat, lon) in (("origin", start), ("destination", dest)):
        s = snap_to_water(lat, lon)
        d = haversine_km(lat, lon, s[0], s[1])
        if d > 10.0:
            p = _port_depth(lat, lon) or {}
            out.append({"role": role, "port": p.get("name"), "excluded_straight_line_km": round(d, 1),
                        "route_starts_at" if role == "origin" else "route_ends_at": {"lat": s[0], "lon": s[1]},
                        "note": (f"{p.get('name') or role} lies {d:.0f} km (straight line) from open water in the 1:50m "
                                 "land mask (river / estuary port): that inland transit is NOT included in distance, "
                                 "ETA, fuel or the depth check - add river pilotage separately.")})
    return out


def overall_data_mode(weather_status, cyc_status):
    # fresh cached forecasts (retrieved within the TTL) count as current data; the badge still says CACHED
    modes = {"LIVE" if weather_status["mode"] == "CACHED" else weather_status["mode"], cyc_status["mode"]}
    if config.DEMO_MODE:
        return "DEMO"
    if modes == {"LIVE"}:
        return "LIVE"
    if modes <= {"LIVE", "IDLE"}:
        return "STARTING"           # a source has not been queried yet: not claimed as live
    if modes <= {"OFFLINE"}:
        return "OFFLINE"
    return "DEGRADED"


def calculate_route(request):
    """Plan one voyage: search candidate tracks, analyse each distinct one and label the four slots.

    request is a RouteRequest (routes/schemas.py). Steps: resolve the vessel class (+ overrides) and
    check speed / draft against it; run the weighted A* variants with the forecast and active cyclones;
    analyse every distinct geometry once (forecast at each waypoint ETA, safety, fuel, CII); then
    select recommended / safest / fastest / fuel-efficient from the metrics. Returns the
    RouteResponse dict.

    Raises InputError (vessel or operating limits) and NoNavigableRoute (every candidate crosses
    the land mask), both HTTP 422; LandMaskUnavailable propagates (HTTP 503).
    """
    t_start = time.time()
    try:
        vessel = resolve(request.ship_type, getattr(request, "vessel_overrides", None))
    except VesselError as e:
        raise InputError(str(e))
    errors = validate_operating(vessel, request.speed, request.draft)
    if errors:
        raise InputError("; ".join(errors))
    speed, draft = float(request.speed), float(request.draft)
    departure = request.departure_time or datetime.now(timezone.utc)
    dep_epoch = departure.timestamp()
    priority = PRIORITY_ALIASES.get((request.priority or "recommended").lower(), (request.priority or "recommended").lower())
    if priority not in SLOTS:
        priority = "recommended"
    start = (request.start_lat, request.start_lon)
    dest = (request.destination_lat, request.destination_lon)
    cyclones = get_active_cyclones()

    # 1. candidate generation
    t_wx = time.time()
    node_wx = forecast_node_weather(start[0], start[1], speed, dep_epoch, dest[0], dest[1])
    hazard = {"cyclones": cyclones, "departure_epoch": dep_epoch} if cyclones else None
    t_search = time.time()
    variants, meta = plan_route_variants(start[0], start[1], dest[0], dest[1], speed, node_wx, hazard,
                                         vessel=vessel, draft_m=draft, with_meta=True)
    t_analysis = time.time()

    # 2. analyse each distinct geometry once
    cands = []
    for prof in ROUTE_PROFILES:
        route = variants[prof]
        match = next((c for c in cands if _same(c["route"], route)), None)
        if match:
            match["profiles"].append(prof)
            continue
        cands.append({"id": f"C{len(cands) + 1}", "profiles": [prof], "route": route})
    common = dict(vessel=vessel, speed_kn=speed, draft=draft, departure_epoch=dep_epoch, cyclones=cyclones,
                  start=start, dest=dest)
    for c in cands:
        c["analysis"], c["entry"], c["cii"] = analyze_route(c["route"], **common)

    # 3. labels from metrics
    slots, report = select_routes(cands)
    safe_alt = {"waypoints": slots["safest"]["route"], "eta_hours": slots["safest"]["entry"]["eta_hours"]}
    route_analyses, priority_metrics, cii_comparison, routes = {}, {}, {}, {}
    for slot in SLOTS:
        c = slots[slot]
        analysis = dict(c["analysis"])
        analysis["captain_advisory"] = build_advisory(analysis["safety"], analysis["hazard"], c["entry"], safe_alt,
                                                      start, dest, draft)
        route_analyses[slot] = analysis
        priority_metrics[slot] = dict(c["entry"], candidate_id=c["id"], generated_by=c["profiles"],
                                      score=c["score"], infeasible_reasons=c["infeasible_reasons"],
                                      same_track_as=[s for s in SLOTS if s != slot and slots[s] is c])
        cii_comparison[slot] = c["cii"]
        routes[slot] = c["route"]

    active = route_analyses[priority]
    active_m = priority_metrics[priority]
    active_cii = cii_comparison[priority]
    wx_status = get_weather_status()
    cyc_status = hazard_status()
    cii_str = (f"{active_cii['attained_cii']} (indicative {active_cii['grade']})" if active_cii.get("grade")
               else ("Unavailable" if active_cii.get("attained_cii") is None else f"{active_cii['attained_cii']}"))
    timings = {"forecast_nodes_ms": round((t_search - t_wx) * 1000), "search_ms": round((t_analysis - t_search) * 1000),
               "analysis_ms": round((time.time() - t_analysis) * 1000)}
    return {
        "computation_status": "COMPUTED",
        "computation_time_ms": int((time.time() - t_start) * 1000),
        "timings_ms": timings,

        "recommended_route": routes["recommended"],
        "safest_route": routes["safest"],
        "fastest_route": routes["fastest"],
        "fuel_efficient_route": routes["efficient"],

        "distance_km": active_m["distance_km"],
        "fuel": active_m["fuel_tons"],
        "eta": active_m["eta_hours"],
        "safety": active_m["safety_score"],
        "cii": cii_str,
        "risk": active_m["risk_label"],
        "priority": priority,

        "priority_metrics": priority_metrics,
        "cii_details": active_cii,
        "cii_comparison": cii_comparison,
        "weather_penalty_analysis": active["weather_penalty_analysis"],
        "recommended_safety": route_analyses["recommended"]["safety"],
        "safest_safety": route_analyses["safest"]["safety"],
        "fastest_safety": route_analyses["fastest"]["safety"],
        "efficient_safety": route_analyses["efficient"]["safety"],
        "captain_advisory": active["captain_advisory"],
        "route_analyses": route_analyses,
        "selection": report,
        "candidate_routes": [{"id": c["id"], "generated_by": c["profiles"], "route": c["route"],
                              "labels": [s for s in SLOTS if slots[s] is c],
                              "metrics": {k: c["entry"][k] for k in ("distance_km", "eta_hours", "fuel_tons", "cost_usd",
                                                                     "safety_score", "route_risk_score",
                                                                     "max_cyclone_risk", "draft_status",
                                                                     "avg_clearance_km", "co2_emissions_tons")},
                              "score": c.get("score"), "infeasible_reasons": c["infeasible_reasons"]} for c in cands],
        "search_meta": meta,
        "explanations": _explanations(vessel, speed, draft, cands, slots, node_wx, meta)
                        + [x["note"] for x in port_access(start, dest)],
        "port_access": port_access(start, dest),
        "weather_status": wx_status,
        "weather_mode": "forecast_at_eta",
        "data_status": {"mode": overall_data_mode(wx_status, cyc_status), "weather": wx_status["mode"],
                        "cyclones": cyc_status["mode"], "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                        "route_weather_coverage": active["weather_coverage"]},
        "departure_time_utc": departure.isoformat(),
        "vessel": dict(vessel, ordered_speed_kn=speed, draft_m=draft,
                       required_depth_open_sea_m=required_depth_m(draft)),
        "cyclones": [public_view(c) for c in cyclones],
        "hazard_status": cyc_status,
        "land_safety_validation": {
            "all_routes_100_percent_water": all(c["entry"]["land_ok"] for c in cands),
            "mask": "Natural Earth 1:50m land polygons (not a navigational chart)",
            **{f"{s}_is_safe": priority_metrics[s]["land_ok"] for s in SLOTS},
        },
        "route_validity": route_validity(active_m, active["draft_check"], report),
        "data_provenance": data_provenance(active["weather_coverage"], cyc_status),
        "demo_mode": config.DEMO_MODE,
        "disclaimer": DISCLAIMER,
    }


def route_validity(entry, draft_chk, report):
    """
    What was and was not verified for the active route. 'INDICATIVE_PASS' is the best status a
    prototype can give: open-water checks passed; it is never a navigational clearance.
    """
    problems = feasibility(entry)
    unknown = []
    if draft_chk.get("status") == "UNVERIFIED":
        unknown.append("depth: no verifiable bathymetry on this route (unknown depth is NOT treated as safe)")
    elif (draft_chk.get("unverified_km") or 0) > 0:
        unknown.append(f"depth: {draft_chk['unverified_km']:.0f} km unverified (port approaches / narrow waters / "
                       f"near-shore / no data)")
    if any(p.get("insufficient_ukc") for p in draft_chk.get("port_depth_checks", [])):
        problems.append("port registry depth below draft + port UKC")
    return {
        "status": "NOT_ACCEPTABLE" if problems else "INDICATIVE_PASS",
        "problems": problems,
        "unverified": unknown,
        "water_only": entry["land_ok"],
        "draft_status": entry["draft_status"],
        "no_feasible_candidate": report.get("no_feasible_candidate", False),
        "note": "Indicative checks only (1:50m coastline, gridded depth): not a substitute for ENC / passage planning.",
    }


def data_provenance(weather_coverage, cyc_status):
    """Classification of every input the route used: live model / cached / stale / synthetic / unavailable."""
    by = (weather_coverage or {}).get("by_source", {})
    return {
        "weather": {
            "live_model_points": by.get("forecast", 0) + by.get("forecast_partial", 0),
            "cached_points": by.get("cached_forecast", 0),
            "stale_expired_points": by.get("stale_expired", 0),
            "synthetic_points": by.get("demo", 0),
            "unavailable_points": by.get("unavailable", 0) + by.get("beyond_horizon", 0),
            "nature": "numerical model output (analysis + forecast), not measurements",
        },
        "cyclones": {"mode": cyc_status.get("mode"), "incomplete": cyc_status.get("incomplete", False),
                     "data_quality_counts": cyc_status.get("data_quality_counts", {})},
        "estimated": ["speed loss", "ETA", "fuel", "CO2", "CII (indicative)", "cost", "safety score"],
        "demo_mode": config.DEMO_MODE,
    }
