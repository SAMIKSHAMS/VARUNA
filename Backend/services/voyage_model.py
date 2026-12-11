"""
Voyage performance model: the single source of truth for speed, ETA, fuel and the
weather each waypoint sees. The dashboard, route alternatives, the voyage simulator and
dynamic rerouting all use simulate().

Speeds (knots)
  ordered speed  = operating speed through the water chosen by the user (input, validated per vessel)
  STW            = speed through water actually made on a segment
  SOG            = STW + current component along the track (what sets the ETA)
  (the simulator's 1x/2x/5x is animation playback speed only - it changes nothing here)

Per segment, with forecast weather at the segment's ETA (mean of its two waypoints):
  1. Added resistance in waves m = compute_weather_penalty(Hs, wave direction, course)  (>= 1;
     prototype model, largest in head seas).
  2. Involuntary speed loss at constant engine power (P ~ m * v^3):  STW = v_ordered * m^(-1/3);
     fuel rate stays at the ordered-speed rate.
  3. Voluntary speed reduction: if Hs >= vessel hs_limit_m or wind >= wind_limit_kt, the master is
     assumed to slow to HEAVY_WEATHER_SPEED_FACTOR x ordered speed (if that is slower); the engine
     then needs m * (STW / v_ref)^3 of reference power.
  4. SOG = STW + current along track (floored at MIN_SOG_KN). Hours = distance / SOG.
  5. Fuel (t) = hours / 24 x [ME_ref x (power ratio) x (draft / design draft)^(2/3) + AUX]
     - cube law in speed: an approximation valid near service speed;
     - Admiralty 2/3 law in displacement, with displacement taken proportional to draft
       (wall-sided-hull assumption; overstates the effect at light ballast drafts).
  Missing weather (beyond the forecast horizon / no data) -> calm water, no current, flagged.

ETA <-> forecast coupling: weather depends on ETA and ETA on weather, so the plan is iterated:
ordered-speed ETAs -> forecast -> speeds -> ETAs -> forecast re-read at those ETAs (cached series,
no new API calls) -> final speeds and ETAs. The remaining mismatch between the hour the forecast
was read for and the final ETA is reported (eta_forecast_mismatch_h).
"""
import math

from services import config
from services.route_plan import build_plan, bearing_deg
from services.weather_service import get_route_forecast_batch
from services.hazard_engine import annotate_weather
from routing_engine.weather_penalty import compute_weather_penalty, wrapped_relative_angle

ITERATIONS = 2


def draft_factor(vessel, draft_m):
    return math.pow(max(0.2, draft_m / vessel["design_draft_m"]), 2.0 / 3.0)


def me_fuel_tpd(vessel, stw_kn, draft_m, resistance_mult=1.0):
    """Main-engine fuel (t/day) to make `stw_kn` through water with added resistance `resistance_mult`."""
    return (vessel["me_fuel_tpd_at_ref"] * math.pow(max(stw_kn, 0.0) / vessel["ref_speed_kn"], 3.0)
            * resistance_mult * draft_factor(vessel, draft_m))


def calm_water_fuel_t(vessel, distance_km, speed_kn, draft_m):
    hours = distance_km / (speed_kn * 1.852)
    return hours / 24.0 * (me_fuel_tpd(vessel, speed_kn, draft_m) + vessel["aux_fuel_tpd"])


def _avg(a, b):
    vals = [v for v in (a, b) if v is not None]
    return sum(vals) / len(vals) if vals else None


def _first(a, b):
    return a if a is not None else b


def sea_aspect(rel):
    if rel <= 30.0:
        return "Head seas"
    if rel <= 65.0:
        return "Bow quartering"
    if rel <= 115.0:
        return "Beam seas"
    if rel <= 150.0:
        return "Stern quartering"
    return "Following seas"


def segment_performance(vessel, ordered_kn, draft_m, course_deg, wa, wb):
    """Speeds and fuel rate on one segment given the weather records at its two ends."""
    hs = _avg(wa.get("wave_height_m"), wb.get("wave_height_m"))
    wdir = _first(wa.get("wave_direction_deg"), wb.get("wave_direction_deg"))
    wind = _avg(wa.get("wind_speed_kt"), wb.get("wind_speed_kt"))
    cur = _avg(wa.get("current_speed_kt"), wb.get("current_speed_kt"))
    cdir = _first(wa.get("current_direction_deg"), wb.get("current_direction_deg"))

    mult, rel = 1.0, None
    if hs is not None and wdir is not None:
        mult = compute_weather_penalty(hs, wdir, course_deg)
        rel = wrapped_relative_angle(course_deg, wdir)
    stw = ordered_kn * math.pow(mult, -1.0 / 3.0)
    me_rate = me_fuel_tpd(vessel, ordered_kn, draft_m)            # constant power
    over = []
    if hs is not None and hs >= vessel["hs_limit_m"]:
        over.append(f"Hs {hs:.1f} m >= limit {vessel['hs_limit_m']:g} m")
    if wind is not None and wind >= vessel["wind_limit_kt"]:
        over.append(f"wind {wind:.0f} kt >= limit {vessel['wind_limit_kt']:g} kt")
    voluntary = False
    if over:
        target = config.HEAVY_WEATHER_SPEED_FACTOR * ordered_kn
        if target < stw:
            stw, voluntary = target, True
            me_rate = me_fuel_tpd(vessel, stw, draft_m, mult)
    along = 0.0
    if cur is not None and cdir is not None:            # current direction = direction it flows TOWARDS
        along = cur * math.cos(math.radians((cdir - course_deg) % 360.0))
    sog = max(config.MIN_SOG_KN, stw + along)
    has_wx = any(v is not None for v in (hs, wind, cur))
    return {
        "wave_height_m": None if hs is None else round(hs, 2), "wave_direction_deg": wdir,
        "wind_speed_kt": None if wind is None else round(wind, 1),
        "current_speed_kt": None if cur is None else round(cur, 2), "current_along_kn": round(along, 2),
        "relative_wave_angle_deg": None if rel is None else round(rel, 1),
        "sea_aspect": sea_aspect(rel) if rel is not None else "unknown (no wave data)",
        "resistance_mult": round(mult, 3), "stw_kn": round(stw, 2), "sog_kn": round(sog, 2),
        "voluntary_reduction": voluntary, "limit_exceeded": over,
        "me_tpd": me_rate, "aux_tpd": vessel["aux_fuel_tpd"], "weather_known": has_wx,
    }


def _weather_points(plan):
    return [{"lat": w["lat"], "lon": w["lon"], "eta_epoch": w["eta_epoch"], "eta": w["eta_utc"]}
            for w in plan["waypoints"]]


def simulate(route, vessel, ordered_kn, draft_m, departure_epoch, cyclones=None, ref_epoch=None,
             elapsed_offset_h=0.0, km_offset=0.0, fuel_offset_t=0.0):
    """
    Full voyage plan for `route` (list of {lat, lon}). Returns
      plan       waypoints / segments / legs with final ETAs (SOG-based)
      weather    one record per waypoint (forecast at its ETA, cyclone overlay applied)
      segments   per-segment performance (STW, SOG, fuel, weather effect)
      totals     hours, km, fuel (incl. offsets), calm-water reference and weather effect
    """
    cyclones = cyclones or []
    ref_epoch = ref_epoch if ref_epoch is not None else departure_epoch + elapsed_offset_h * 3600.0
    plan = build_plan(route, ordered_kn, departure_epoch, elapsed_offset_h, km_offset)
    weather, perf, read_epochs = None, None, None
    for _ in range(ITERATIONS):
        read_epochs = [w["eta_epoch"] for w in plan["waypoints"]]
        weather = annotate_weather(get_route_forecast_batch(_weather_points(plan)), cyclones, ref_epoch,
                                   eta_epochs=read_epochs)
        perf = [segment_performance(vessel, ordered_kn, draft_m, s["bearing_deg"], weather[s["from_wp"]],
                                    weather[s["to_wp"]]) for s in plan["segments"]]
        plan = build_plan(route, ordered_kn, departure_epoch, elapsed_offset_h, km_offset,
                          segment_speeds=[p["sog_kn"] for p in perf])
    mismatch = max((abs(w["eta_epoch"] - e) / 3600.0 for w, e in zip(plan["waypoints"], read_epochs)), default=0.0)

    segments, cum_fuel = [], fuel_offset_t
    plan["waypoints"][0]["cum_fuel_t"] = round(cum_fuel, 3)
    calm_fuel = calm_hours = 0.0
    for s, p in zip(plan["segments"], perf):
        fuel = s["duration_h"] / 24.0 * (p["me_tpd"] + p["aux_tpd"])
        calm_h = s["distance_km"] / (ordered_kn * 1.852)
        calm_f = calm_h / 24.0 * (me_fuel_tpd(vessel, ordered_kn, draft_m) + vessel["aux_fuel_tpd"])
        calm_fuel += calm_f
        calm_hours += calm_h
        cum_fuel += fuel
        plan["waypoints"][s["to_wp"]]["cum_fuel_t"] = round(cum_fuel, 3)
        segments.append(dict(p, segment=s["index"], from_wp=s["from_wp"], to_wp=s["to_wp"],
                             distance_km=s["distance_km"], course_deg=s["bearing_deg"],
                             hours=round(s["duration_h"], 3), fuel_t=round(fuel, 3),
                             calm_fuel_t=round(calm_f, 3), weather_effect_fuel_t=round(fuel - calm_f, 3),
                             weather_effect_hours=round(s["duration_h"] - calm_h, 3),
                             me_tpd=round(p["me_tpd"], 2)))
    for w, wp in zip(weather, plan["waypoints"]):
        w.update(eta_hours=round(wp["eta_hours"], 2), eta_epoch=wp["eta_epoch"], eta_utc=wp["eta_utc"],
                 cum_km=wp["cum_km"], cum_fuel_t=wp.get("cum_fuel_t"))
    voyage_fuel = cum_fuel - fuel_offset_t
    known = sum(1 for p in perf if p["weather_known"])
    totals = {
        "distance_km": round(km_offset + plan["total_km"], 2),
        "hours": round(elapsed_offset_h + plan["total_hours"], 3),
        "fuel_t": round(cum_fuel, 3),
        "leg_distance_km": round(plan["total_km"], 2),
        "leg_hours": round(plan["total_hours"], 3),
        "leg_fuel_t": round(voyage_fuel, 3),
        "ordered_speed_kn": ordered_kn,
        "mean_sog_kn": round(plan["total_km"] / 1.852 / plan["total_hours"], 2) if plan["total_hours"] else None,
        "mean_stw_kn": round(sum(p["stw_kn"] * s["duration_h"] for p, s in zip(perf, plan["segments"]))
                             / plan["total_hours"], 2) if plan["total_hours"] else None,
        "calm_water_hours": round(calm_hours, 3),
        "calm_water_fuel_t": round(calm_fuel, 3),
        "weather_effect_hours": round(plan["total_hours"] - calm_hours, 3),
        "weather_effect_fuel_t": round(voyage_fuel - calm_fuel, 3),
        "voluntary_reduction_segments": sum(1 for p in perf if p["voluntary_reduction"]),
        "segments_with_weather": known,
        "segments_without_weather": len(perf) - known,
        "eta_forecast_mismatch_h": round(mismatch, 2),
    }
    return {"plan": plan, "weather": weather, "segments": segments, "totals": totals}


def penalty_table(sim):
    """Per-segment weather effect table for the UI (replaces the old penalty calculator)."""
    segs = sim["segments"]
    if not segs:
        return {"avg_penalty_multiplier": 1.0, "max_penalty_multiplier": 1.0, "total_weather_fuel_tons": 0.0,
                "severe_segments_count": 0, "segments": []}
    rows = []
    for s in segs:
        severe = bool(s["limit_exceeded"]) or s["resistance_mult"] >= 1.30
        a, b = sim["plan"]["waypoints"][s["from_wp"]], sim["plan"]["waypoints"][s["to_wp"]]
        rows.append({
            "segment_id": s["segment"] + 1,
            "from_point": {"lat": round(a["lat"], 3), "lon": round(a["lon"], 3)},
            "to_point": {"lat": round(b["lat"], 3), "lon": round(b["lon"], 3)},
            "eta_start_utc": a["eta_utc"], "distance_km": round(s["distance_km"], 1),
            "distance_nm": round(s["distance_km"] / 1.852, 1), "heading_deg": s["course_deg"],
            "wave_height_m": s["wave_height_m"], "wind_speed_kt": s["wind_speed_kt"],
            "current_speed_kt": s["current_speed_kt"], "current_component_kt": s["current_along_kn"],
            "sea_aspect": s["sea_aspect"], "relative_wave_angle_deg": s["relative_wave_angle_deg"],
            "weather_penalty_multiplier": s["resistance_mult"],
            "stw_kn": s["stw_kn"], "sog_kn": s["sog_kn"],
            "speed_loss_knots": round(sim["totals"]["ordered_speed_kn"] - s["stw_kn"], 2),
            "voluntary_reduction": s["voluntary_reduction"], "limit_exceeded": s["limit_exceeded"],
            "extra_fuel_tons": round(s["weather_effect_fuel_t"], 2),
            "extra_hours": round(s["weather_effect_hours"], 2),
            "weather_known": s["weather_known"],
            "is_severe": severe,
            "risk_label": "HIGH" if severe else ("MEDIUM" if s["resistance_mult"] >= 1.15 else "LOW"),
        })
    mults = [s["resistance_mult"] for s in segs]
    return {
        "avg_penalty_multiplier": round(sum(mults) / len(mults), 3),
        "max_penalty_multiplier": round(max(mults), 3),
        "total_weather_fuel_tons": round(sim["totals"]["weather_effect_fuel_t"], 2),
        "total_weather_hours": round(sim["totals"]["weather_effect_hours"], 2),
        "severe_segments_count": sum(1 for r in rows if r["is_severe"]),
        "voluntary_reduction_segments": sim["totals"]["voluntary_reduction_segments"],
        "segments_without_weather": sim["totals"]["segments_without_weather"],
        "model_note": ("Added resistance from a prototype directional wave model (not a calibrated vessel model); "
                       "speed loss at constant power; currents change speed over ground. "
                       "'Extra' values are relative to calm water at the ordered speed and can be negative."),
        "segments": rows,
    }
