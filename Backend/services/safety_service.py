from services import bathymetry
from safety_engine.safety_risk import assess_route

# Weather / route fields carried through to each assessed waypoint for the UI
_PASSTHROUGH = ("wind_direction_deg", "wave_direction_deg", "current_direction_deg", "source", "fields_available",
                "coast_clearance_km", "eta_utc", "eta_hours", "eta_epoch", "forecast_valid_time_utc",
                "retrieved_at_utc", "data_age_s", "beyond_horizon", "cum_km", "cum_fuel_t",
                "cyclone_risk", "cyclone_zone", "cyclone_distance_km", "cyclone_id", "cyclone_name",
                "cyclone_model_applied", "depth_m", "depth_status", "depth_note", "required_depth_m",
                "extra_fields_available", "wave_period_s", "swell_wave_height_m", "swell_wave_direction_deg",
                "swell_wave_period_s", "wind_wave_height_m", "precipitation_mm", "pressure_hpa",
                "cell_reused_km", "forecast_cell", "marine_horizon_end_utc")


def add_depth(weather, draft_m, port_zone_flags, route_conflicts=()):
    """
    Gridded depth and its classification at every waypoint (in place). A waypoint is only a
    'conflict' if the route-level check found a sustained shallow stretch within 25 km of it.
    """
    for w, in_port in zip(weather, port_zone_flags):
        status, info = bathymetry.classify(w["lat"], w["lon"], draft_m, w.get("coast_clearance_km"), in_port)
        if status == "conflict" and not any(bathymetry._haversine_km(w["lat"], w["lon"], c["lat"], c["lon"]) < 25.0
                                            for c in route_conflicts):
            status, info = "unverified", dict(info, reason="short shallow patch in grid: not conclusive")
        w.update(depth_m=info.get("grid_depth_m"), depth_status=status, required_depth_m=info["required_depth_m"],
                 depth_note=info.get("reason"))
    return weather


def calculate_route_safety(weather, vessel):
    """Safety assessment of a route from its per-waypoint weather / depth records."""
    result = assess_route(weather, vessel)
    for assessed, wx in zip(result.get("waypoints", []), weather):
        for field in _PASSTHROUGH:
            if field in wx:
                assessed[field] = wx[field]
    return result
