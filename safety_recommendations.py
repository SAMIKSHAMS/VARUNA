from safe_reroute import generate_safe_reroute


def generate_safety_recommendations(route_assessment):
    """
    Convert Girl 3A safety assessment into captain recommendations.
    """

    avoid_cells = []
    critical_alerts = []

    reroute_required = False
    warning_message = "Route is safe."
    recommended_speed = "18 knots"
    estimated_delay = "0 hours"

    # -----------------------------------------
    # Check each waypoint
    # -----------------------------------------
    for waypoint in route_assessment["waypoints"]:

        lat = waypoint["lat"]
        lon = waypoint["lon"]

        if waypoint["restricted_zone_flag"]:
            reroute_required = True

            if (lat, lon) not in avoid_cells:
                avoid_cells.append((lat, lon))

            critical_alerts.append(
                f"Restricted zone near ({lat}, {lon})"
            )

        if waypoint["safety_level"] == "High":
            reroute_required = True

            if (lat, lon) not in avoid_cells:
                avoid_cells.append((lat, lon))

            critical_alerts.append(
                f"High-risk waypoint at ({lat}, {lon})"
            )

    # -----------------------------------------
    # Warning message
    # -----------------------------------------
    worst_point = route_assessment["worst_point"]

    if worst_point is not None:

        warning_message = (
            f"High-risk area near "
            f"({worst_point['lat']}, {worst_point['lon']}). "
            f"Cyclone probability: "
            f"{worst_point['cyclone_probability']}"
        )

    # -----------------------------------------
    # Speed recommendation
    # -----------------------------------------
    route_risk = route_assessment["route_risk_score"]

    if route_risk >= 70:
        recommended_speed = "12 knots"

    elif route_risk >= 40:
        recommended_speed = "14 knots"

    else:
        recommended_speed = "18 knots"

    # -----------------------------------------
    # Generate real safe reroute
    # -----------------------------------------
    reroute_metrics = None
    safe_alternative_route = []

    if reroute_required:

        reroute_metrics = generate_safe_reroute()

        safe_alternative_route = reroute_metrics["waypoints"]

        original_eta = 10.0
        new_eta = reroute_metrics["eta_hours"]

        estimated_delay = f"{round(new_eta - original_eta, 1)} hours"

    # -----------------------------------------
    # Temporary safe port
    # -----------------------------------------
    nearest_safe_port = "Colombo"

    # -----------------------------------------
    # Final output
    # -----------------------------------------
    return {
        "reroute_required": reroute_required,
        "avoid_cells": avoid_cells,
        "warning_message": warning_message,
        "recommended_speed": recommended_speed,
        "estimated_delay": estimated_delay,
        "safe_alternative_route": safe_alternative_route,
        "nearest_safe_port": nearest_safe_port,
        "critical_alerts": critical_alerts,
    }