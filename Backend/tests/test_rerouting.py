"""
Dynamic rerouting with controlled cyclones (deterministic: DEMO_MODE weather field, no network).

Scenarios on Chennai -> Singapore:
  far         severe cyclone in the Arabian Sea                 -> no hazard, CONTINUE
  near        mild cyclone 190 km off the route                  -> MILD; reroute only if near-free
  across      severe cyclone crossing the route at the ETA       -> SEVERE; reroute to max risk < 60
  no-escape   huge stationary storm over the destination         -> no acceptable option reported
  planning    severe cyclone present at planning time            -> recommended route avoids it
Run:  python tests/test_rerouting.py
"""
import os
import sys
import tempfile

os.environ["DEMO_MODE"] = "true"            # deterministic weather, labelled 'demo'; enables controlled cyclones
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timezone

from routes.schemas import RouteRequest
from services import config
from services import cyclone_service as C
from services import weather_service as W
from services.routing_service import calculate_route
from services.voyage_monitor import monitor_voyage

_TMP = tempfile.mkdtemp(prefix="varuna_test_")
W.FC_DISK_CACHE = os.path.join(_TMP, "fc.pkl")
C.DISK_CACHE = os.path.join(_TMP, "cy.json")
C._demo_scenario = lambda now: []           # only the cyclones each test injects

DEP = datetime.now(timezone.utc)
DEST = (1.2644, 103.84)
REQ = dict(start_lat=13.0833, start_lon=80.30, destination_lat=DEST[0], destination_lon=DEST[1], speed=18.0,
           draft=14.5, ship_type="container", departure_time=DEP)
C.clear_controlled()
BASE = calculate_route(RouteRequest(**REQ))
ROUTE = BASE["recommended_route"]
PLAN = BASE["route_analyses"]["recommended"]["plan"]["waypoints"]


def monitor(index=2):
    return monitor_voyage(ROUTE, index, DEP.timestamp(), 18.0, 14.5, "container", "recommended", DEST, "Singapore")


def test_far_cyclone_no_action():
    C.clear_controlled()
    C.add_controlled(name="FAR", lat=15.0, lon=62.0, max_wind_kt=110, r34_km=300, r50_km=180, r64_km=90,
                     heading_deg=300, speed_kn=8)
    r = monitor()
    assert r["detection"]["max_cyclone_risk"] == 0.0 and r["decision"]["action"] == "CONTINUE"
    assert r["detection"]["min_cyclone_distance_km"] > 1500


def test_near_cyclone_mild():
    C.clear_controlled()
    C.add_controlled(name="NEAR", route=PLAN, fraction=0.5, preset="mild")
    r = monitor()
    d = r["detection"]
    assert d["severity"] == "MILD" and config.HAZARD_DETECT_RISK <= d["max_cyclone_risk"] < config.REROUTE_SEVERE_RISK
    if r["decision"]["action"] == "REROUTE":
        chosen = next(a for a in r["alternatives"] if a["chosen"])
        assert chosen["exposure_cut"] >= config.REROUTE_MIN_EXPOSURE_CUT
        assert chosen["eta_increase"] <= config.MILD_REROUTE_MAX_ETA_INCREASE
    else:
        assert r["decision"]["action"] == "ADVISE"


def test_cyclone_across_route_reroutes():
    C.clear_controlled()
    C.add_controlled(name="ACROSS", route=PLAN, fraction=0.5, preset="severe")
    r = monitor()
    assert r["detection"]["severity"] == "SEVERE" and r["detection"]["gale_exposure_hours"] > 0
    assert r["decision"]["action"] in ("REROUTE", "SLOW_STEAM", "DIVERT_TO_PORT")
    nv = r["new_voyage"]
    cur, new = nv["comparison"]["max_cyclone_risk"]
    assert new < config.REROUTE_SEVERE_RISK <= cur
    assert nv["comparison"]["gale_exposure_hours"][1] < nv["comparison"]["gale_exposure_hours"][0]
    # the new voyage continues from the sailed part (same plan as the dashboard)
    assert nv["remaining_analysis"]["plan"]["waypoints"][0]["eta_hours"] == r["position"]["elapsed_h"] or \
        abs(nv["remaining_analysis"]["plan"]["waypoints"][0]["eta_hours"] - r["position"]["elapsed_h"]) < 0.01
    assert abs(r["position"]["elapsed_h"] - PLAN[2]["eta_hours"]) < 0.5


def test_destination_blocked_diverts_to_port_of_refuge():
    # huge stationary storm over the Malacca/Singapore approach: no acceptable way to Singapore
    C.clear_controlled()
    C.add_controlled(name="DEST-BLOCKED", lat=2.5, lon=101.5, max_wind_kt=120, r34_km=750, r50_km=450, r64_km=200,
                     heading_deg=0, speed_kn=0.1)
    r = monitor(index=int(len(ROUTE) * 0.6))
    assert r["detection"]["severity"] == "SEVERE"
    to_dest = [a for a in r["alternatives"] if a["kind"] in ("reroute", "slow_steam")]
    assert to_dest and not any(a["acceptable"] for a in to_dest)
    assert r["decision"]["action"] == "DIVERT_TO_PORT"
    chosen = next(a for a in r["alternatives"] if a["chosen"])
    assert chosen["acceptable"] and chosen["max_cyclone_risk"] < config.REROUTE_SEVERE_RISK


def test_no_safe_alternative_is_reported():
    # storm centred on the vessel, larger than the distance to every port of refuge
    C.clear_controlled()
    i = int(len(ROUTE) * 0.6)
    C.add_controlled(name="NO-ESCAPE", lat=PLAN[i]["lat"], lon=PLAN[i]["lon"], max_wind_kt=130, r34_km=1100,
                     r50_km=700, r64_km=350, heading_deg=0, speed_kn=0.1)
    r = monitor(index=i)
    assert r["detection"]["severity"] == "SEVERE"
    assert not any(a["acceptable"] for a in r["alternatives"]), "test setup: no alternative should be acceptable"
    assert ("NO fully safe option" in r["decision"]["reason"]) or ("no alternative reduces exposure" in r["decision"]["reason"])
    assert all(not a["acceptable"] for a in r["alternatives"] if a["chosen"])


def test_planning_avoids_cyclone():
    C.clear_controlled()
    C.add_controlled(name="PLAN-TIME", route=PLAN, fraction=0.5, preset="severe")
    res = calculate_route(RouteRequest(**REQ))
    rec = res["priority_metrics"]["recommended"]
    assert rec["max_cyclone_risk"] < config.REROUTE_SEVERE_RISK, rec["max_cyclone_risk"]
    # the static (cyclone-blind) track would cross it
    from services.routing_service import analyze_route
    from services.vessel_profiles import resolve
    a, e, _ = analyze_route(ROUTE, vessel=resolve("container"), speed_kn=18.0, draft=14.5, departure_epoch=DEP.timestamp(),
                            cyclones=C.get_active_cyclones(), start=(REQ["start_lat"], REQ["start_lon"]), dest=DEST)
    assert e["max_cyclone_risk"] >= config.REROUTE_SEVERE_RISK
    assert rec["hazard_exposure_risk_hours"] < e["hazard_exposure_risk_hours"]
    C.clear_controlled()


if __name__ == "__main__":
    tests = [test_far_cyclone_no_action, test_near_cyclone_mild, test_cyclone_across_route_reroutes,
             test_destination_blocked_diverts_to_port_of_refuge, test_no_safe_alternative_is_reported,
             test_planning_avoids_cyclone]
    for t in tests:
        t()
        print(f"[PASS] {t.__name__}")
    print(f"ALL {len(tests)} REROUTING TESTS PASSED")
