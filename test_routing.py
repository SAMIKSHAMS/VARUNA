from weather_penalty import compute_weather_penalty
from ocean_grid import OceanGrid
from astar_router import astar_route


def test_weather_penalty():
    assert round(compute_weather_penalty(4, 90, 90), 2) == 2.10
    assert round(compute_weather_penalty(4, 90, 180), 2) == 1.40
    assert round(compute_weather_penalty(4, 90, 270), 2) == 0.70


def test_astar_finds_route():
    grid = OceanGrid(15, 20, seed=42)

    route = astar_route(
        grid,
        start=(14, 0),
        goal=(0, 19),
        ship_speed_kn=18,
        ship_draft_m=14.5,
        load_fraction=0.8,
        weight_fuel=1.0,
        weight_time=1.0,
        weight_weather=1.5,
        weight_risk=2.0,
    )

    assert route is not None
    assert route[0] == (14, 0)
    assert route[-1] == (0, 19)


if __name__ == "__main__":
    test_weather_penalty()
    test_astar_finds_route()
    print("All tests passed.")
