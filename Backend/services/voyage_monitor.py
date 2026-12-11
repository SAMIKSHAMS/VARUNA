"""
Dynamic rerouting: monitor a voyage in progress and reroute when hazards appear.

CURRENT ROUTE -> the same voyage plan the dashboard shows (voyage_model via analyze_route) gives
the vessel's elapsed time, sailed distance and fuel at waypoint i
-> latest forecast + cyclone hazards -> inspect FUTURE segments at their ETAs
-> hazard detected? -> alternatives from the current position:
     * 4 candidate searches re-run to the destination (cyclone-, weather- and draft-aware)
     * slow steaming on the current track (lets a moving storm clear ahead; never below the
       vessel's minimum speed)
     * ports of refuge (nearest three)
-> every candidate evaluated with the same pipeline (distance, ETA, fuel, cost, safety,
   cyclone exposure per segment at its ETA, gridded depth)
-> decision rules (thresholds in services/config.py):
     SEVERE (max cyclone risk >= REROUTE_SEVERE_RISK): take the alternative to the destination
       that is acceptable (max risk below the threshold, no depth conflict) and cuts exposure by
       >= REROUTE_MIN_EXPOSURE_CUT, preferring ETA increase <= REROUTE_MAX_ETA_INCREASE; else
       divert to an acceptable port of refuge; else the option with least exposure; else none.
     MILD: reroute only if a near-free detour (ETA +<= MILD_REROUTE_MAX_ETA_INCREASE) cuts
       exposure by >= REROUTE_MIN_EXPOSURE_CUT; otherwise continue and monitor.
     WEATHER-ONLY (no cyclone, but forecast Hs / wind reach the vessel's limits on the remaining
       route): reroute if an alternative cuts the hours sailed at/above the limits by
       >= WEATHER_REROUTE_MIN_CUT within WEATHER_REROUTE_MAX_ETA_INCREASE; otherwise advise.
     NONE: continue.
Anti-oscillation: a re-planned track within REROUTE_SAME_TRACK_KM (Hausdorff) of the current
remaining track is the same route and is never "chosen"; every switch needs a real improvement.
Sailed history: the client sends `progress` (elapsed hours and fuel at current_index, from the
plan in force while that part was sailed), so speed changes and earlier reroutes are not
re-estimated at today's speed. Sailed distance is always recomputed from the route geometry.
Distance / ETA / fuel / cost of the new voyage are totals (sailed part + new remaining part).
"""
import math
import time
from datetime import datetime, timezone

import shapely
from shapely.geometry import LineString

from services import config
from services.cyclone_service import get_active_cyclones, public_view
from services.route_plan import haversine_km
from services.routing_service import ENGINE_PROFILE, analyze_route
from services.vessel_profiles import resolve
from routing_engine.engine import forecast_node_weather, plan_route_variants, validate_route_land_safety
from safety_engine.safe_ports import SAFE_PORTS

API_NAME = {"recommended": "recommended", "safest": "safest", "fastest": "fastest", "fuel_efficient": "efficient"}
SLOW_FACTORS = (0.75, 0.6)


def track_deviation_km(a, b):
    """Hausdorff distance between two tracks (km, local equirectangular projection, densified)."""
    lat0 = math.radians(sum(p["lat"] for p in a + b) / len(a + b))
    proj = lambda r: LineString([(p["lon"] * math.cos(lat0), p["lat"]) for p in r])
    return float(shapely.hausdorff_distance(proj(a), proj(b), densify=0.05)) * 111.2


def _same_track(a, b, tol_km=None):
    tol_km = config.REROUTE_SAME_TRACK_KM if tol_km is None else tol_km
    if len(a) < 2 or len(b) < 2:
        return False
    return track_deviation_km(a, b) < tol_km


def limit_exceedance_hours(analysis):
    """Hours sailed on segments where forecast Hs or wind reach the vessel's operating limits."""
    segs = analysis["plan"]["segments"]
    rows = (analysis.get("weather_penalty_analysis") or {}).get("segments", [])
    return round(sum(s["duration_h"] for s, r in zip(segs, rows) if r.get("limit_exceeded")), 2)


def _sailed_km(route, i):
    return sum(haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(route[:i], route[1:i + 1]))


def _slim(c):
    out = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in c.items()
           if k not in ("analysis", "entry", "cii", "target_pos")}
    e = c["entry"]
    out.update(safety_score=e["safety_score"], fuel_tons_total=e["fuel_tons"], eta_hours_total=e["eta_hours"],
               distance_km_total=e["distance_km"], cost_usd_total=e["cost_usd"], draft_status=e["draft_status"])
    return out


def monitor_voyage(route, current_index, departure_epoch, service_speed_kn, draft, ship_type, priority,
                   destination, destination_name=None, auto_reroute=True, speed_factor=1.0, vessel_overrides=None,
                   progress=None):
    """
    route: the exact active route (list of {lat, lon}); current_index: waypoint reached.
    service_speed_kn: ordered speed of the voyage; speed_factor: multiplier in force (slow steaming).
    progress: optional {"elapsed_h", "sailed_fuel_t"} actually accumulated up to current_index.
    """
    t0 = time.time()
    vessel = resolve(ship_type, vessel_overrides)
    priority = priority if priority in ENGINE_PROFILE else "recommended"
    cur_speed = max(vessel["min_speed_kn"], service_speed_kn * speed_factor)
    i = max(0, min(int(current_index), len(route) - 2))
    start = (route[0]["lat"], route[0]["lon"])
    cyclones = get_active_cyclones()
    base = dict(vessel=vessel, draft=draft, departure_epoch=departure_epoch, cyclones=cyclones, start=start,
                dest=destination)

    # ---- position and sailed history at waypoint i
    if progress is not None:
        # history as actually sailed (earlier speeds / reroutes): never re-estimated at today's speed
        here = {"lat": route[i]["lat"], "lon": route[i]["lon"]}
        elapsed_h, sailed_fuel = float(progress["elapsed_h"]), float(progress["sailed_fuel_t"])
        sailed_km = _sailed_km(route, i)
        history_source = "client_progress"
    else:
        # backwards-compatible fallback: replay the whole route at the CURRENT speed (exact only
        # for a voyage sailed at constant speed on this route)
        full, _, _ = analyze_route(route, speed_kn=cur_speed, **base)
        here = full["plan"]["waypoints"][i]
        elapsed_h, sailed_km, sailed_fuel = here["eta_hours"], here["cum_km"], here.get("cum_fuel_t", 0.0)
        history_source = "replayed_at_current_speed"
    sim_epoch = departure_epoch + elapsed_h * 3600.0
    remaining = route[i:]
    common = dict(base, elapsed_offset_h=elapsed_h, km_offset=sailed_km, fuel_offset_t=sailed_fuel)

    # ---- 1. detection on the future segments of the CURRENT route
    cur_analysis, cur_entry, cur_cii = analyze_route(remaining, speed_kn=cur_speed, **common)
    t_detect = time.time()
    hz = cur_analysis["hazard"]
    high_wx = sum(1 for w in cur_analysis["safety"]["waypoints"][1:] if w.get("safety_level") == "High")
    cur_wx_h = limit_exceedance_hours(cur_analysis)
    weather_hazard = hz["severity"] == "NONE" and cur_wx_h > 0
    detected = hz["severity"] != "NONE" or high_wx > 0 or cur_wx_h > 0
    cur_rem_h = cur_entry["eta_hours"] - elapsed_h
    cur_rem_km = cur_entry["distance_km"] - sailed_km

    response = {
        "position": {"index": i, "lat": here["lat"], "lon": here["lon"], "elapsed_h": round(elapsed_h, 2),
                     "sailed_km": round(sailed_km, 1), "sailed_fuel_t": round(sailed_fuel, 1),
                     "history_source": history_source,
                     "sim_time_utc": datetime.fromtimestamp(sim_epoch, timezone.utc).isoformat()},
        "detection": {
            "hazard_detected": detected,
            "hazard_type": ("cyclone" if hz["severity"] != "NONE" else "weather_limits" if cur_wx_h > 0
                            else "high_risk_waypoints" if high_wx else "none"),
            "weather_limit_exceedance_hours": cur_wx_h,
            "severity": hz["severity"],
            "max_cyclone_risk": hz["max_cyclone_risk"],
            "hazard_exposure_risk_hours": hz["hazard_exposure_risk_hours"],
            "gale_exposure_hours": hz["gale_exposure_hours"],
            "min_cyclone_distance_km": hz["min_cyclone_distance_km"],
            "high_risk_weather_waypoints": high_wx,
            "affected_segments": [dict(s, segment=s["segment"] + i, from_wp=s["from_wp"] + i, to_wp=s["to_wp"] + i)
                                  for s in hz["affected_segments"]],
            "future_segments_checked": len(remaining) - 1,
        },
        "cyclones": [public_view(c) for c in cyclones],
        "thresholds": {"detect_risk": config.HAZARD_DETECT_RISK, "severe_risk": config.REROUTE_SEVERE_RISK,
                       "min_exposure_cut": config.REROUTE_MIN_EXPOSURE_CUT,
                       "max_eta_increase": config.REROUTE_MAX_ETA_INCREASE,
                       "mild_max_eta_increase": config.MILD_REROUTE_MAX_ETA_INCREASE,
                       "weather_min_cut": config.WEATHER_REROUTE_MIN_CUT,
                       "weather_max_eta_increase": config.WEATHER_REROUTE_MAX_ETA_INCREASE,
                       "same_track_km": config.REROUTE_SAME_TRACK_KM},
        "current": {"entry": cur_entry, "cii": cur_cii, "speed_kn": cur_speed,
                    "remaining_km": round(cur_rem_km, 1), "remaining_h": round(cur_rem_h, 1),
                    "analysis_hazard": hz, "remaining_analysis": cur_analysis},
        "alternatives": [],
        "decision": {"action": "CONTINUE", "reason": "No hazard on the remaining route.", "severity": hz["severity"]},
    }
    if not detected:
        response["timings_ms"] = {"detection": round((t_detect - t0) * 1000), "alternatives": 0, "evaluation": 0,
                                  "total": round((time.time() - t0) * 1000)}
        return response

    # ---- 2. alternatives from the current position
    pos = (here["lat"], here["lon"])
    hazard = {"cyclones": cyclones, "departure_epoch": sim_epoch}
    node_wx = forecast_node_weather(pos[0], pos[1], cur_speed, sim_epoch, destination[0], destination[1])
    candidates = []
    variants = plan_route_variants(pos[0], pos[1], destination[0], destination[1], cur_speed, node_wx, hazard,
                                   vessel=vessel, draft_m=draft)
    for prof, r in variants.items():
        candidates.append({"name": f"re-plan: {API_NAME[prof]}", "profile": prof, "target": destination_name or "destination",
                           "target_pos": destination, "route": r, "kind": "reroute", "speed_factor": speed_factor})
    for f in SLOW_FACTORS:
        sf = speed_factor * f
        if service_speed_kn * sf < vessel["min_speed_kn"] - 1e-6:
            continue
        candidates.append({"name": f"slow steam {int(f * 100)}% on current track", "profile": ENGINE_PROFILE[priority],
                           "target": destination_name or "destination", "target_pos": destination, "route": remaining,
                           "kind": "slow_steam", "speed_factor": sf})
    for port in sorted(SAFE_PORTS, key=lambda p: haversine_km(pos[0], pos[1], p["lat"], p["lon"]))[:3]:
        if haversine_km(port["lat"], port["lon"], destination[0], destination[1]) < 50:
            continue
        r = plan_route_variants(pos[0], pos[1], port["lat"], port["lon"], cur_speed, node_wx, hazard,
                                profiles=["safest"], vessel=vessel, draft_m=draft)["safest"]
        candidates.append({"name": f"divert: {port['name']}", "profile": "safest", "target": port["name"],
                           "target_pos": (port["lat"], port["lon"]), "route": r, "kind": "divert", "speed_factor": speed_factor})
    t_alt = time.time()

    # ---- 3. evaluate every candidate with the same pipeline
    cur_exp = hz["hazard_exposure_risk_hours"]
    evaluated = []
    for c in candidates:
        if not validate_route_land_safety(c["route"])[0]:
            continue
        spd = max(vessel["min_speed_kn"], service_speed_kn * c["speed_factor"])
        a, e, cii = analyze_route(c["route"], speed_kn=spd, **dict(common, dest=c["target_pos"]))
        exp = a["hazard"]["hazard_exposure_risk_hours"]
        wx_h = limit_exceedance_hours(a)
        rem_h, rem_km = e["eta_hours"] - elapsed_h, e["distance_km"] - sailed_km
        evaluated.append({
            **{k: c[k] for k in ("name", "profile", "target", "target_pos", "kind", "speed_factor")},
            "route": c["route"], "analysis": a, "entry": e, "cii": cii, "speed_kn": spd,
            "remaining_km": round(rem_km, 1), "remaining_h": round(rem_h, 1),
            "max_cyclone_risk": a["hazard"]["max_cyclone_risk"],
            "hazard_exposure_risk_hours": exp,
            "gale_exposure_hours": a["hazard"]["gale_exposure_hours"],
            "min_cyclone_distance_km": a["hazard"]["min_cyclone_distance_km"],
            "exposure_cut": (1.0 - exp / cur_exp) if cur_exp > 0 else 0.0,
            "weather_limit_exceedance_hours": wx_h,
            "weather_cut": (1.0 - wx_h / cur_wx_h) if cur_wx_h > 0 else 0.0,
            "eta_increase": (rem_h - cur_rem_h) / cur_rem_h if cur_rem_h > 0 else 0.0,
            "distance_increase": (rem_km - cur_rem_km) / cur_rem_km if cur_rem_km > 0 else 0.0,
            "acceptable": (a["hazard"]["max_cyclone_risk"] < config.REROUTE_SEVERE_RISK
                           and e["draft_status"] != "CONFLICT" and e["land_ok"]),
            "same_as_current": c["kind"] == "reroute" and _same_track(c["route"], remaining),
        })
    t_eval = time.time()

    # ---- 4. decision
    severe = hz["max_cyclone_risk"] >= config.REROUTE_SEVERE_RISK
    to_dest = [c for c in evaluated if c["kind"] in ("reroute", "slow_steam") and not c["same_as_current"]]
    diverts = [c for c in evaluated if c["kind"] == "divert"]
    chosen, action, reason = None, "ADVISE", ""

    def pick(pool):
        return min(pool, key=lambda c: (round(c["hazard_exposure_risk_hours"], 1), c["remaining_h"]))

    if severe:
        ok = [c for c in to_dest if c["acceptable"] and c["exposure_cut"] >= config.REROUTE_MIN_EXPOSURE_CUT]
        within = [c for c in ok if c["eta_increase"] <= config.REROUTE_MAX_ETA_INCREASE]
        if within or ok:
            chosen = pick(within or ok)
            reason = (f"Severe hazard: current route reaches cyclone risk {hz['max_cyclone_risk']}/100 "
                      f"({hz['gale_exposure_hours']} h in the gale field). '{chosen['name']}' cuts exposure by "
                      f"{chosen['exposure_cut'] * 100:.0f}% (max risk {chosen['max_cyclone_risk']}) for "
                      f"{chosen['eta_increase'] * 100:+.1f}% remaining ETA"
                      + ("" if within else " - beyond the ETA limit, accepted for safety") + ".")
        else:
            safe_div = [c for c in diverts if c["acceptable"]]
            if safe_div:
                chosen = pick(safe_div)
                reason = (f"Severe hazard and no acceptable way to the destination (all options keep risk >= "
                          f"{config.REROUTE_SEVERE_RISK:g}): divert to port of refuge {chosen['target']}.")
            else:
                best = min(to_dest + diverts, key=lambda c: c["hazard_exposure_risk_hours"], default=None)
                if best and best["hazard_exposure_risk_hours"] < cur_exp:
                    chosen = best
                    reason = (f"Severe hazard and NO fully safe option; '{best['name']}' minimises exposure "
                              f"({best['exposure_cut'] * 100:.0f}% lower) but still reaches risk "
                              f"{best['max_cyclone_risk']}. Monitor closely; consider heaving-to.")
                else:
                    reason = "Severe hazard but no alternative reduces exposure: heave-to / speed guidance required."
    elif weather_hazard:
        better = [c for c in to_dest if c["acceptable"] and c["weather_cut"] >= config.WEATHER_REROUTE_MIN_CUT
                  and c["eta_increase"] <= config.WEATHER_REROUTE_MAX_ETA_INCREASE]
        if better:
            chosen = min(better, key=lambda c: (c["weather_limit_exceedance_hours"], c["remaining_h"]))
            reason = (f"Weather hazard (no cyclone): the remaining route spends {cur_wx_h:.1f} h at or above the "
                      f"{vessel['label']} limits (Hs {vessel['hs_limit_m']:g} m / wind {vessel['wind_limit_kt']:g} kt). "
                      f"'{chosen['name']}' cuts that to {chosen['weather_limit_exceedance_hours']:.1f} h for "
                      f"{chosen['eta_increase'] * 100:+.1f}% remaining ETA.")
        else:
            reason = (f"Weather hazard (no cyclone): {cur_wx_h:.1f} h at or above the vessel's sea-state limits ahead; "
                      f"no alternative cuts that by >= {config.WEATHER_REROUTE_MIN_CUT * 100:.0f}% within "
                      f"+{config.WEATHER_REROUTE_MAX_ETA_INCREASE * 100:.0f}% ETA. Continue with caution "
                      f"(advisory speed {cur_analysis['captain_advisory']['recommended_speed']}).")
    else:
        cheap = [c for c in to_dest if c["acceptable"] and c["exposure_cut"] >= config.REROUTE_MIN_EXPOSURE_CUT
                 and c["eta_increase"] <= config.MILD_REROUTE_MAX_ETA_INCREASE]
        if cheap:
            chosen = pick(cheap)
            reason = (f"Mild hazard (max cyclone risk {hz['max_cyclone_risk']}/100): '{chosen['name']}' removes "
                      f"{chosen['exposure_cut'] * 100:.0f}% of the exposure for only {chosen['eta_increase'] * 100:+.1f}% ETA.")
        else:
            reason = (f"Mild hazard: max cyclone risk {hz['max_cyclone_risk']}/100 on {len(hz['affected_segments'])} future "
                      f"segment(s), outside the gale field. No near-free detour, so continue and monitor."
                      if hz["severity"] != "NONE" else
                      f"{high_wx} high-risk weather waypoint(s) ahead, no cyclone. Continue with caution "
                      f"(advisory speed {cur_analysis['captain_advisory']['recommended_speed']}).")

    if chosen is not None:
        action = {"reroute": "REROUTE", "slow_steam": "SLOW_STEAM", "divert": "DIVERT_TO_PORT"}[chosen["kind"]]
        if not auto_reroute:
            reason += " (auto-reroute disabled: recommendation only)"

    response["alternatives"] = [_slim(c) | {"chosen": c is chosen} for c in evaluated]
    response["decision"] = {"action": action, "reason": reason, "severity": hz["severity"],
                            "chosen": chosen["name"] if chosen else None}

    if chosen is not None and auto_reroute:
        e = chosen["entry"]
        response["new_voyage"] = {
            "action": action, "priority": priority, "rejoin_index": i,
            "speed_factor": chosen["speed_factor"], "speed_kn": chosen["speed_kn"],
            "remaining_route": chosen["route"],          # starts at the vessel's current position
            "remaining_analysis": chosen["analysis"],    # cum_km / ETA / fuel continue from the sailed part
            "metrics": e,                                # voyage totals: sailed + new remaining
            "cii": chosen["cii"],
            "destination": {"lat": chosen["target_pos"][0], "lon": chosen["target_pos"][1], "name": chosen["target"]},
            "comparison": {k: [cur_entry[k], e[k]] for k in (
                "distance_km", "eta_hours", "fuel_tons", "cost_usd", "safety_score", "max_cyclone_risk",
                "hazard_exposure_risk_hours", "gale_exposure_hours", "co2_emissions_tons", "attained_cii")}
                          | {"weather_limit_exceedance_hours": [cur_wx_h, chosen["weather_limit_exceedance_hours"]]},
        }
    response["timings_ms"] = {"detection": round((t_detect - t0) * 1000), "alternatives": round((t_alt - t_detect) * 1000),
                              "evaluation": round((t_eval - t_alt) * 1000), "total": round((time.time() - t0) * 1000)}
    return response
