from safety_risk import assess_route_from_dict

import json


# ============================================================
# ROUTE DATA FROM A* / WEATHER PIPELINE
# ============================================================

route_data = [

    {
        "lat": 10.2,
        "lon": 65.0,
        "eta": "2026-08-22T18:00:00Z",

        "wind_speed_kt": 30,
        "wave_height_m": 3.6,
        "current_speed_kt": 2.1,
        "storm_probability": 0.35,
        "depth_m": 2800
    },

    {
        "lat": 10.8,
        "lon": 65.5,
        "eta": "2026-08-22T20:00:00Z",

        "wind_speed_kt": 22,
        "wave_height_m": 2.4,
        "current_speed_kt": 1.2,
        "storm_probability": 0.15,
        "depth_m": 3000
    },

    {
        "lat": 11.5,
        "lon": 66.0,
        "eta": "2026-08-22T22:00:00Z",

        "wind_speed_kt": 38,
        "wave_height_m": 4.8,
        "current_speed_kt": 3.2,
        "storm_probability": 0.55,
        "depth_m": 2500
    }
]


# ============================================================
# SHIP DATA
# ============================================================

ship_data = {

    "draft_m": 12.0,

    "safe_wave_limit_m": 4.5,

    "safe_wind_limit_kt": 35

}


# ============================================================
# CALL SAFETY MODULE
# ============================================================

result = assess_route_from_dict(
    route_data,
    ship_data
)


# ============================================================
# DISPLAY RESULT
# ============================================================

print()

print("==============================================")
print("       SAFETY MODULE - DICTIONARY TEST")
print("==============================================")

print()

print(json.dumps(result, indent=4))

print()

print("==============================================")
print("             OPTIMIZER VALUES")
print("==============================================")

print()

print(
    "Average Risk:",
    result["route_risk_score"]
)

print(
    "Worst-Case Risk:",
    result["route_worst_risk_score"]
)

print(
    "Safety Level:",
    result["route_safety_level"]
)

print(
    "Restricted Zone:",
    result["any_restricted_zone"]
)

print()

print("==============================================")