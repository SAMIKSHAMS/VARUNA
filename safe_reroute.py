from ocean_grid import OceanGrid
from astar_router import astar_route
from cost_model import route_metrics


def generate_safe_reroute():
    """
    Generate a safer alternative route using the existing A* router.
    """

    grid = OceanGrid(rows=25, cols=30, seed=42)

    start = (24, 0)
    goal = (0, 29)

    ship_speed_kn = 18.0
    ship_draft_m = 14.5
    load_fraction = 0.80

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