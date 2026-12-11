"""
End-to-end route checks on the four reference voyages (live data; assertions, not printouts).
For the full matrix and the static-baseline comparison run scripts/validate_scenarios.py.
Run:  python tests/test_routes.py   (from the Backend folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routes.schemas import RouteRequest
from services.routing_service import InputError, calculate_route
from routing_engine.land_mask import validate_route_land_safety

VOYAGES = [("Chennai -> Singapore", 13.0833, 80.30, 1.2644, 103.84), ("Mumbai -> Singapore", 18.9333, 72.85, 1.2644, 103.84),
           ("Mumbai -> Colombo", 18.9333, 72.85, 6.95, 79.85), ("Singapore -> Colombo", 1.2644, 103.84, 6.95, 79.85)]
SLOT_KEYS = ("recommended_route", "safest_route", "fastest_route", "fuel_efficient_route")


def check_voyage(name, slat, slon, dlat, dlon):
    res = calculate_route(RouteRequest(start_lat=slat, start_lon=slon, destination_lat=dlat, destination_lon=dlon,
                                       speed=18.0, draft=14.5, ship_type="container"))
    for k in SLOT_KEYS:
        assert validate_route_land_safety(res[k])[0], f"{name}: {k} crosses the land mask"
    pm = res["priority_metrics"]
    for slot, m in pm.items():
        plan = res["route_analyses"][slot]["plan"]
        # distance shown == sum of the plan's haversine segments; ETA == plan arrival
        assert abs(sum(s["distance_km"] for s in plan["segments"]) - m["distance_km"]) < 0.2, (name, slot)
        assert abs(plan["waypoints"][-1]["eta_hours"] - m["eta_hours"]) < 0.06, (name, slot)
        assert m["fuel_tons"] > 0 and m["co2_emissions_tons"] > 0
    assert pm["fastest"]["eta_hours"] <= min(m["eta_hours"] for m in pm.values())
    assert pm["efficient"]["fuel_tons"] <= min(m["fuel_tons"] for m in pm.values())
    assert res["cii_details"]["is_official_annual_rating"] is False
    assert res["computation_status"] == "COMPUTED"
    cov = res["data_status"]["route_weather_coverage"]
    print(f"  [PASS] {name:<22} {pm['recommended']['distance_km']:>7.0f} km {pm['recommended']['eta_hours']:>6.1f} h "
          f"{pm['recommended']['fuel_tons']:>6.0f} t  weather {res['data_status']['weather']} "
          f"({cov['coverage_fraction'] * 100:.0f}% of waypoints with forecast)  candidates {len(res['candidate_routes'])}")


def check_rejections():
    for kw, why in (({"ship_type": "bulk", "speed": 18.0, "draft": 14.0}, "speed above class maximum"),
                    ({"ship_type": "container", "speed": 18.0, "draft": 16.0}, "draft above summer draft"),
                    ({"ship_type": "submarine", "speed": 18.0, "draft": 10.0}, "unknown ship type")):
        try:
            calculate_route(RouteRequest(start_lat=13.08, start_lon=80.3, destination_lat=1.26, destination_lon=103.84, **kw))
            raise AssertionError(f"accepted invalid input ({why})")
        except InputError:
            pass
    print("  [PASS] invalid speed / draft / ship type rejected with an explanation")


if __name__ == "__main__":
    for v in VOYAGES:
        check_voyage(*v)
    check_rejections()
    print("ALL ROUTE CHECKS PASSED")
