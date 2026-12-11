from safety_recommendations import generate_safety_recommendations
from ocean_grid import OceanGrid
from astar_router import astar_route
from cost_model import route_metrics
from nsga_optimizer import run_nsga2
from route_ranker import rank_routes
from weather_penalty import compute_weather_penalty
from safety_risk import assess_route_from_dict


def route_to_latlon(grid, route):
    return [
        {
            "lat": grid.get(node).lat,
            "lon": grid.get(node).lon,
        }
        for node in route
    ]


def print_route(name, grid, route_item):
    if route_item is None:
        print(f"\n{name}: NO ROUTE")
        return

    m = route_item["metrics"]

    print(f"\n{name}")
    print("-" * 50)
    print(f"Distance:          {m['distance_km']:.2f} km")
    print(f"ETA:               {m['time_hours']:.2f} hours")
    print(f"Weather fuel:      {m['fuel_tons']:.2f} tons")
    print(f"Safety score:      {m['safety_score']:.2f}/100")
    print(f"Risk score:        {m['risk_score']:.2f}/100")
    print(f"CII proxy:         {m['cii_proxy']:.4f}")
    print(f"Avg weather mult.: {m['avg_weather_penalty']:.3f}")
    print(f"Waypoints:         {len(route_item['route'])}")


def main():
    # Demo voyage.
    grid = OceanGrid(rows=25, cols=30, seed=42)

    start = (24, 0)
    goal = (0, 29)

    ship_speed_kn = 18.0
    ship_draft_m = 14.5
    load_fraction = 0.80

    print("VARUNA - ROUTING ENGINE PROTOTYPE")
    print("=" * 60)

    # ------------------------------------------------------------
    # 1. Demonstrate your weather-penalty model.
    # ------------------------------------------------------------
    print("\nWEATHER PENALTY TEST")
    for heading in [90, 180, 270]:
        penalty = compute_weather_penalty(
            wave_height=4.0,
            wave_direction=90.0,
            ship_heading=heading,
        )
        print(
            f"Heading {heading:>3}° -> "
            f"weather penalty = {penalty:.2f}x"
        )

    # ------------------------------------------------------------
    # 2. One A* route using balanced weights.
    # ------------------------------------------------------------
    route = astar_route(
        grid,
        start,
        goal,
        ship_speed_kn,
        ship_draft_m,
        load_fraction,
        weight_fuel=1.0,
        weight_time=1.0,
        weight_weather=1.5,
        weight_risk=2.0,
    )

    if route is None:
        raise RuntimeError("A* could not find a feasible route.")

    metrics = route_metrics(
        grid,
        route,
        ship_heading_deg=0.0,
        ship_speed_kn=ship_speed_kn,
        ship_draft_m=ship_draft_m,
        load_fraction=load_fraction,
    )

    print("\nA* BASELINE ROUTE")
    print("-" * 50)
    print(f"Distance:     {metrics['distance_km']:.2f} km")
    print(f"ETA:          {metrics['time_hours']:.2f} h")
    print(f"Fuel:         {metrics['fuel_tons']:.2f} tons")
    print(f"Safety:       {metrics['safety_score']:.2f}/100")
    print(f"Risk:         {metrics['risk_score']:.2f}/100")

    # ------------------------------------------------------------
    # 3. NSGA-II searches for different A* weight combinations.
    # ------------------------------------------------------------
    print("\nRUNNING NSGA-II...")
    pareto_routes = run_nsga2(
        grid,
        start,
        goal,
        ship_speed_kn,
        ship_draft_m,
        load_fraction,
        pop_size=20,
        generations=15,
        seed=7,
    )

    print(f"Pareto route candidates found: {len(pareto_routes)}")

    ranked = rank_routes(pareto_routes)

    print_route("RECOMMENDED ROUTE", grid, ranked["recommended"])
    print_route("SAFEST ROUTE", grid, ranked["safest"])
    print_route("FASTEST ROUTE", grid, ranked["fastest"])
    print_route("FUEL-EFFICIENT ROUTE", grid, ranked["fuel_efficient"])

    # ------------------------------------------------------------
    # 4. Machine-readable output for the FastAPI layer.
    # ------------------------------------------------------------
        # ------------------------------------------------------------
    # 4. Machine-readable output for the FastAPI layer.
    # ------------------------------------------------------------

    recommended = ranked["recommended"]

    if recommended:

        api_result = {
            "recommended_route": {
                "waypoints": route_to_latlon(grid, recommended["route"]),
                "distance_km": recommended["metrics"]["distance_km"],
                "eta_hours": recommended["metrics"]["time_hours"],
                "fuel_tons": recommended["metrics"]["fuel_tons"],
                "safety_score": recommended["metrics"]["safety_score"],
                "risk_score": recommended["metrics"]["risk_score"],
                "cii_proxy": recommended["metrics"]["cii_proxy"],
                "avg_weather_penalty": recommended["metrics"]["avg_weather_penalty"],
            },
            "pareto_routes": [
                {
                    "distance_km": r["metrics"]["distance_km"],
                    "eta_hours": r["metrics"]["time_hours"],
                    "fuel_tons": r["metrics"]["fuel_tons"],
                    "safety_score": r["metrics"]["safety_score"],
                    "risk_score": r["metrics"]["risk_score"],
                    "cii_proxy": r["metrics"]["cii_proxy"],
                    "weights": r["weights"],
                }
                for r in ranked["all_routes"]
            ],
        }

        print("\nAPI RESULT PREVIEW")
        print("-" * 50)
        print(api_result["recommended_route"])

        # ------------------------------------------------------------
        # Safety risk + recommendations integration
        # ------------------------------------------------------------

        route_data = []

        for wp in recommended["route"]:
            cell = grid.get(wp)

            route_data.append({
                "lat": cell.lat,
                "lon": cell.lon,
                "eta": "2026-08-22T18:00:00Z",
                "wind_speed_kt": cell.wind_speed_kn,
                "wave_height_m": cell.wave_height_m,
                "current_speed_kt": cell.current_speed_kn,
                "storm_probability": cell.storm_risk,
                "depth_m": cell.depth_m
            })

        ship_data = {
            "draft_m": ship_draft_m,
            "safe_wave_limit_m": 4.5,
            "safe_wind_limit_kt": 35
        }

        assessment = assess_route_from_dict(route_data, ship_data)
        captain_advisory = generate_safety_recommendations(assessment)

        print("\n==============================================")
        print("      CAPTAIN SAFETY ADVISORY")
        print("==============================================")
        print("Reroute Required:", captain_advisory["reroute_required"])
        print("Warning:", captain_advisory["warning_message"])
        print("Recommended Speed:", captain_advisory["recommended_speed"])
        print("Estimated Delay:", captain_advisory["estimated_delay"])
        print("Nearest Safe Port:", captain_advisory["nearest_safe_port"])

        print("\nCritical Alerts:")
        for alert in captain_advisory["critical_alerts"]:
            print("-", alert)


if __name__ == "__main__":
    main()