import math


def wrapped_relative_angle(ship_heading: float, wave_direction: float) -> float:
    """Smallest angle between ship heading and wave direction, in degrees."""
    relative_angle = abs(ship_heading - wave_direction) % 360.0
    if relative_angle > 180.0:
        relative_angle = 360.0 - relative_angle
    return relative_angle


def compute_weather_penalty(
    wave_height: float,
    wave_direction: float,
    ship_heading: float,
) -> float:
    """
    Directional added-resistance multiplier (>= 1.0) on fuel burn.

    wave_direction is the direction waves come FROM (Open-Meteo convention), so
    0° relative angle = head seas, 90° = beam seas, 180° = following seas.

    Added resistance grows roughly with H^1.5 and is largest in head seas:
      head seas   : 1 + 0.06 * H^1.5   (4 m -> ~1.48x, 1 m -> ~1.06x)
      following   : 1 + 0.02 * H^1.5   (4 m -> ~1.16x)

    This is an engineering prototype model, not a calibrated vessel
    resistance/fuel-performance model.
    """
    relative_angle = wrapped_relative_angle(ship_heading, wave_direction)
    heading_weight = (1.0 + math.cos(math.radians(relative_angle))) / 2.0  # 1 head .. 0 following
    h = max(0.0, wave_height)
    return 1.0 + (0.02 + 0.04 * heading_weight) * math.pow(h, 1.5)
