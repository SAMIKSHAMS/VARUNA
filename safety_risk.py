from dataclasses import dataclass


# ============================================================
# INPUT DATA STRUCTURES
# ============================================================

@dataclass
class WaypointWeather:
    lat: float
    lon: float
    eta: str

    wind_speed_kt: float
    wave_height_m: float
    current_speed_kt: float
    storm_probability: float
    depth_m: float


@dataclass
class ShipProfile:
    draft_m: float
    safe_wave_limit_m: float
    safe_wind_limit_kt: float


# ============================================================
# INDIVIDUAL RISK CALCULATIONS
# ============================================================

def calculate_wind_risk(wind_speed_kt, safe_wind_limit_kt):

    ratio = wind_speed_kt / safe_wind_limit_kt

    if ratio >= 1.2:
        return 100
    elif ratio >= 1.0:
        return 80
    elif ratio >= 0.8:
        return 60
    elif ratio >= 0.5:
        return 30
    else:
        return 10


def calculate_wave_risk(wave_height_m, safe_wave_limit_m):

    ratio = wave_height_m / safe_wave_limit_m

    if ratio >= 1.2:
        return 100
    elif ratio >= 1.0:
        return 80
    elif ratio >= 0.8:
        return 60
    elif ratio >= 0.5:
        return 30
    else:
        return 10


def calculate_current_risk(current_speed_kt):

    if current_speed_kt >= 4:
        return 100
    elif current_speed_kt >= 3:
        return 75
    elif current_speed_kt >= 2:
        return 50
    elif current_speed_kt >= 1:
        return 25
    else:
        return 10


def calculate_cyclone_risk(storm_probability):

    return min(storm_probability * 100, 100)


def calculate_shallow_water_risk(depth_m, draft_m):

    safe_depth = draft_m * 1.5

    if depth_m <= draft_m:
        return 100
    elif depth_m <= safe_depth:
        return 70
    elif depth_m <= draft_m * 2:
        return 30
    else:
        return 10


# ============================================================
# STATIC HAZARD DATA
# ============================================================

# Temporary MVP piracy hotspots.
# These can later be replaced with real GeoJSON data.

PIRACY_HOTSPOTS = [

    {
        "name": "Gulf of Aden",
        "lat_min": 11,
        "lat_max": 15,
        "lon_min": 43,
        "lon_max": 52
    },

    {
        "name": "Malacca Strait",
        "lat_min": 1,
        "lat_max": 6,
        "lon_min": 98,
        "lon_max": 104
    }
]


# Temporary MVP restricted zone.
# Replace with real maritime restricted-zone GeoJSON later.

RESTRICTED_ZONES = [

    {
        "name": "Example Restricted Zone",
        "lat_min": 8,
        "lat_max": 9,
        "lon_min": 70,
        "lon_max": 71
    }
]


def check_piracy_risk(lat, lon):

    for zone in PIRACY_HOTSPOTS:

        if (
            zone["lat_min"] <= lat <= zone["lat_max"]
            and
            zone["lon_min"] <= lon <= zone["lon_max"]
        ):
            return 70

    return 10


def check_restricted_zone(lat, lon):

    for zone in RESTRICTED_ZONES:

        if (
            zone["lat_min"] <= lat <= zone["lat_max"]
            and
            zone["lon_min"] <= lon <= zone["lon_max"]
        ):
            return True

    return False


# ============================================================
# SAFETY LEVEL
# ============================================================

def get_safety_level(risk_score):

    if risk_score >= 70:
        return "High"

    elif risk_score >= 40:
        return "Medium"

    else:
        return "Low"


# ============================================================
# SINGLE WAYPOINT SAFETY ASSESSMENT
# ============================================================

def assess_point_safety(waypoint, ship):

    # Calculate individual risks

    wind_risk = calculate_wind_risk(
        waypoint.wind_speed_kt,
        ship.safe_wind_limit_kt
    )

    wave_risk = calculate_wave_risk(
        waypoint.wave_height_m,
        ship.safe_wave_limit_m
    )

    current_risk = calculate_current_risk(
        waypoint.current_speed_kt
    )

    cyclone_risk = calculate_cyclone_risk(
        waypoint.storm_probability
    )

    shallow_water_risk = calculate_shallow_water_risk(
        waypoint.depth_m,
        ship.draft_m
    )

    piracy_risk = check_piracy_risk(
        waypoint.lat,
        waypoint.lon
    )

    restricted_zone = check_restricted_zone(
        waypoint.lat,
        waypoint.lon
    )


    # ========================================================
    # WEIGHTED RISK SCORE
    #
    # Wave       = 30%
    # Wind       = 20%
    # Cyclone    = 20%
    # Current    = 15%
    # Shallow    = 5%
    # Piracy     = 10%
    #
    # Total      = 100%
    # ========================================================

    risk_score = (

        wave_risk * 0.30

        + wind_risk * 0.20

        + cyclone_risk * 0.20

        + current_risk * 0.15

        + shallow_water_risk * 0.05

        + piracy_risk * 0.10

    )


    # Restricted zone means maximum risk

    if restricted_zone:

        risk_score = 100


    # Keep score between 0 and 100

    risk_score = round(
        min(risk_score, 100),
        1
    )


    # ========================================================
    # OUTPUT
    # ========================================================

    return {

        "lat": waypoint.lat,

        "lon": waypoint.lon,

        "eta": waypoint.eta,

        "risk_score": risk_score,

        "safety_level":
            get_safety_level(risk_score),

        "cyclone_probability":
            f"{waypoint.storm_probability * 100:.0f}%",

        "wave_risk":
            get_safety_level(wave_risk),

        "wind_risk":
            get_safety_level(wind_risk),

        "current_risk":
            get_safety_level(current_risk),

        "shallow_water_risk":
            get_safety_level(shallow_water_risk),

        "piracy_risk":
            get_safety_level(piracy_risk),

        "restricted_zone_flag":
            restricted_zone
    }


# ============================================================
# ROUTE SAFETY ASSESSMENT
# ============================================================

def assess_route_safety(route, ship):

    # Handle empty route

    if not route:

        return {

            "route_risk_score": 0,

            "route_worst_risk_score": 0,

            "route_safety_level": "Low",

            "any_restricted_zone": False,

            "worst_point": None,

            "waypoints": []

        }


    # Assess every waypoint

    results = []


    for waypoint in route:

        result = assess_point_safety(
            waypoint,
            ship
        )

        results.append(result)


    # Extract risk scores

    scores = [

        point["risk_score"]

        for point in results

    ]


    # Average route risk

    average_risk = (

        sum(scores) / len(scores)

    )


    # Find the most dangerous waypoint

    worst_point = max(

        results,

        key=lambda point:
            point["risk_score"]

    )


    # Check whether any waypoint enters
    # a restricted zone

    any_restricted = any(

        point["restricted_zone_flag"]

        for point in results

    )


    # ========================================================
    # ROUTE OUTPUT
    # ========================================================

    return {

        "route_risk_score":
            round(average_risk, 1),

        "route_worst_risk_score":
            worst_point["risk_score"],

        "route_safety_level":
            get_safety_level(
                worst_point["risk_score"]
            ),

        "any_restricted_zone":
            any_restricted,

        "worst_point":
            worst_point,

        "waypoints":
            results

    }

# ============================================================
# SIMPLE INTEGRATION INTERFACE
# ============================================================

def assess_route_from_dict(route_data, ship_data):

    route = []

    for point in route_data:

        waypoint = WaypointWeather(

            lat=point["lat"],

            lon=point["lon"],

            eta=point["eta"],

            wind_speed_kt=point["wind_speed_kt"],

            wave_height_m=point["wave_height_m"],

            current_speed_kt=point["current_speed_kt"],

            storm_probability=point["storm_probability"],

            depth_m=point["depth_m"]

        )

        route.append(waypoint)


    ship = ShipProfile(

        draft_m=ship_data["draft_m"],

        safe_wave_limit_m=ship_data["safe_wave_limit_m"],

        safe_wind_limit_kt=ship_data["safe_wind_limit_kt"]

    )


    return assess_route_safety(
        route,
        ship
    )