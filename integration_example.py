from safety_risk import (
    WaypointWeather,
    ShipProfile,
    assess_route_safety
)


# ============================================================
# EXAMPLE CANDIDATE ROUTE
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
        lat=10.8,
        lon=65.5,
        eta="2026-08-22T20:00:00Z",
        wind_speed_kt=22,
        wave_height_m=2.4,
        current_speed_kt=1.2,
        storm_probability=0.15,
        depth_m=3000
    ),

    WaypointWeather(
        lat=11.5,
        lon=66.0,
        eta="2026-08-22T22:00:00Z",
        wind_speed_kt=38,
        wave_height_m=4.8,
        current_speed_kt=3.2,
        storm_probability=0.55,
        depth_m=2500
    )
]


# ============================================================
# SHIP INFORMATION
# ============================================================

ship = ShipProfile(
    draft_m=12.0,
    safe_wave_limit_m=4.5,
    safe_wind_limit_kt=35
)


# ============================================================
# CALL GIRL 3A SAFETY MODULE
# ============================================================

safety_result = assess_route_safety(
    route,
    ship
)


# ============================================================
# VALUES THAT NSGA-II CAN USE
# ============================================================

safety_objective = safety_result[
    "route_worst_risk_score"
]

average_risk = safety_result[
    "route_risk_score"
]


# ============================================================
# OUTPUT FOR ROUTE OPTIMIZER
# ============================================================

print()
print("==============================================")
print("       ROUTE OPTIMIZER INPUT")
print("==============================================")
print()

print(
    "Average Safety Risk:",
    average_risk
)

print(
    "Worst-Case Safety Risk:",
    safety_objective
)

print(
    "Safety Level:",
    safety_result["route_safety_level"]
)

print(
    "Restricted Zone:",
    safety_result["any_restricted_zone"]
)

print()


# ============================================================
# NSGA-II SAFETY OBJECTIVE
# ============================================================

print("----------------------------------------------")
print("NSGA-II SAFETY OBJECTIVE")
print("----------------------------------------------")

print()

print(
    "Objective to MINIMIZE:",
    safety_objective
)

print()

print(
    "Lower risk = safer route"
)

print(
    "Higher risk = more dangerous route"
)

print()
print("==============================================")