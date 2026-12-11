import heapq
import math
from routing_prototype.cost_model import cell_metrics


def heuristic(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def reconstruct_path(came_from, current):
    path = [current]

    while current in came_from:
        current = came_from[current]
        path.append(current)

    path.reverse()
    return path


def astar_route(
    grid,
    start,
    goal,
    ship_speed_kn,
    ship_draft_m,
    load_fraction,
    weight_fuel=1.0,
    weight_time=1.0,
    weight_weather=1.0,
    weight_risk=1.0,
):
    """
    Weather-aware A*.

    The edge cost is a weighted combination of:
      - weather-adjusted fuel
      - travel time
      - weather penalty
      - storm/wave risk

    This is the part that makes ordinary A* maritime-specific.
    """
    open_heap = []
    counter = 0

    g_score = {start: 0.0}
    came_from = {}

    heapq.heappush(
        open_heap,
        (heuristic(start, goal), counter, start)
    )

    while open_heap:
        _, _, current = heapq.heappop(open_heap)

        if current == goal:
            return reconstruct_path(came_from, current)

        current_cell = grid.get(current)

        for neighbor in grid.neighbors(current):
            neighbor_cell = grid.get(neighbor)

            if neighbor_cell.depth_m <= ship_draft_m:
                continue

            # Heading from current to neighbor.
            dr = neighbor[0] - current[0]
            dc = neighbor[1] - current[1]
            heading = math.degrees(math.atan2(dc, -dr)) % 360.0

            distance_km = 12.0 * math.sqrt(dr * dr + dc * dc)

            metrics = cell_metrics(
                neighbor_cell,
                heading,
                ship_speed_kn,
                ship_draft_m,
                load_fraction,
                distance_km,
            )

            if metrics is None:
                continue

            edge_cost = (
                weight_fuel * metrics["weather_adjusted_fuel_tons"]
                + weight_time * metrics["travel_hours"]
                + weight_weather * metrics["weather_penalty"]
                + weight_risk * (
                    metrics["storm_penalty"] + metrics["wave_risk"]
                )
            )

            tentative_g = g_score[current] + edge_cost

            if tentative_g < g_score.get(neighbor, float("inf")):
                came_from[neighbor] = current
                g_score[neighbor] = tentative_g

                # Conservative heuristic: geometric distance only.
                h = heuristic(neighbor, goal)
                f = tentative_g + h

                counter += 1
                heapq.heappush(
                    open_heap,
                    (f, counter, neighbor)
                )

    return None
