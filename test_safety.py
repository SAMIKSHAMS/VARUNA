from safety_risk import (
    WaypointWeather,
    ShipProfile,
    assess_route_safety
)

import json


# ============================================================
# TEST ROUTE
# ============================================================

route = [

    # Normal waypoint
    WaypointWeather(
        lat=10.2,
        lon=65.0,
        eta="2026-08-22T18:00:00Z",
        wind_speed_kt=30,
        wave_height_m=3.6,
        current_speed_kt=2.1,
        storm_probability=0.35,
        depth_m=2800
    ),

    # Piracy hotspot test
    # Gulf of Aden: approximately 11-15 N, 43-52 E
    WaypointWeather(
        lat=13.0,
        lon=48.0,
        eta="2026-08-22T20:00:00Z",
        wind_speed_kt=22,
        wave_height_m=2.4,
        current_speed_kt=1.2,
        storm_probability=0.15,
        depth_m=3000
    ),

    # Restricted-zone test
    # Our temporary restricted zone:
    # Latitude: 8-9
    # Longitude: 70-71
    WaypointWeather(
        lat=8.5,
        lon=70.5,
        eta="2026-08-22T22:00:00Z",
        wind_speed_kt=38,
        wave_height_m=4.8,
        current_speed_kt=3.2,
        storm_probability=0.55,
        depth_m=2500
    )
]


# ============================================================
# SHIP PROFILE
# ============================================================

ship = ShipProfile(
    draft_m=12.0,
    safe_wave_limit_m=4.5,
    safe_wind_limit_kt=35
)


# ============================================================
# RUN SAFETY ASSESSMENT
# ============================================================

result = assess_route_safety(
    route,
    ship
)


# ============================================================
# DISPLAY COMPLETE RESULT
# ============================================================

print()
print("==============================================")
print("        VARUNA - SAFETY RISK TEST")
print("==============================================")
print()

print(json.dumps(result, indent=4))


# ============================================================
# EASY-TO-READ SUMMARY
# ============================================================

print()
print("==============================================")
print("             SAFETY SUMMARY")
print("==============================================")

print()

print(
    "Average Route Risk:",
    result["route_risk_score"]
)

print(
    "Worst Point Risk:",
    result["route_worst_risk_score"]
)

print(
    "Route Safety Level:",
    result["route_safety_level"]
)

print(
    "Any Restricted Zone:",
    result["any_restricted_zone"]
)

print()

print("-------------- WAYPOINT RESULTS -------------")

for i, waypoint in enumerate(
    result["waypoints"],
    start=1
):

    print()

    print("Waypoint", i)

    print(
        "Location:",
        waypoint["lat"],
        waypoint["lon"]
    )

    print(
        "Risk Score:",
        waypoint["risk_score"]
    )

    print(
        "Safety Level:",
        waypoint["safety_level"]
    )

    print(
        "Cyclone Probability:",
        waypoint["cyclone_probability"]
    )

    print(
        "Wave Risk:",
        waypoint["wave_risk"]
    )

    print(
        "Wind Risk:",
        waypoint["wind_risk"]
    )

    print(
        "Current Risk:",
        waypoint["current_risk"]
    )

    print(
        "Shallow Water Risk:",
        waypoint["shallow_water_risk"]
    )

    print(
        "Piracy Risk:",
        waypoint["piracy_risk"]
    )

    print(
        "Restricted Zone:",
        waypoint["restricted_zone_flag"]
    )

print()
print("==============================================")
print("                 TEST COMPLETE")
print("==============================================")