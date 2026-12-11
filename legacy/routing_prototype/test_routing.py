from routing_engine.weather_penalty import compute_weather_penalty
from routing_prototype.ocean_grid import OceanGrid
from routing_prototype.astar_router import astar_route


def test_weather_penalty():
    # 4 m waves: head seas > beam seas > following seas, never below 1.0
    assert round(compute_weather_penalty(4, 90, 90), 2) == 1.48
    assert round(compute_weather_penalty(4, 90, 180), 2) == 1.32
    assert round(compute_weather_penalty(4, 90, 270), 2) == 1.16
    # calm water has no penalty
    assert compute_weather_penalty(0, 90, 90) == 1.0


def test_astar_finds_route():
    # Mumbai -> Colombo: the coarse grid cannot resolve narrow straits such as Malacca,
    # so the full-length voyages are handled by the corridor engine (routing_engine.engine).
    grid = OceanGrid(15, 20, start_lat=18.93, start_lon=72.85,
                     destination_lat=6.95, destination_lon=79.85, seed=42)
    start = grid.find_nearest_water_node(18.93, 72.85)
    goal = grid.find_nearest_water_node(6.95, 79.85)

    route = astar_route(
        grid,
        start=start,
        goal=goal,
        ship_speed_kn=18,
        ship_draft_m=14.5,
        load_fraction=0.8,
        weight_fuel=1.0,
        weight_time=1.0,
        weight_weather=1.5,
        weight_risk=2.0,
    )

    assert route is not None
    assert route[0] == start
    assert route[-1] == goal


if __name__ == "__main__":
    test_weather_penalty()
    test_astar_finds_route()
    print("All tests passed.")
