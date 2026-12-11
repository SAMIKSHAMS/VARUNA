# Weather Module (legacy prototype)

## Purpose

The weather module provides live wind, wave, and ocean-current data for a latitude/longitude.

## Main function

```python
from weather_fetch import fetch_weather

weather = fetch_weather(10.2, 65.0)
```

## Output

```python
{
    "lat": 10.2,
    "lon": 65.0,
    "wind_speed_kt": 18.5,
    "wind_direction_deg": 92,
    "wave_height_m": 2.4,
    "wave_direction_deg": 90,
    "current_speed_kn": 1.2,
    "current_direction_deg": 110
}
```

## Important

The module does not fabricate `storm_probability`. the safety risk module currently expects that field, so the team should connect a separate agreed storm/cyclone data source or model before using live weather data for cyclone risk.

## Test

From the VARUNA folder:

```powershell
py test_weather.py
```

The test requires internet access because it calls the Open-Meteo APIs.
