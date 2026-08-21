import requests


MARINE_API_URL = "https://marine-api.open-meteo.com/v1/marine"
WEATHER_API_URL = "https://api.open-meteo.com/v1/forecast"


def fetch_weather(lat: float, lon: float) -> dict:
    """
    Fetch current marine and wind conditions for one coordinate.

    Inputs:
        lat: latitude in decimal degrees
        lon: longitude in decimal degrees

    Returns:
        Dictionary containing wind, wave, and ocean-current data.

    Notes:
        - Wind speed is returned in knots.
        - Current speed is returned in knots.
        - Wave height is returned in metres.
        - Directions are returned in degrees.
        - This function does not invent cyclone/storm probability.
          A separate agreed data source/model is required for that field.
    """

    if not (-90 <= lat <= 90):
        raise ValueError("Latitude must be between -90 and 90.")

    if not (-180 <= lon <= 180):
        raise ValueError("Longitude must be between -180 and 180.")

    marine_params = {
        "latitude": lat,
        "longitude": lon,
        "current": (
            "wave_height,"
            "wave_direction,"
            "ocean_current_velocity,"
            "ocean_current_direction"
        ),
    }

    weather_params = {
        "latitude": lat,
        "longitude": lon,
        "current": "wind_speed_10m,wind_direction_10m",
        "wind_speed_unit": "kn",
    }

    marine_response = requests.get(
        MARINE_API_URL,
        params=marine_params,
        timeout=20,
    )
    marine_response.raise_for_status()

    weather_response = requests.get(
        WEATHER_API_URL,
        params=weather_params,
        timeout=20,
    )
    weather_response.raise_for_status()

    marine_data = marine_response.json()
    weather_data = weather_response.json()

    marine_current = marine_data["current"]
    weather_current = weather_data["current"]

    return {
        "lat": float(lat),
        "lon": float(lon),
        "wind_speed_kt": weather_current["wind_speed_10m"],
        "wind_direction_deg": weather_current["wind_direction_10m"],
        "wave_height_m": marine_current["wave_height"],
        "wave_direction_deg": marine_current["wave_direction"],
        "current_speed_kn": marine_current["ocean_current_velocity"],
        "current_direction_deg": marine_current["ocean_current_direction"],
    }


if __name__ == "__main__":
    # Simple manual test.
    result = fetch_weather(10.2, 65.0)

    print("VARUNA - GIRL 2 WEATHER")
    print("=" * 40)

    for key, value in result.items():
        print(f"{key}: {value}")
