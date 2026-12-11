import math
from routing_engine.weather_penalty import compute_weather_penalty, wrapped_relative_angle

def haversine_dist_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def calculate_heading(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlon = math.radians(lon2 - lon1)
    lat1_r = math.radians(lat1)
    lat2_r = math.radians(lat2)
    y = math.sin(dlon) * math.cos(lat2_r)
    x = math.cos(lat1_r) * math.sin(lat2_r) - math.sin(lat1_r) * math.cos(lat2_r) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0

def get_sea_aspect(relative_angle: float) -> str:
    if relative_angle <= 30.0:
        return "Head Seas (High Added Resistance)"
    elif relative_angle <= 65.0:
        return "Bow Quartering Seas"
    elif relative_angle <= 115.0:
        return "Beam Seas (Heavy Roll Motion)"
    elif relative_angle <= 150.0:
        return "Stern Quartering Seas"
    else:
        return "Following Seas (Favorable)"

def compute_route_weather_penalty_analysis(waypoints_with_weather: list, base_speed_kn: float, draft_m: float,
                                            ship_type: str = "container") -> dict:
    """
    Computes segment-by-segment hydrodynamic weather penalty analysis from real weather data.
    """
    if not waypoints_with_weather or len(waypoints_with_weather) < 2:
        return {
            "avg_penalty_multiplier": 1.0,
            "max_penalty_multiplier": 1.0,
            "total_weather_fuel_tons": 0.0,
            "severe_segments_count": 0,
            "segments": []
        }

    segments = []
    total_penalty = 0.0
    max_penalty = 0.0
    total_extra_fuel = 0.0
    severe_count = 0

    # Same fuel model as the route engine: base rate by ship type, cubic in speed, draft-adjusted
    st = (ship_type or "container").lower()
    base_rate = 3.2 if ("tanker" in st or "vlcc" in st) else (2.4 if "bulk" in st else 2.0)
    base_fuel_rate_tph = base_rate * math.pow(max(base_speed_kn, 1.0) / 18.0, 3.0) * (1.0 + 0.35 * (draft_m / 14.5))

    for i in range(len(waypoints_with_weather) - 1):
        w1 = waypoints_with_weather[i]
        w2 = waypoints_with_weather[i+1]

        lat1, lon1 = float(w1["lat"]), float(w1["lon"])
        lat2, lon2 = float(w2["lat"]), float(w2["lon"])

        dist_km = haversine_dist_km(lat1, lon1, lat2, lon2)
        dist_nm = dist_km * 0.539957
        heading = calculate_heading(lat1, lon1, lat2, lon2)

        wave_h = float(w2.get("wave_height_m") or w1.get("wave_height_m") or 1.8)
        wave_dir = float(w2.get("wave_direction_deg") if w2.get("wave_direction_deg") is not None else 90.0)
        wind_spd = float(w2.get("wind_speed_kt") or w1.get("wind_speed_kt") or 12.0)
        current_dir = float(w2.get("current_direction_deg") if w2.get("current_direction_deg") is not None else heading + 90.0)
        current_spd = float(w2.get("current_speed_kt") or w1.get("current_speed_kt") or 0.8)

        rel_wave_angle = wrapped_relative_angle(heading, wave_dir)
        penalty_mult = compute_weather_penalty(wave_h, wave_dir, heading)

        # Current component along vessel heading (current direction = direction it flows towards)
        curr_rel_angle = math.radians((current_dir - heading) % 360.0)
        curr_component = current_spd * math.cos(curr_rel_angle)

        speed_loss = (penalty_mult - 1.0) * 2.5
        eff_speed = max(3.0, base_speed_kn - speed_loss + curr_component)

        travel_hours = dist_km / (eff_speed * 1.852)
        base_fuel = travel_hours * base_fuel_rate_tph
        adjusted_fuel = base_fuel * penalty_mult
        extra_fuel = adjusted_fuel - base_fuel

        is_severe = (wave_h >= 3.0 or penalty_mult >= 1.30 or wind_spd >= 25.0)
        if is_severe:
            severe_count += 1

        total_penalty += penalty_mult
        total_extra_fuel += extra_fuel
        if penalty_mult > max_penalty:
            max_penalty = penalty_mult

        segments.append({
            "segment_id": i + 1,
            "from_point": {"lat": round(lat1, 3), "lon": round(lon1, 3)},
            "to_point": {"lat": round(lat2, 3), "lon": round(lon2, 3)},
            "distance_km": round(dist_km, 1),
            "distance_nm": round(dist_nm, 1),
            "heading_deg": round(heading, 1),
            "wave_height_m": round(wave_h, 2),
            "wave_direction_deg": round(wave_dir, 0),
            "wind_speed_kt": round(wind_spd, 1),
            "current_speed_kt": round(current_spd, 2),
            "current_component_kt": round(curr_component, 2),
            "sea_aspect": get_sea_aspect(rel_wave_angle),
            "relative_wave_angle_deg": round(rel_wave_angle, 1),
            "weather_penalty_multiplier": round(penalty_mult, 3),
            "speed_loss_knots": round(speed_loss, 2),
            "effective_speed_knots": round(eff_speed, 2),
            "extra_fuel_tons": round(extra_fuel, 2),
            "is_severe": is_severe,
            "risk_label": "HIGH" if is_severe else ("MEDIUM" if penalty_mult >= 1.15 else "LOW")
        })

    n = max(1, len(segments))
    avg_penalty = total_penalty / n

    return {
        "avg_penalty_multiplier": round(avg_penalty, 3),
        "max_penalty_multiplier": round(max_penalty, 3),
        "total_weather_fuel_tons": round(total_extra_fuel, 2),
        "severe_segments_count": severe_count,
        "segments": segments
    }
