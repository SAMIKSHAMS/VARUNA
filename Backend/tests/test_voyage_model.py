"""
Voyage performance model (services/voyage_model.py), its route plan (services/route_plan.py) and
wave added-resistance multiplier (routing_engine/weather_penalty.py) - hand-checkable cases with a
stubbed weather provider (no network). Run:  python tests/test_voyage_model.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routing_engine.weather_penalty import compute_weather_penalty, wrapped_relative_angle
from services import config, voyage_model as VM
from services.route_plan import build_plan, voyage_cost
from services.vessel_profiles import resolve, validate_operating, VesselError

DEP = 1_800_000_000.0                      # fixed departure epoch
ROUTE = [{"lat": 10.0, "lon": 80.0}, {"lat": 10.0, "lon": 81.0}, {"lat": 10.0, "lon": 82.0}]   # due east
REQUESTED = []


def stub(field_values):
    """Replace the forecast provider: every point gets `field_values`; requested ETAs are recorded."""
    def fake(points):
        REQUESTED.append([p["eta_epoch"] for p in points])
        out = []
        for p in points:
            rec = {"lat": p["lat"], "lon": p["lon"], "eta": p.get("eta"), "source": "forecast" if field_values else "unavailable",
                   "fields_available": [k for k, v in field_values.items() if v is not None]}
            for k in ("wave_height_m", "wave_direction_deg", "current_speed_kt", "current_direction_deg",
                      "wind_speed_kt", "wind_direction_deg"):
                rec[k] = field_values.get(k)
            out.append(rec)
        return out
    VM.get_route_forecast_batch = fake
    REQUESTED.clear()


def dist_km():
    return sum(VM.build_plan(ROUTE, 10, DEP)["segments"][i]["distance_km"] for i in range(2))


def close(a, b, tol=1e-3):
    return abs(a - b) <= tol * max(1.0, abs(b))


V = resolve("container")       # ME 90 t/d at 18 kn, aux 4 t/d, design draft 14.5 m, Hs limit 5 m


def test_calm_water_eta_and_fuel():
    stub({})                                               # no weather at all
    sim = VM.simulate(ROUTE, V, 18.0, 14.5, DEP)
    d = dist_km()
    hours = d / (18.0 * 1.852)
    assert close(sim["totals"]["hours"], hours)
    # fuel = hours/24 * (90 * (18/18)^3 * (14.5/14.5)^(2/3) + 4) = hours/24 * 94
    assert close(sim["totals"]["fuel_t"], hours / 24 * 94.0)
    assert sim["totals"]["segments_without_weather"] == 2      # flagged, not invented
    assert all(not s["weather_known"] for s in sim["segments"])


def test_speed_and_draft_scaling():
    stub({})
    d = dist_km()
    f18 = VM.simulate(ROUTE, V, 18.0, 14.5, DEP)["totals"]["fuel_t"]
    f12 = VM.simulate(ROUTE, V, 12.0, 14.5, DEP)["totals"]["fuel_t"]
    # 12 kn: hours x1.5, ME rate x(12/18)^3 -> ME voyage fuel x(2/3)^2; aux scales with hours
    h12 = d / (12 * 1.852)
    assert close(f12, h12 / 24 * (90 * (12 / 18) ** 3 + 4))
    assert f12 < f18
    f10 = VM.simulate(ROUTE, V, 18.0, 10.0, DEP)["totals"]["fuel_t"]
    h18 = d / (18 * 1.852)
    assert close(f10, h18 / 24 * (90 * (10 / 14.5) ** (2 / 3) + 4))     # Admiralty 2/3 law in displacement


def test_head_seas_speed_loss_constant_power():
    # 3 m head seas (waves FROM the east, course 090): m = 1 + 0.06 * 3^1.5 = 1.3118
    stub({"wave_height_m": 3.0, "wave_direction_deg": 90.0, "wind_speed_kt": 10.0})
    sim = VM.simulate(ROUTE, V, 18.0, 14.5, DEP)
    m = 1 + 0.06 * 3 ** 1.5
    seg = sim["segments"][0]
    assert close(seg["resistance_mult"], m)
    assert close(seg["stw_kn"], 18.0 * m ** (-1 / 3), 1e-2)
    assert close(seg["me_tpd"], 90.0, 1e-2)                  # constant power -> same fuel rate
    assert sim["totals"]["hours"] > dist_km() / (18 * 1.852)    # slower -> later ETA
    assert sim["totals"]["weather_effect_fuel_t"] > 0


def test_following_current_shortens_eta():
    stub({"current_speed_kt": 1.0, "current_direction_deg": 90.0})   # flowing east, along the course
    sim = VM.simulate(ROUTE, V, 18.0, 14.5, DEP)
    assert close(sim["segments"][0]["sog_kn"], 19.0, 1e-2)
    assert close(sim["totals"]["hours"], dist_km() / (19.0 * 1.852), 1e-2)
    assert sim["totals"]["weather_effect_fuel_t"] < 0             # favourable: less fuel than calm water


def test_voluntary_reduction_above_limit():
    stub({"wave_height_m": 5.5, "wave_direction_deg": 270.0, "wind_speed_kt": 20.0})   # following seas, above 5 m limit
    sim = VM.simulate(ROUTE, V, 18.0, 14.5, DEP)
    seg = sim["segments"][0]
    assert seg["voluntary_reduction"] and seg["limit_exceeded"]
    assert close(seg["stw_kn"], config.HEAVY_WEATHER_SPEED_FACTOR * 18.0, 1e-2)


def test_forecast_read_at_eta():
    # the forecast is requested at the ETA of each waypoint; after the iteration the hours read
    # and the final ETAs agree to within the reported mismatch
    stub({"wave_height_m": 3.0, "wave_direction_deg": 90.0})
    sim = VM.simulate(ROUTE, V, 18.0, 14.5, DEP)
    last_read = REQUESTED[-1]
    for epoch, wp in zip(last_read, sim["plan"]["waypoints"]):
        assert abs(epoch - wp["eta_epoch"]) / 3600 <= sim["totals"]["eta_forecast_mismatch_h"] + 1e-6
    assert last_read[-1] > DEP + 3600                       # not the departure-time weather


def test_offsets_continue_a_voyage():
    stub({})
    sim = VM.simulate(ROUTE, V, 18.0, 14.5, DEP, elapsed_offset_h=10.0, km_offset=300.0, fuel_offset_t=40.0)
    assert close(sim["totals"]["hours"], 10.0 + dist_km() / (18 * 1.852))
    assert close(sim["totals"]["distance_km"], 300.0 + dist_km())
    assert sim["plan"]["waypoints"][0]["cum_fuel_t"] == 40.0


def test_vessel_validation():
    assert validate_operating(V, 18.0, 14.5) == []
    assert validate_operating(V, 30.0, 14.5)                # above the class maximum speed
    assert validate_operating(V, 18.0, 16.0)                # deeper than summer draft
    assert validate_operating(resolve("bulk"), 18.0, 14.0)  # a Kamsarmax cannot make 18 kn
    try:
        resolve("submarine")
        assert False
    except VesselError:
        pass
    v = resolve("container", {"dwt": 95000, "me_fuel_tpd_at_ref": 80})
    assert v["dwt"] == 95000 and v["overrides_applied"] == {"dwt": 95000.0, "me_fuel_tpd_at_ref": 80.0}


def test_weather_penalty_direction_and_wraparound():
    # 4 m seas, H^1.5 = 8: head 1 + 0.06 x 8, beam 1 + 0.04 x 8, following 1 + 0.02 x 8
    assert close(compute_weather_penalty(4.0, 0.0, 0.0), 1.48)
    assert close(compute_weather_penalty(4.0, 90.0, 0.0), 1.32)
    assert close(compute_weather_penalty(4.0, 180.0, 0.0), 1.16)
    assert compute_weather_penalty(0.0, 0.0, 0.0) == 1.0
    assert compute_weather_penalty(-1.0, 0.0, 0.0) == 1.0         # bad negative Hs is clamped, never a bonus
    # 350 deg vs 10 deg are 20 deg apart across north, not 340
    assert close(wrapped_relative_angle(350.0, 10.0), 20.0) and close(wrapped_relative_angle(10.0, 350.0), 20.0)
    assert close(compute_weather_penalty(3.0, 10.0, 350.0), compute_weather_penalty(3.0, 350.0, 10.0))


def test_build_plan_legs_and_offsets():
    # Along the equator 1 deg of longitude = 6371 x pi / 180 km; two eastbound segments merge into one leg
    deg_km = 6371.0 * 3.141592653589793 / 180.0
    route = [{"lat": 0.0, "lon": 80.0}, {"lat": 0.0, "lon": 81.0}, {"lat": 0.0, "lon": 82.0}, {"lat": 1.0, "lon": 82.0}]
    plan = build_plan(route, 10, DEP, elapsed_offset_h=5.0, km_offset=100.0)
    assert plan["segment_count"] == 3 and plan["waypoint_count"] == 4
    assert [(leg["from_wp"], leg["to_wp"], leg["course_deg"]) for leg in plan["legs"]] == [(0, 2, 90.0), (2, 3, 0.0)]
    assert plan["legs"][0]["instruction"] == "Steer 090.0° for 120 NM to 0.00°N 82.00°E"
    assert close(plan["total_km"], 3 * deg_km)                    # excludes km_offset
    assert close(plan["total_hours"], 3 * deg_km / (10 * 1.852))  # excludes elapsed_offset_h
    first, last = plan["waypoints"][0], plan["waypoints"][-1]
    assert first["cum_km"] == 100.0 and first["eta_hours"] == 5.0 and first["eta_epoch"] == DEP + 5 * 3600
    assert close(last["cum_km"], 100.0 + 3 * deg_km)
    single = build_plan(route[:1], 10, DEP)                       # a lone point: no segments, no division by zero
    assert single["segments"] == [] and single["legs"] == [] and single["max_segment_km"] == 0.0


def test_voyage_cost_fuel_plus_hire():
    price = config.FUEL_PRICE_USD_PER_T["mgo"]
    c = voyage_cost(10.0, 36.0, {"fuel_type": "mgo", "daily_hire_usd": 24000})
    assert c["fuel_usd"] == round(10 * price) and c["hire_usd"] == 36000
    assert c["total_usd"] == round(10 * price + 36000)
    unknown = voyage_cost(1.0, 0.0, {"fuel_type": "coal"})        # unknown fuel falls back to the default price
    assert unknown["fuel_usd"] == round(config.FUEL_PRICE_USD_PER_T_DEFAULT) and unknown["hire_usd"] == 0
    assert voyage_cost(None, None, {})["total_usd"] == 0           # missing fuel / time is costed as zero


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"[PASS] {t.__name__}")
    print(f"ALL {len(tests)} VOYAGE MODEL TESTS PASSED")
