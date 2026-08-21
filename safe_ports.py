
from math import radians, sin, cos, sqrt, atan2

# Demo safe port database
SAFE_PORTS = [
    {"name": "Colombo", "lat": 6.9271, "lon": 79.8612},
    {"name": "Cochin", "lat": 9.9312, "lon": 76.2673},
    {"name": "Mumbai", "lat": 18.9388, "lon": 72.8354},
    {"name": "Chennai", "lat": 13.0827, "lon": 80.2707},
]


def haversine(lat1, lon1, lat2, lon2):
    R = 6371  # km

    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)

    a = (
        sin(dlat / 2) ** 2
        + cos(radians(lat1))
        * cos(radians(lat2))
        * sin(dlon / 2) ** 2
    )

    c = 2 * atan2(sqrt(a), sqrt(1 - a))

    return R * c


def nearest_safe_port(lat, lon):

    nearest = None
    shortest = float("inf")

    for port in SAFE_PORTS:

        distance = haversine(
            lat,
            lon,
            port["lat"],
            port["lon"],
        )

        if distance < shortest:
            shortest = distance
            nearest = port["name"]

    return nearest