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
    Prototype directional wave/weather multiplier.

    0°   -> head-on according to the project's chosen convention
    90°  -> side-on
    180° -> following seas

    This is an engineering prototype model, not a calibrated vessel
    resistance/fuel-performance model.
    """
    relative_angle = wrapped_relative_angle(ship_heading, wave_direction)

    direction_factor = 1.0 + 0.5 * math.cos(math.radians(relative_angle))
    wave_factor = 1.0 + (max(0.0, wave_height) / 10.0)

    return direction_factor * wave_factor
