from math import radians, sin, cos, sqrt, atan2

# Ports of refuge across the Indian Ocean routing area
SAFE_PORTS = [
    {"name": "Mumbai", "lat": 18.9388, "lon": 72.8354},
    {"name": "Mormugao (Goa)", "lat": 15.4167, "lon": 73.8000},
    {"name": "Cochin", "lat": 9.9312, "lon": 76.2673},
    {"name": "Tuticorin", "lat": 8.7500, "lon": 78.1833},
    {"name": "Colombo", "lat": 6.9271, "lon": 79.8612},
    {"name": "Hambantota", "lat": 6.1200, "lon": 81.1100},
    {"name": "Trincomalee", "lat": 8.5600, "lon": 81.2300},
    {"name": "Chennai", "lat": 13.0827, "lon": 80.2707},
    {"name": "Visakhapatnam", "lat": 17.6833, "lon": 83.3000},
    {"name": "Paradip", "lat": 20.2667, "lon": 86.6667},
    {"name": "Chittagong", "lat": 22.3167, "lon": 91.8000},
    {"name": "Port Blair", "lat": 11.6667, "lon": 92.7333},
    {"name": "Penang", "lat": 5.4100, "lon": 100.3500},
    {"name": "Port Klang", "lat": 3.0000, "lon": 101.4000},
    {"name": "Singapore", "lat": 1.2644, "lon": 103.8400},
    {"name": "Salalah", "lat": 16.9500, "lon": 54.0000},
    {"name": "Muscat", "lat": 23.6300, "lon": 58.5700},
    {"name": "Jebel Ali (Dubai)", "lat": 24.9833, "lon": 55.0667},
    {"name": "Kandla", "lat": 23.0000, "lon": 70.2167},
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


def nearest_safe_port_info(lat, lon):
    """Return {'name', 'lat', 'lon', 'distance_km'} of the closest port of refuge."""
    best = min(SAFE_PORTS, key=lambda p: haversine(lat, lon, p["lat"], p["lon"]))
    return dict(best, distance_km=round(haversine(lat, lon, best["lat"], best["lon"]), 1))


def nearest_safe_port(lat, lon):
    return nearest_safe_port_info(lat, lon)["name"]
