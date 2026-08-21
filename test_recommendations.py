# ============================================================
# VARUNA - GIRL 3B TEST
# ============================================================

from safety_risk import (
    WaypointWeather,
    ShipProfile,
    assess_route_safety
)

from safety_recommendations import (
    generate_safety_recommendations
)


# ============================================================
# TEST ROUTE
# Same route used in Girl 3A
# ============================================================

route = [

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
# STEP 1
# Run Girl 3A
# ============================================================

assessment = assess_route_safety(
    route,
    ship
)


# ============================================================
# STEP 2
# Run Girl 3B
# ============================================================

recommendations = generate_safety_recommendations(
    assessment
)


# ============================================================
# DISPLAY RESULT
# ============================================================

print()
print("==============================================")
print("       VARUNA - GIRL 3B TEST")
print("==============================================")

print()

print(
    "Reroute Required:",
    recommendations["reroute_required"]
)

print()

print(
    "Warning:",
    recommendations["warning_message"]
)

print()

print(
    "Recommended Speed:",
    recommendations["recommended_speed"]
)

print()

print(
    "Estimated Delay:",
    recommendations["estimated_delay"]
)

print()

print(
    "Nearest Safe Port:",
    recommendations["nearest_safe_port"]
)
print()

print("Alternative Route (first five waypoints):")

for waypoint in recommendations["safe_alternative_route"][:5]:
    print(" ", waypoint)

print()

print("Avoid Cells:")

for cell in recommendations["avoid_cells"]:

    print(
        " ",
        cell
    )

print()

print("Safe Alternative Route:")

for waypoint in recommendations["safe_alternative_route"]:

    print(
        " ",
        waypoint
    )

print()

print("Critical Alerts:")

for alert in recommendations["critical_alerts"]:

    print(
        " ",
        alert
    )

print()

print("==============================================")
print("              TEST COMPLETE")
print("==============================================")