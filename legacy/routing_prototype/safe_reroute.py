from routing_prototype.ocean_grid import OceanGrid
from routing_prototype.astar_router import astar_route
from routing_prototype.cost_model import route_metrics


def generate_safe_reroute(
    start_lat=18.95,
    start_lon=72.95,
    destination_lat=1.29,
    destination_lon=103.85,
    ship_speed_kn=18.0,
    ship_draft_m=14.5,
    load_fraction=0.80
):
    """
    Generate a safer alternative route using the existing A* router.
    """

    grid = OceanGrid(
        rows=25,
        cols=30,
        start_lat=start_lat,
        start_lon=start_lon,
        destination_lat=destination_lat,
        destination_lon=destination_lon,
        seed=42
    )

    start = grid.find_nearest_water_node(start_lat, start_lon) or (0, 0)
    goal = grid.find_nearest_water_node(destination_lat, destination_lon) or (24, 29)

    route = astar_route(
        grid,
        start,
        goal,
        ship_speed_kn,
        ship_draft_m,
        load_fraction,
        weight_fuel=1.0,
        weight_time=1.0,
        weight_weather=2.5,
        weight_risk=4.0,
    )

    if not route:
        from routing_engine.engine import optimize_route
        opt = optimize_route(start_lat, start_lon, destination_lat, destination_lon, ship_speed_kn, ship_draft_m, load_fraction)
        saf_m = opt.get("safest_metrics", opt.get("recommended_metrics", {}))
        return {
            "waypoints": opt.get("safest_route", opt.get("recommended_route", [])),
            "distance_km": round(saf_m.get("distance_km", 0), 2),
            "eta_hours": round(saf_m.get("time_hours", 0), 2),
            "fuel_tons": round(saf_m.get("fuel_tons", 0), 2),
            "risk_score": round(saf_m.get("risk_score", 15.0), 2),
            "safety_score": round(saf_m.get("safety_score", 85.0), 2)
        }

    metrics = route_metrics(
        grid,
        route,
        ship_heading_deg=0.0,
        ship_speed_kn=ship_speed_kn,
        ship_draft_m=ship_draft_m,
        load_fraction=load_fraction,
    )

    waypoints = []

    for node in route:
        cell = grid.get(node)
        waypoints.append({
            "lat": round(cell.lat, 4),
            "lon": round(cell.lon, 4)
        })

    return {
        "waypoints": waypoints,
        "distance_km": round(metrics["distance_km"], 2),
        "eta_hours": round(metrics["time_hours"], 2),
        "fuel_tons": round(metrics["fuel_tons"], 2),
        "risk_score": round(metrics["risk_score"], 2),
        "safety_score": round(metrics["safety_score"], 2)
    }