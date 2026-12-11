"""
Integrity checks for the corridor graph, the port dataset and the API contract.
Run:  python tests/test_graph_and_api.py   (from the Backend folder)
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routing_engine.engine import MARITIME_WAYPOINTS, MARITIME_EDGES, generate_maritime_water_path, haversine_km, plan_route_variants, _get_layer
from routing_engine.land_mask import is_land, segment_intersects_land, validate_route_land_safety
from services.ports import PORTS


def test_nodes_and_edges_are_water():
    on_land = [k for k, p in MARITIME_WAYPOINTS.items() if is_land(*p)]
    assert not on_land, f"Waypoints on land: {on_land}"
    crossing = [(a, b) for a, b in MARITIME_EDGES if segment_intersects_land(MARITIME_WAYPOINTS[a], MARITIME_WAYPOINTS[b])]
    assert not crossing, f"Edges crossing land: {crossing}"


def test_every_port_pair_routes_over_water():
    failures = []
    for i, a in enumerate(PORTS):
        for b in PORTS[i + 1:]:
            route = generate_maritime_water_path(a["lat"], a["lng"], b["lat"], b["lng"])
            ok, _ = validate_route_land_safety(route)
            if not ok:
                failures.append(f"{a['id']}->{b['id']}")
    assert not failures, f"Land crossings: {failures}"


def test_offshore_lane_graph_is_water():
    layer = _get_layer()
    nodes = layer["nodes"]
    on_land = [k for k, p in nodes.items() if is_land(*p)]
    assert not on_land, f"Lane nodes on land: {on_land}"
    crossing = [(u, v) for u, nbrs in layer["adj"].items() for v, *_ in nbrs
                if u < v and segment_intersects_land(nodes[u], nodes[v])]
    assert not crossing, f"Lane edges crossing land: {crossing[:5]}"


def test_every_port_pair_variants_over_water_and_distinct():
    failures, distinct_counts = [], []
    for i, a in enumerate(PORTS):
        for b in PORTS[i + 1:]:
            variants = plan_route_variants(a["lat"], a["lng"], b["lat"], b["lng"], 18.0, None, draft_m=None)
            assert set(variants) == {"recommended", "safest", "fastest", "fuel_efficient"}
            for name, route in variants.items():
                if not validate_route_land_safety(route)[0]:
                    failures.append(f"{a['id']}->{b['id']} ({name})")
            distinct_counts.append(len({tuple((p["lat"], p["lon"]) for p in r) for r in variants.values()}))
    assert not failures, f"Land crossings: {failures}"
    multi = sum(1 for c in distinct_counts if c >= 2) / len(distinct_counts)
    print(f"    {len(distinct_counts)} pairs: {multi:.0%} have distinct alternatives, "
          f"{sum(1 for c in distinct_counts if c == 4) / len(distinct_counts):.0%} have 4 distinct tracks")
    assert multi > 0.8


def test_no_extreme_detours():
    # Route length should stay within 2.6x the great-circle distance
    pairs = [("cochin", "port_blair"), ("jnpt", "singapore"), ("chennai", "singapore"),
             ("kolkata", "mumbai"), ("dubai", "colombo")]
    by_id = {p["id"]: p for p in PORTS}
    for a, b in pairs:
        pa, pb = by_id[a], by_id[b]
        route = generate_maritime_water_path(pa["lat"], pa["lng"], pb["lat"], pb["lng"])
        length = sum(haversine_km(route[i]["lat"], route[i]["lon"], route[i + 1]["lat"], route[i + 1]["lon"])
                     for i in range(len(route) - 1))
        direct = haversine_km(pa["lat"], pa["lng"], pb["lat"], pb["lng"])
        assert length < direct * 2.6, f"{a}->{b}: {length:.0f} km vs {direct:.0f} km direct"


def test_api_contract():
    from routes.schemas import RouteRequest
    from services.routing_service import calculate_route
    res = calculate_route(RouteRequest(start_lat=18.95, start_lon=72.95, destination_lat=1.2644, destination_lon=103.84))
    for k in ("recommended", "safest", "fastest", "efficient"):
        assert k in res["priority_metrics"]
        a = res["route_analyses"][k]
        assert a["safety"]["waypoints"], k
        assert "segments" in a["weather_penalty_analysis"], k
        assert "warning_message" in a["captain_advisory"], k
        assert a["plan"]["waypoints"][-1]["eta_hours"] == res["priority_metrics"][k]["eta_hours"] or             abs(a["plan"]["waypoints"][-1]["eta_hours"] - res["priority_metrics"][k]["eta_hours"]) < 0.06
    pm = res["priority_metrics"]
    # labels are assigned from the computed metrics
    assert pm["fastest"]["eta_hours"] == min(c["eta_hours"] for c in res["selection"]["candidates"])
    assert pm["efficient"]["fuel_tons"] == min(c["fuel_tons"] for c in res["selection"]["candidates"])
    assert pm["fastest"]["eta_hours"] <= pm["recommended"]["eta_hours"]
    assert pm["efficient"]["fuel_tons"] <= pm["recommended"]["fuel_tons"]
    assert pm["safest"]["route_risk_score"] <= min(pm[k]["route_risk_score"] for k in ("recommended", "fastest", "efficient"))
    assert res["land_safety_validation"]["all_routes_100_percent_water"]
    # the searches must produce genuinely different candidate geometries
    assert len(res["candidate_routes"]) >= 3, "demo voyage should produce distinct candidate tracks"
    assert res["computation_status"] == "COMPUTED"


if __name__ == "__main__":
    tests = [test_nodes_and_edges_are_water, test_every_port_pair_routes_over_water,
             test_offshore_lane_graph_is_water, test_every_port_pair_variants_over_water_and_distinct,
             test_no_extreme_detours, test_api_contract]
    for t in tests:
        t()
        print(f"[OK] {t.__name__}")
    print("ALL GRAPH & API TESTS PASSED")
