"""
Voyage performance model (services/voyage_model.py) - hand-checkable cases with a stubbed
weather provider (no network). Run:  python tests/test_voyage_model.py
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services import config, voyage_model as VM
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


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"[PASS] {t.__name__}")
    print(f"ALL {len(tests)} VOYAGE MODEL TESTS PASSED")
