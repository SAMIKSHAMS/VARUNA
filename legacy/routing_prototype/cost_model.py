import math
from routing_engine.weather_penalty import compute_weather_penalty


def angle_difference_deg(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


def current_component_along_heading(
    current_speed_kn: float,
    current_direction_deg: float,
    ship_heading_deg: float,
) -> float:
    """
    Positive = current component aligned with the ship heading.
    Negative = opposing current.

    Note: 'direction' convention must match the dataset convention.
    This demo treats the supplied direction as the vector's travel direction.
    """
    angle = math.radians(
        angle_difference_deg(current_direction_deg, ship_heading_deg)
    )
    return current_speed_kn * math.cos(angle)


def estimate_base_fuel_tons(
    distance_km: float,
    speed_kn: float,
    fuel_rate_tph: float = 2.0,
) -> float:
    """
    Prototype fuel model.

    speed_kn -> km/h
    travel_hours = distance / speed
    base fuel = hours * fuel rate
    """
    speed_kmh = speed_kn * 1.852
    travel_hours = distance_km / max(speed_kmh, 0.1)
    return travel_hours * fuel_rate_tph


def cell_metrics(
    cell,
    ship_heading_deg: float,
    ship_speed_kn: float,
    ship_draft_m: float,
    load_fraction: float,
    cell_distance_km: float,
):
    if cell.depth_m <= ship_draft_m:
        return None

    weather_penalty = compute_weather_penalty(
        cell.wave_height_m,
        cell.wave_direction_deg,
        ship_heading_deg,
    )

    current_component = current_component_along_heading(
        cell.current_speed_kn,
        cell.current_direction_deg,
        ship_heading_deg,
    )

    # Effective speed is increased by a favorable current and reduced
    # by an opposing current, bounded away from zero.
    effective_speed_kn = max(2.0, ship_speed_kn + current_component)

    travel_hours = cell_distance_km / (effective_speed_kn * 1.852)

    # Prototype base fuel rate. Load fraction increases consumption modestly.
    fuel_rate_tph = 2.0 * (1.0 + 0.35 * load_fraction)

    base_fuel = travel_hours * fuel_rate_tph
    weather_adjusted_fuel = base_fuel * weather_penalty

    storm_penalty = cell.storm_risk * 20.0
    wave_risk = min(cell.wave_height_m / 6.0, 1.0) * 10.0

    return {
        "distance_km": cell_distance_km,
        "effective_speed_kn": effective_speed_kn,
        "travel_hours": travel_hours,
        "base_fuel_tons": base_fuel,
        "weather_penalty": weather_penalty,
        "weather_adjusted_fuel_tons": weather_adjusted_fuel,
        "storm_penalty": storm_penalty,
        "wave_risk": wave_risk,
    }


def route_metrics(
    grid,
    route,
    ship_heading_deg: float,
    ship_speed_kn: float,
    ship_draft_m: float,
    load_fraction: float,
):
    total = {
        "distance_km": 0.0,
        "time_hours": 0.0,
        "fuel_tons": 0.0,
        "weather_penalty_sum": 0.0,
        "storm_risk_sum": 0.0,
        "wave_risk_sum": 0.0,
    }

    if len(route) < 2:
        return total

    for a, b in zip(route[:-1], route[1:]):
        ar, ac = a
        br, bc = b

        # One grid step = roughly 1/10 degree in this demo.
        distance_km = 12.0 * math.sqrt((br - ar) ** 2 + (bc - ac) ** 2)

        # Use direction of travel for each segment.
        heading = math.degrees(math.atan2(bc - ac, -(br - ar))) % 360.0

        metrics = cell_metrics(
            grid.get(b),
            heading,
            ship_speed_kn,
            ship_draft_m,
            load_fraction,
            distance_km,
        )

        if metrics is None:
            raise ValueError(f"Route enters unsafe shallow-water cell: {b}")

        total["distance_km"] += metrics["distance_km"]
        total["time_hours"] += metrics["travel_hours"]
        total["fuel_tons"] += metrics["weather_adjusted_fuel_tons"]
        total["weather_penalty_sum"] += metrics["weather_penalty"]
        total["storm_risk_sum"] += grid.get(b).storm_risk
        total["wave_risk_sum"] += metrics["wave_risk"]

    n = max(1, len(route) - 1)
    avg_storm = total["storm_risk_sum"] / n
    avg_wave_risk = total["wave_risk_sum"] / n

    total["avg_weather_penalty"] = total["weather_penalty_sum"] / n
    total["risk_score"] = min(
        100.0,
        100.0 * (0.70 * avg_storm + 0.30 * (avg_wave_risk / 10.0))
    )
    total["safety_score"] = max(0.0, 100.0 - total["risk_score"])

    # Prototype CII proxy, not a regulatory CII calculation.
    # Replace with the ship-specific regulatory formula/data later.
    co2_tons = total["fuel_tons"] * 3.114
    total["co2_tons"] = co2_tons
    total["cii_proxy"] = co2_tons / max(total["distance_km"], 1.0) * 100.0

    return total
