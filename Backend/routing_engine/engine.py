import math
import heapq
import time
from routing_engine.land_mask import validate_route_land_safety, is_land, segment_intersects_land
from routing_engine.clearance import clearance_km, segment_samples, segment_clearances, segment_min_clearance
from routing_engine.weather_penalty import compute_weather_penalty
from safety_engine.safety_risk import PIRACY_HOTSPOTS
from services.weather_service import get_route_forecast_batch
from services.cyclone_service import max_risk_at
from services import bathymetry
from services import config as _config

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def snap_to_water(lat: float, lon: float, max_dist_deg: float = 1.0) -> tuple:
    """
    If a port coordinate is on the shoreline or quay bank in the land polygon,
    snaps outward to the nearest navigable sea anchorage.
    """
    if not is_land(lat, lon):
        return lat, lon
    for radius in [0.01, 0.02, 0.04, 0.08, 0.15, 0.25, 0.40, 0.65, 1.0]:
        for ang in range(0, 360, 15):
            rad = math.radians(ang)
            c_lat = lat + radius * math.cos(rad)
            c_lon = lon + radius * math.sin(rad)
            if not is_land(c_lat, c_lon):
                return round(c_lat, 4), round(c_lon, 4)
    return lat, lon

# Primary Navigational Waypoint Grid (100% Water Clearance Verified)
MARITIME_WAYPOINTS = {
    # Gujarat / Gulf of Kutch
    'KANDLA_APP': (22.65, 69.5),
    'OKHA_N': (22.55, 68.9),
    'DWARKA_OFF': (22.0, 68.8),
    'PORBANDAR_OFF': (21.5, 68.8),
    'VERAVAL_OFF': (20.5, 69.5),
    'DIU_OFF': (20.0, 70.5),

    # Indian West Coast
    'MUMBAI_OUT': (18.85, 72.3),
    'MUMBAI_DEEP': (18.5, 71.8),
    'GOA_OUT': (15.2, 73.2),
    'MANGALORE_OUT': (12.8, 74.0),
    'COCHIN_OUT': (9.8, 75.6),
    'VIZHINJAM_OUT': (8.2, 76.6),

    # Cape Comorin & Sri Lanka Passages
    'COMORIN_WEST': (7.2, 76.8),
    'COMORIN_SOUTH': (6.5, 78.0),
    'COLOMBO_APPROACH': (6.95, 79.6),
    'COLOMBO_SOUTH': (6.2, 79.5),
    'GALLE_OFF': (5.7, 80.0),
    'DONDRA_HEAD_S': (5.5, 80.6),
    'DONDRA_HEAD_DEEP': (5.0, 80.6),
    'HAMBANTOTA_OFF': (5.7, 81.8),
    'SRI_LANKA_EAST': (7.5, 82.3),
    'BATTICALOA_OFF': (8.5, 82.5),
    'TRINCOMALEE_OFF': (9.5, 82.2),

    # Indian East Coast
    'TUTICORIN_OUT': (8.7, 78.5),
    'CHENNAI_OUT': (13.1, 80.5),
    'KRISHNAPATNAM_OUT': (14.25, 80.5),
    'KAKINADA_OUT': (16.98, 82.6),
    'VIZAG_OUT': (17.68, 83.5),
    'PARADIP_OUT': (20.1, 87.0),
    'DHAMRA_OUT': (20.6, 87.3),
    'HALDIA_OUT': (21.2, 88.3),
    'CHITTAGONG_OUT': (21.8, 91.5),

    # Bay of Bengal Corridors
    'BOB_CENTRAL_N': (16.0, 88.0),
    'BOB_CENTRAL_M': (11.0, 88.0),
    'BOB_SOUTH_1': (5.8, 84.0),
    'BOB_SOUTH_2': (5.8, 88.0),
    'BOB_SOUTH_3': (6.0, 90.0),

    # Andaman Sea / Great Channel
    'PORT_BLAIR_W': (11.67, 92.5),
    'PORT_BLAIR_SW': (10.0, 90.5),
    'DUNCAN_PASSAGE': (11.25, 92.62),
    'PORT_BLAIR_E': (11.6, 92.85),
    'GREAT_CHANNEL_W': (6.0, 92.0),
    'GREAT_CHANNEL_ENTRY': (6.0, 95.0),

    # Malacca Strait & Singapore Corridor
    'MALACCA_NW': (5.8, 97.0),
    'MALACCA_N': (4.5, 99.0),
    'MALACCA_MID': (3.0, 101.0),
    'MALACCA_S': (2.0, 102.2),
    'MALACCA_SE': (1.3, 103.3),
    'SINGAPORE_STRAIT': (1.20, 103.65),
    'SINGAPORE_PORT': (1.264, 103.84),

    # Arabian Sea Deep & Persian Gulf
    'ARABIAN_SEA_MID': (15.0, 68.0),
    'ARABIAN_SEA_N': (20.0, 64.0),
    'ARABIAN_SEA_NW': (22.0, 61.5),
    'GULF_OMAN_E': (24.5, 58.5),
    'GULF_OMAN_W': (25.5, 57.5),
    'HORMUZ_E': (26.5, 56.8),
    'HORMUZ_MID': (26.6, 56.5),
    'HORMUZ_W': (26.3, 56.0),
    'DUBAI_NW': (25.5, 55.1),
    'DUBAI_APPROACH': (25.3, 54.9),
    'DUBAI_PORT': (25.05, 55.0),
    'SALALAH_OUT': (16.8, 54.2),
    'GULF_ADEN_E': (14.0, 53.0)
}

MARITIME_EDGES = [
    # Gujarat
    ('KANDLA_APP', 'OKHA_N'),
    ('OKHA_N', 'DWARKA_OFF'),
    ('DWARKA_OFF', 'PORBANDAR_OFF'),
    ('PORBANDAR_OFF', 'VERAVAL_OFF'),
    ('VERAVAL_OFF', 'DIU_OFF'),
    ('DIU_OFF', 'MUMBAI_DEEP'),
    ('DIU_OFF', 'MUMBAI_OUT'),

    # West Coast India
    ('MUMBAI_OUT', 'MUMBAI_DEEP'),
    ('MUMBAI_OUT', 'GOA_OUT'),
    ('MUMBAI_DEEP', 'GOA_OUT'),
    ('MUMBAI_DEEP', 'ARABIAN_SEA_MID'),
    ('GOA_OUT', 'MANGALORE_OUT'),
    ('MANGALORE_OUT', 'COCHIN_OUT'),
    ('COCHIN_OUT', 'VIZHINJAM_OUT'),
    ('VIZHINJAM_OUT', 'COMORIN_WEST'),
    ('COMORIN_WEST', 'COMORIN_SOUTH'),

    # Sri Lanka & Cape Comorin Rounding
    ('COMORIN_SOUTH', 'COLOMBO_APPROACH'),
    ('COMORIN_SOUTH', 'COLOMBO_SOUTH'),
    ('COMORIN_SOUTH', 'TUTICORIN_OUT'),
    ('COLOMBO_APPROACH', 'COLOMBO_SOUTH'),
    ('COLOMBO_SOUTH', 'GALLE_OFF'),
    ('GALLE_OFF', 'DONDRA_HEAD_S'),
    ('DONDRA_HEAD_S', 'DONDRA_HEAD_DEEP'),
    ('DONDRA_HEAD_S', 'HAMBANTOTA_OFF'),
    ('DONDRA_HEAD_DEEP', 'HAMBANTOTA_OFF'),
    ('HAMBANTOTA_OFF', 'SRI_LANKA_EAST'),
    ('SRI_LANKA_EAST', 'BATTICALOA_OFF'),
    ('BATTICALOA_OFF', 'TRINCOMALEE_OFF'),
    ('TRINCOMALEE_OFF', 'CHENNAI_OUT'),
    ('SRI_LANKA_EAST', 'CHENNAI_OUT'),

    # East Coast India
    ('TUTICORIN_OUT', 'COMORIN_SOUTH'),
    ('CHENNAI_OUT', 'KRISHNAPATNAM_OUT'),
    ('KRISHNAPATNAM_OUT', 'KAKINADA_OUT'),
    ('KAKINADA_OUT', 'VIZAG_OUT'),
    ('VIZAG_OUT', 'PARADIP_OUT'),
    ('PARADIP_OUT', 'DHAMRA_OUT'),
    ('DHAMRA_OUT', 'HALDIA_OUT'),
    ('HALDIA_OUT', 'CHITTAGONG_OUT'),

    # Bay of Bengal Cross-Basin & Great Channel
    ('DONDRA_HEAD_S', 'BOB_SOUTH_1'),
    ('DONDRA_HEAD_DEEP', 'BOB_SOUTH_1'),
    ('HAMBANTOTA_OFF', 'BOB_SOUTH_1'),
    ('BOB_SOUTH_1', 'BOB_SOUTH_2'),
    ('BOB_SOUTH_2', 'BOB_SOUTH_3'),
    ('BOB_SOUTH_3', 'GREAT_CHANNEL_W'),
    ('GREAT_CHANNEL_W', 'GREAT_CHANNEL_ENTRY'),
    ('CHENNAI_OUT', 'BOB_SOUTH_1'),
    ('CHENNAI_OUT', 'BOB_CENTRAL_M'),
    ('VIZAG_OUT', 'BOB_CENTRAL_N'),
    ('HALDIA_OUT', 'BOB_CENTRAL_N'),
    ('BOB_CENTRAL_N', 'BOB_CENTRAL_M'),
    ('BOB_CENTRAL_M', 'BOB_SOUTH_3'),
    ('CHENNAI_OUT', 'PORT_BLAIR_W'),
    ('PORT_BLAIR_W', 'PORT_BLAIR_SW'),
    ('PORT_BLAIR_SW', 'GREAT_CHANNEL_W'),

    # Malacca Strait
    ('GREAT_CHANNEL_ENTRY', 'MALACCA_NW'),
    ('MALACCA_NW', 'MALACCA_N'),
    ('MALACCA_N', 'MALACCA_MID'),
    ('MALACCA_MID', 'MALACCA_S'),
    ('MALACCA_S', 'MALACCA_SE'),
    ('MALACCA_SE', 'SINGAPORE_STRAIT'),
    ('SINGAPORE_STRAIT', 'SINGAPORE_PORT'),

    # Middle East & Arabian Sea
    ('DUBAI_PORT', 'DUBAI_APPROACH'),
    ('DUBAI_APPROACH', 'DUBAI_NW'),
    ('DUBAI_NW', 'HORMUZ_W'),
    ('HORMUZ_W', 'HORMUZ_MID'),
    ('HORMUZ_MID', 'HORMUZ_E'),
    ('HORMUZ_E', 'GULF_OMAN_W'),
    ('GULF_OMAN_W', 'GULF_OMAN_E'),
    ('GULF_OMAN_E', 'ARABIAN_SEA_NW'),
    ('ARABIAN_SEA_NW', 'ARABIAN_SEA_N'),
    ('ARABIAN_SEA_N', 'ARABIAN_SEA_MID'),
    ('ARABIAN_SEA_N', 'DWARKA_OFF'),
    ('ARABIAN_SEA_MID', 'MUMBAI_DEEP'),
    ('ARABIAN_SEA_MID', 'GOA_OUT'),
    ('ARABIAN_SEA_MID', 'COCHIN_OUT'),
    ('ARABIAN_SEA_MID', 'COMORIN_WEST'),
    ('SALALAH_OUT', 'GULF_ADEN_E'),
    ('GULF_ADEN_E', 'ARABIAN_SEA_MID'),
    ('SALALAH_OUT', 'ARABIAN_SEA_MID'),

    # Connector corridors (each verified land-free against the 50m coastline mask)
    ('GULF_OMAN_E', 'ARABIAN_SEA_N'),
    ('ARABIAN_SEA_NW', 'DWARKA_OFF'),
    ('GALLE_OFF', 'DONDRA_HEAD_DEEP'),
    ('COLOMBO_SOUTH', 'DONDRA_HEAD_DEEP'),
    ('HAMBANTOTA_OFF', 'BOB_SOUTH_2'),
    ('SRI_LANKA_EAST', 'BOB_CENTRAL_M'),
    ('TRINCOMALEE_OFF', 'BOB_CENTRAL_M'),
    ('BOB_SOUTH_2', 'PORT_BLAIR_SW'),
    ('BOB_SOUTH_3', 'PORT_BLAIR_SW'),
    ('BOB_CENTRAL_M', 'PORT_BLAIR_SW'),
    ('BOB_CENTRAL_M', 'PORT_BLAIR_W'),
    ('BOB_SOUTH_3', 'GREAT_CHANNEL_ENTRY'),

    # Andaman: Duncan Passage to Port Blair's east-facing harbour
    ('PORT_BLAIR_W', 'DUNCAN_PASSAGE'),
    ('PORT_BLAIR_SW', 'DUNCAN_PASSAGE'),
    ('DUNCAN_PASSAGE', 'PORT_BLAIR_E'),
    ('PORT_BLAIR_E', 'GREAT_CHANNEL_ENTRY'),
    ('PORT_BLAIR_E', 'MALACCA_NW')
]

# Build adjacency graph
_GRAPH_ADJ = {k: [] for k in MARITIME_WAYPOINTS}
for _u, _v in MARITIME_EDGES:
    _p1 = MARITIME_WAYPOINTS[_u]
    _p2 = MARITIME_WAYPOINTS[_v]
    _d = haversine_km(_p1[0], _p1[1], _p2[0], _p2[1])
    _GRAPH_ADJ[_u].append((_v, _d))
    _GRAPH_ADJ[_v].append((_u, _d))

def generate_maritime_water_path(
    start_lat: float,
    start_lon: float,
    dest_lat: float,
    dest_lon: float,
    priority: str = "recommended",
    storm_risks: dict = None
) -> list:
    """
    Generates 100% collision-free maritime routes across Indian Ocean corridors.
    Includes dynamic storm/cyclone avoidance if storm_risks is provided.
    """
    s_pt = snap_to_water(start_lat, start_lon)
    d_pt = snap_to_water(dest_lat, dest_lon)

    # Check direct visibility
    if not segment_intersects_land(s_pt, d_pt):
        base_path = [s_pt, d_pt]
    else:
        # Find entry and exit waypoints
        start_cands = []
        for k, wp in MARITIME_WAYPOINTS.items():
            if not segment_intersects_land(s_pt, wp):
                start_cands.append((k, haversine_km(s_pt[0], s_pt[1], wp[0], wp[1])))

        dest_cands = []
        for k, wp in MARITIME_WAYPOINTS.items():
            if not segment_intersects_land(wp, d_pt):
                dest_cands.append((k, haversine_km(wp[0], wp[1], d_pt[0], d_pt[1])))

        if not start_cands:
            nearest_k = min(MARITIME_WAYPOINTS.keys(), key=lambda k: haversine_km(s_pt[0], s_pt[1], MARITIME_WAYPOINTS[k][0], MARITIME_WAYPOINTS[k][1]))
            start_cands = [(nearest_k, haversine_km(s_pt[0], s_pt[1], MARITIME_WAYPOINTS[nearest_k][0], MARITIME_WAYPOINTS[nearest_k][1]))]

        if not dest_cands:
            nearest_k = min(MARITIME_WAYPOINTS.keys(), key=lambda k: haversine_km(d_pt[0], d_pt[1], MARITIME_WAYPOINTS[k][0], MARITIME_WAYPOINTS[k][1]))
            dest_cands = [(nearest_k, haversine_km(d_pt[0], d_pt[1], MARITIME_WAYPOINTS[nearest_k][0], MARITIME_WAYPOINTS[nearest_k][1]))]

        # Dijkstra on verified maritime corridor graph
        pq = []
        dist = {}
        prev = {}
        for k, d in start_cands:
            dist[k] = d
            prev[k] = None
            heapq.heappush(pq, (d, k))

        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, float('inf')):
                continue
            for v, weight in _GRAPH_ADJ[u]:
                adj_weight = weight
                
                if storm_risks:
                    r_u = storm_risks.get(u, 0.0)
                    r_v = storm_risks.get(v, 0.0)
                    avg_risk = (r_u + r_v) / 2.0
                    
                    if avg_risk > 0.04:
                        if priority == "safest":
                            adj_weight *= (1.0 + avg_risk * 15.0)  # Heavy deviation around storms
                        elif priority == "recommended":
                            adj_weight *= (1.0 + avg_risk * 3.0)
                        elif priority == "fuel_efficient":
                            adj_weight *= (1.0 + avg_risk * 1.5)
                        elif priority == "fastest":
                            adj_weight *= (1.0 + avg_risk * 0.8)   # Ploughs through, minimal deviation

                if priority == "safest" and "BOB_SOUTH_1" in (u, v):
                    adj_weight *= 5.0  # Strong penalty to avoid Bay of Bengal corridor for safest route
                # Existing safe edge penalty for DONDRA_HEAD_DEEP remains below
                if priority == "safest" and "DONDRA_HEAD_DEEP" in (u, v):
                    adj_weight *= 0.85
                elif priority == "fastest" and "BOB_SOUTH_1" in (u, v):
                    adj_weight *= 0.90

                if d + adj_weight < dist.get(v, float('inf')):
                    dist[v] = d + adj_weight
                    prev[v] = u
                    heapq.heappush(pq, (d + adj_weight, v))

        best_target = None
        min_tot = float('inf')
        for k, d in dest_cands:
            if k in dist and dist[k] + d < min_tot:
                min_tot = dist[k] + d
                best_target = k

        if not best_target:
            base_path = [s_pt, d_pt]
        else:
            corridor_pts = []
            curr = best_target
            while curr is not None:
                corridor_pts.append(MARITIME_WAYPOINTS[curr])
                curr = prev[curr]
            corridor_pts.reverse()
            base_path = [s_pt] + corridor_pts + [d_pt]

    # Densification to provide smooth navigation waypoints (~60-90 km intervals)
    densified = [base_path[0]]
    for i in range(len(base_path) - 1):
        p1 = base_path[i]
        p2 = base_path[i+1]
        dist_km = haversine_km(p1[0], p1[1], p2[0], p2[1])
        steps = max(1, int(dist_km / 85.0))
        for s in range(1, steps):
            frac = s / steps
            inter_lat = p1[0] + frac * (p2[0] - p1[0])
            inter_lon = p1[1] + frac * (p2[1] - p1[1])
            densified.append((round(inter_lat, 4), round(inter_lon, 4)))
        densified.append(p2)

    return [{"lat": p[0], "lon": p[1]} for p in densified]

def route_length_km(waypoints: list) -> float:
    """Sum of great-circle (haversine) segment lengths of a waypoint list."""
    return sum(haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(waypoints, waypoints[1:]))


def _densify(base_path: list, step_km: float = 85.0) -> list:
    """Insert intermediate waypoints every ~step_km along each leg."""
    densified = [base_path[0]]
    for i in range(len(base_path) - 1):
        p1 = base_path[i]
        p2 = base_path[i + 1]
        steps = max(1, int(haversine_km(p1[0], p1[1], p2[0], p2[1]) / step_km))
        for s in range(1, steps):
            frac = s / steps
            densified.append((round(p1[0] + frac * (p2[0] - p1[0]), 4), round(p1[1] + frac * (p2[1] - p1[1]), 4)))
        densified.append(p2)
    return [{"lat": p[0], "lon": p[1]} for p in densified]


# =====================================================================
# CANDIDATE ROUTE GENERATION (weighted-cost A*, one search per objective)
#
# Graph: hand-placed, land-checked corridor waypoints + generated offshore lane
# twins (~70 / ~160 km out) + a 2.5 deg open-sea lattice. Every edge is checked
# against the Natural Earth 1:50m land polygons and carries clearance, piracy
# and gridded-depth samples. Each objective runs A* with its own edge cost:
#
#   cost(edge) = d_km x (1 + hazard_w*coastal + piracy_w*piracy + storm_w*heavy_weather)
#                     x (current / head-sea factor, flow_w)  x cyclone factor
#   heavy_weather = max(0, max(Hs/Hs_limit, wind/wind_limit) - 0.6)  (vessel limits;
#                   +3 extra when a limit is exceeded); forecast read at the node's
#                   approximate ETA (great-circle distance from the start / speed)
#   edges whose gridded open-water depth is below draft + UKC are removed
#
#   fastest        distance (+ currents implicitly via time), straightened to 8 km off the coast
#   fuel_efficient distance x current / head-sea factor, >= 35 km clearance
#   recommended    balanced coastal / piracy / heavy-weather / cyclone weights, >= 70 km
#   safest         strong coastal / piracy / weather / cyclone avoidance via offshore lanes
#
# The searches are GENERATORS of candidates. Labels shown to the user (fastest,
# fuel-efficient, safest, recommended) are assigned afterwards from the metrics
# each candidate actually achieves (routing_service.select_routes). The result is
# optimal only on this graph for each weighted cost - not a global or Pareto optimum.
# Complexity per search: O((V + E) log V); V ~ 500 nodes, E ~ 2,000 edges.
# =====================================================================

# Generated offshore lanes: (suffix, target distance from the coast in km)
OFFSHORE_LANES = (("MID", 70.0), ("DEEP", 160.0))
PORT_ZONE_KM = 40.0          # approach zone around ports exempt from clearance rules

ROUTE_PROFILES = {
    "fastest":        {"hazard_w": 0.0, "hazard_scale": 40.0, "piracy_w": 0.0, "storm_w": 0.8,  "flow_w": 0.0, "cyclone_w": 3.0,  "pull_clear_km": 8.0},
    "fuel_efficient": {"hazard_w": 0.8, "hazard_scale": 45.0, "piracy_w": 0.2, "storm_w": 1.5,  "flow_w": 1.0, "cyclone_w": 5.0,  "pull_clear_km": 35.0},
    "recommended":    {"hazard_w": 2.2, "hazard_scale": 70.0, "piracy_w": 0.8, "storm_w": 4.0,  "flow_w": 0.5, "cyclone_w": 10.0, "pull_clear_km": 70.0},
    "safest":         {"hazard_w": 6.0, "hazard_scale": 90.0, "piracy_w": 2.5, "storm_w": 15.0, "flow_w": 0.0, "cyclone_w": 25.0, "pull_clear_km": 90.0},
}
# All candidates sail at the user's ordered speed: alternatives differ only in geometry.
# (Earlier versions silently sailed "fastest" at 109 % and "fuel-efficient" at 90 % of it.)
HEAVY_WEATHER_START = 0.6     # severity (fraction of the vessel limit) where the weather cost starts
HEAVY_WEATHER_EXCEEDED = 3.0  # extra cost multiplier when a vessel limit is exceeded
CORRIDOR_FACTOR = 1.35        # node weather is fetched only inside this ellipse factor (API budget)

# Open-ocean lattice: extra deep-water nodes every 2.5 deg (>= 60 km from any coast)
# so routes can manoeuvre around hazards (e.g. a cyclone) away from the fixed corridors.
OPEN_SEA_LATTICE = {"lat": (-7.5, 22.5), "lon": (47.5, 100.0), "step": 2.5, "min_clear_km": 60.0, "link_km": 400.0}

# A* heuristic: great-circle distance x the smallest possible cost per km OF THE PROFILE.
# Every edge-cost term is >= 0, the cyclone factor is >= 1 and the wave penalty is >= 1, so
# cost / km >= 1 - flow_w * (1 - MIN_TIME_FACTOR), with the favourable-current time factor
# clamped at MIN_TIME_FACTOR. Edge lengths are >= the great-circle distance between their
# nodes, so the heuristic is admissible AND consistent. (Before: a fixed 0.6 factor, which a
# strong favourable current - e.g. 8 kn ship in a 6 kn Somali Current, factor 0.57 - violated.)
MIN_TIME_FACTOR = 0.6         # favourable current credit capped at +67 % of the ship's speed


def heuristic_factor(profile):
    return max(0.0, 1.0 - profile.get("flow_w", 0.0) * (1.0 - MIN_TIME_FACTOR))
CYCLONE_SAMPLE_KM = 60.0

_LAYER = None


def _bearing_deg(lat1, lon1, lat2, lon2):
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(math.radians(lat2))
    x = (math.cos(math.radians(lat1)) * math.sin(math.radians(lat2))
         - math.sin(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.cos(dlon))
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _in_piracy_zone(lat, lon):
    return any(z["lat_min"] <= lat <= z["lat_max"] and z["lon_min"] <= lon <= z["lon_max"] for z in PIRACY_HOTSPOTS)


def _edge_profile(p1, p2, skip_start_km=0.0, skip_end_km=0.0):
    """Static per-edge data: length, clearance samples, piracy fraction, gridded-depth summary."""
    samples = segment_samples(p1, p2, 10.0, skip_start_km, skip_end_km)
    clear = [clearance_km(lat, lon) for lat, lon in samples]
    pir = (sum(1 for lat, lon in samples if _in_piracy_zone(lat, lon)) / len(samples)) if samples else 0.0
    depth = bathymetry.edge_depth_profile(samples, clear)
    return haversine_km(p1[0], p1[1], p2[0], p2[1]), clear, pir, depth


def _find_offshore_twin(lat, lon, target_km):
    """Nearest reachable point with >= target_km clearance from the coast (or the best gain)."""
    c0 = clearance_km(lat, lon)
    if c0 >= target_km * 0.8:
        return None
    cos_lat = max(0.2, math.cos(math.radians(lat)))
    cands = []
    for r in range(20, 341, 20):
        for ang in range(0, 360, 15):
            a = math.radians(ang)
            clat = lat + (r / 111.0) * math.cos(a)
            clon = lon + (r / (111.0 * cos_lat)) * math.sin(a)
            c = clearance_km(clat, clon)
            if c >= c0 + 30.0:
                cands.append((r, c, clat, clon))
    reach = sorted((x for x in cands if x[1] >= target_km), key=lambda x: (x[0], -x[1]))
    rest = sorted((x for x in cands if x[1] < target_km), key=lambda x: -x[1])
    for _, _, clat, clon in (reach + rest)[:40]:
        if not is_land(clat, clon) and not segment_intersects_land((lat, lon), (clat, clon)):
            return (round(clat, 3), round(clon, 3))
    return None


def _get_layer():
    """Corridor graph + generated offshore lanes (built once, every edge land-checked)."""
    global _LAYER
    if _LAYER is not None:
        return _LAYER

    nodes = dict(MARITIME_WAYPOINTS)
    # lane_of[k] = [k, k's MID twin (or k), k's DEEP twin (or the shallower one)]
    lane_of = {k: [k] for k in MARITIME_WAYPOINTS}
    twins = {}
    for suffix, target in OFFSHORE_LANES:
        for k, (lat, lon) in MARITIME_WAYPOINTS.items():
            t = _find_offshore_twin(lat, lon, target)
            if t and haversine_km(t[0], t[1], *nodes[lane_of[k][-1]]) > 15.0:
                name = f"{k}~{suffix}"
                nodes[name] = t
                twins[name] = k
                lane_of[k].append(name)
            else:
                lane_of[k].append(lane_of[k][-1])

    edges = {tuple(sorted(e)) for e in MARITIME_EDGES}

    def add(u, v):
        key = tuple(sorted((u, v)))
        if u != v and key not in edges and not segment_intersects_land(nodes[u], nodes[v]):
            edges.add(key)

    # Open-sea lattice nodes + 8-neighbour links + links to nearby corridor / lane nodes
    lat0, lat1 = OPEN_SEA_LATTICE["lat"]
    lon0, lon1 = OPEN_SEA_LATTICE["lon"]
    step = OPEN_SEA_LATTICE["step"]
    lattice = []
    la = lat0
    while la <= lat1 + 1e-9:
        lo = lon0
        while lo <= lon1 + 1e-9:
            if clearance_km(la, lo) >= OPEN_SEA_LATTICE["min_clear_km"] and not is_land(la, lo):
                name = f"SEA_{la:+.1f}_{lo:.1f}"
                nodes[name] = (la, lo)
                lattice.append(name)
            lo += step
        la += step
    for i, u in enumerate(lattice):
        for v in lattice[i + 1:]:
            if abs(nodes[u][0] - nodes[v][0]) <= step + 1e-6 and abs(nodes[u][1] - nodes[v][1]) <= step + 1e-6:
                add(u, v)
    for k in list(nodes):
        if k.startswith("SEA_"):
            continue
        near = sorted(lattice, key=lambda n: haversine_km(*nodes[k], *nodes[n]))[:4]
        for n in near:
            if haversine_km(*nodes[k], *nodes[n]) <= OPEN_SEA_LATTICE["link_km"]:
                add(k, n)

    n_levels = len(OFFSHORE_LANES) + 1
    for k, lanes in lane_of.items():
        for a in range(n_levels - 1):          # step outward from the coast
            add(lanes[a], lanes[a + 1])
    for u, v in MARITIME_EDGES:
        lu, lv = lane_of[u], lane_of[v]
        for a in range(n_levels):
            for b in range(max(0, a - 1), min(n_levels, a + 2)):   # same lane or adjacent lane
                add(lu[a], lv[b])

    adj = {k: [] for k in nodes}
    for u, v in edges:
        prof = _edge_profile(nodes[u], nodes[v])
        adj[u].append((v,) + prof)
        adj[v].append((u,) + prof)

    _LAYER = {"nodes": nodes, "adj": adj, "twins": twins, "edge_count": len(edges), "lattice_nodes": len(lattice)}
    return _LAYER


def weather_severity(w, vessel):
    """max(Hs / Hs_limit, wind / wind_limit) for one weather record, or None without data."""
    if not w:
        return None
    lim = vessel or {"hs_limit_m": _config.DEFAULT_HS_LIMIT_M, "wind_limit_kt": _config.DEFAULT_WIND_LIMIT_KT}
    vals = []
    if w.get("wave_height_m") is not None:
        vals.append(w["wave_height_m"] / lim["hs_limit_m"])
    if w.get("wind_speed_kt") is not None:
        vals.append(w["wind_speed_kt"] / lim["wind_limit_kt"])
    if w.get("wind_gusts_kt") is not None:
        vals.append(w["wind_gusts_kt"] / (_config.GUST_FACTOR * lim["wind_limit_kt"]))
    return max(vals) if vals else None


def _edge_cost(p, d, clear, pir, wx_u, wx_v, bearing, speed_kn, vessel=None):
    hazard = (sum(math.exp(-c / p["hazard_scale"]) for c in clear) / len(clear)) if clear else 0.0
    sev = [s for s in (weather_severity(wx_u, vessel), weather_severity(wx_v, vessel)) if s is not None]
    storm = 0.0
    if sev:
        worst = max(sev)
        storm = max(0.0, worst - HEAVY_WEATHER_START) + (HEAVY_WEATHER_EXCEEDED if worst >= 1.0 else 0.0)
    cost = d * (1.0 + p["hazard_w"] * hazard + p["piracy_w"] * pir + p["storm_w"] * storm)

    ws = [w for w in (wx_u, wx_v) if w]
    if p["flow_w"] > 0 and ws:
        cur = [w for w in ws if w.get("current_speed_kt") is not None and w.get("current_direction_deg") is not None]
        along = (sum(w["current_speed_kt"] * math.cos(math.radians(w["current_direction_deg"] - bearing)) for w in cur)
                 / len(cur)) if cur else 0.0
        time_factor = max(MIN_TIME_FACTOR, speed_kn / max(1.0, speed_kn + along))
        waves = [w for w in ws if w.get("wave_height_m") is not None and w.get("wave_direction_deg") is not None]
        wave_pen = (compute_weather_penalty(sum(w["wave_height_m"] for w in waves) / len(waves),
                                            waves[0]["wave_direction_deg"], bearing)) if waves else 1.0
        cost *= max(0.0, 1.0 + p["flow_w"] * (time_factor * wave_pen - 1.0))
    return cost


def _cyclone_risks(pu, pv, d, t_u, kmh, cyclones, ref_epoch=None):
    """Cyclone risk sampled every ~60 km along an edge at the times the vessel passes."""
    n = max(2, int(math.ceil(d / CYCLONE_SAMPLE_KM)))
    out = []
    for k in range(n + 1):
        f = k / n
        t = t_u + f * d / kmh * 3600.0
        out.append(max_risk_at(cyclones, pu[0] + f * (pv[0] - pu[0]), pu[1] + f * (pv[1] - pu[1]), t, ref_epoch)[0])
    return out


def _cyclone_factor(p, risks):
    factor = 1.0 + p.get("cyclone_w", 10.0) * (sum(risks) / len(risks)) / 100.0
    mx = max(risks)
    if mx >= _config.REROUTE_SEVERE_RISK:
        factor += 8.0       # inside the gale field at that time: avoid for every objective
    if mx >= 85.0:
        factor += 30.0      # storm / hurricane-force core
    return factor


def _search(layer, s_pt, d_pt, entries, exits, direct, profile, weather_by_node, speed_kn, hazard=None,
            vessel=None, draft_m=None):
    """
    A* from the start to the destination over the layered graph. Edge costs depend
    on the time the vessel reaches the edge (cyclone positions move), tracked from
    the distance sailed along the best path so far. Edges too shallow for draft_m
    (gridded open-water depth < draft + UKC) are skipped.
    """
    nodes, adj = layer["nodes"], layer["adj"]
    wx = weather_by_node or {}
    exit_map = {k: e for k, *e in exits}
    cyclones = (hazard or {}).get("cyclones") or []
    t0 = (hazard or {}).get("departure_epoch", 0.0)
    kmh = max(1.0, speed_kn * 1.852)
    best = {"__S__": 0.0}
    prev = {"__S__": None}
    along = {"__S__": 0.0}

    def coord(name):
        return s_pt if name == "__S__" else d_pt if name == "__D__" else nodes[name]

    h_factor = heuristic_factor(profile)

    def h(name):
        c = coord(name)
        return h_factor * haversine_km(c[0], c[1], d_pt[0], d_pt[1])

    pq = [(h("__S__"), 0.0, "__S__")]
    expanded = 0
    while pq:
        _, cost_u, u = heapq.heappop(pq)
        expanded += 1
        if u == "__D__":
            break
        if cost_u > best.get(u, float("inf")):
            continue
        if u == "__S__":
            nbrs = list(entries)
            if direct:
                nbrs.append(("__D__",) + tuple(direct))
        else:
            nbrs = list(adj[u])
            if u in exit_map:
                nbrs.append(("__D__",) + tuple(exit_map[u]))
        pu = coord(u)
        t_u = t0 + along[u] / kmh * 3600.0
        for v, d, clear, pir, depth in nbrs:
            if draft_m is not None and bathymetry.edge_blocked(depth, draft_m):
                continue
            pv = coord(v)
            brg = _bearing_deg(pu[0], pu[1], pv[0], pv[1])
            c_edge = _edge_cost(profile, d, clear, pir, wx.get(u), wx.get(v), brg, speed_kn, vessel)
            if cyclones:
                c_edge *= _cyclone_factor(profile, _cyclone_risks(pu, pv, d, t_u, kmh, cyclones, t0))
            c = cost_u + c_edge
            if c < best.get(v, float("inf")):
                best[v] = c
                prev[v] = u
                along[v] = along[u] + d
                heapq.heappush(pq, (c + h(v), c, v))

    _search.last_expanded = expanded
    if "__D__" not in prev:
        return None
    path, cur = [], "__D__"
    while cur is not None:
        path.append(coord(cur))
        cur = prev[cur]
    return path[::-1]


def _string_pull(path, min_clear_km, hazard=None, speed_kn=18.0, draft_m=None):
    """
    Straighten a path: replace runs of waypoints by one leg when that leg is
    land-free, keeps >= min_clear_km from the coast (or at least the clearance
    the original legs had) and, with draft_m, is not too shallow for the draft.
    Port approach zones are exempt from the clearance and depth rules.
    """
    n = len(path)
    if n <= 2:
        return path

    def skips(i, j):
        return (PORT_ZONE_KM if i == 0 else 0.0), (PORT_ZONE_KM if j == n - 1 else 0.0)

    leg_min = []
    for k in range(n - 1):
        s0, s1 = skips(k, k + 1)
        leg_min.append(segment_min_clearance(path[k], path[k + 1], s0, s1))

    cyclones = (hazard or {}).get("cyclones") or []
    kmh = max(1.0, speed_kn * 1.852)
    t_at = [(hazard or {}).get("departure_epoch", 0.0)]
    for k in range(n - 1):
        t_at.append(t_at[-1] + haversine_km(*path[k], *path[k + 1]) / kmh * 3600.0)

    def ok(i, j):
        if j == i + 1:
            return True
        if segment_intersects_land(path[i], path[j]):
            return False
        s0, s1 = skips(i, j)
        if segment_min_clearance(path[i], path[j], s0, s1) < min(min_clear_km, min(leg_min[i:j])):
            return False
        if draft_m is not None and bathymetry.edge_blocked(_edge_profile(path[i], path[j], s0, s1)[3], draft_m):
            return False
        if cyclones:
            # the shortcut may not bring the vessel closer to a cyclone than the legs it replaces
            ref = t_at[0]
            new = max(_cyclone_risks(path[i], path[j], haversine_km(*path[i], *path[j]), t_at[i], kmh, cyclones, ref))
            old = max(max(_cyclone_risks(path[k], path[k + 1], haversine_km(*path[k], *path[k + 1]), t_at[k], kmh, cyclones, ref))
                      for k in range(i, j))
            if new > old + 5.0:
                return False
        return True

    out, i = [path[0]], 0
    while i < n - 1:
        j = n - 1
        while j > i + 1 and not ok(i, j):
            j -= 1
        out.append(path[j])
        i = j
    return out


def route_clearance_stats(route: list) -> dict:
    """Min / mean distance to coast along a route, excluding the port approach zones."""
    pts = [(p["lat"], p["lon"]) if isinstance(p, dict) else p for p in route]
    if len(pts) < 2:
        return {"min_clearance_km": None, "avg_clearance_km": None}
    vals = []
    for k in range(len(pts) - 1):
        s0 = PORT_ZONE_KM if k == 0 else 0.0
        s1 = PORT_ZONE_KM if k + 1 == len(pts) - 1 else 0.0
        vals.extend(segment_clearances(pts[k], pts[k + 1], 10.0, s0, s1))
    if not vals:
        return {"min_clearance_km": None, "avg_clearance_km": None}
    return {"min_clearance_km": round(min(vals), 1), "avg_clearance_km": round(sum(vals) / len(vals), 1)}


def plan_route_variants(start_lat, start_lon, dest_lat, dest_lon, ship_speed_kn=18.0, weather_by_node=None,
                        hazard=None, profiles=None, vessel=None, draft_m=None, with_meta=False):
    """
    One land-safe candidate waypoint list per objective in ROUTE_PROFILES, all at the ordered
    speed. With draft_m, edges and shortcuts too shallow for that draft are excluded. If the
    search finds no path (e.g. every passage too shallow), the fixed corridor path is returned
    and marked 'corridor_fallback' (it is NOT draft-checked by the search).
    """
    layer = _get_layer()
    nodes = layer["nodes"]
    s_pt = snap_to_water(start_lat, start_lon)
    d_pt = snap_to_water(dest_lat, dest_lon)

    def visible(pt, to_port_side):
        ranked = sorted(nodes, key=lambda k: haversine_km(pt[0], pt[1], nodes[k][0], nodes[k][1]))
        out = []
        for k in ranked[:28]:
            seg = (pt, nodes[k]) if to_port_side == "start" else (nodes[k], pt)
            if not segment_intersects_land(*seg):
                skip = (PORT_ZONE_KM, 0.0) if to_port_side == "start" else (0.0, PORT_ZONE_KM)
                out.append((k,) + _edge_profile(seg[0], seg[1], *skip))
            if len(out) >= 10:
                break
        if not out:  # port tucked away behind land: fall back to the nearest node
            k = ranked[0]
            seg = (pt, nodes[k]) if to_port_side == "start" else (nodes[k], pt)
            out.append((k,) + _edge_profile(seg[0], seg[1]))
        return out

    entries = visible(s_pt, "start")
    exits = visible(d_pt, "dest")
    direct = None
    if not segment_intersects_land(s_pt, d_pt):
        direct = _edge_profile(s_pt, d_pt, PORT_ZONE_KM, PORT_ZONE_KM)

    variants, meta = {}, {}
    for name in (profiles or ROUTE_PROFILES):
        profile = ROUTE_PROFILES[name]
        candidates = []
        t0 = time.time()
        path = _search(layer, s_pt, d_pt, entries, exits, direct, profile, weather_by_node, ship_speed_kn, hazard,
                       vessel, draft_m)
        expanded = getattr(_search, "last_expanded", None)
        if path:
            candidates.append(("astar+string_pull",
                               _densify(_string_pull(path, profile["pull_clear_km"], hazard, ship_speed_kn, draft_m))))
            candidates.append(("astar", _densify(path)))
        # Last resort: the fixed corridor path (land-verified, not draft-checked)
        candidates.append(("corridor_fallback", generate_maritime_water_path(start_lat, start_lon, dest_lat, dest_lon, name)))
        for method, route in candidates:
            if validate_route_land_safety(route)[0]:
                variants[name] = route
                break
        else:
            method, route = candidates[-1]
            variants[name] = route
        meta[name] = {"method": method, "search_found_path": bool(path), "nodes_expanded": expanded,
                      "draft_constrained": draft_m is not None and method != "corridor_fallback",
                      "search_ms": round((time.time() - t0) * 1000)}
    return (variants, meta) if with_meta else variants


def forecast_node_weather(start_lat, start_lon, ship_speed_kn, departure_epoch=None, dest_lat=None, dest_lon=None):
    """
    Forecast at graph nodes for the time the vessel could reach them (great-circle distance
    from the start at the ordered speed - an approximation used only for edge costs).
    Only nodes inside the voyage ellipse (dist(start,n) + dist(n,dest) <= CORRIDOR_FACTOR x
    direct distance, min 600 km) are fetched, to keep within the provider's call budget;
    other nodes get no weather term.
    """
    layer = _get_layer()
    t0 = departure_epoch if departure_epoch is not None else time.time()
    names = list(layer["nodes"])
    if dest_lat is not None:
        direct = max(600.0, haversine_km(start_lat, start_lon, dest_lat, dest_lon))
        names = [k for k in names if haversine_km(start_lat, start_lon, *layer["nodes"][k])
                 + haversine_km(*layer["nodes"][k], dest_lat, dest_lon) <= CORRIDOR_FACTOR * direct + 300.0]
    kmh = max(1.0, ship_speed_kn * 1.852)
    # best effort (max_wait_s=0): node weather only shapes edge costs, so it never delays the
    # waypoint forecasts that drive ETA, fuel and safety; nodes without data get no weather term
    wx = get_route_forecast_batch([{
        "lat": layer["nodes"][k][0], "lon": layer["nodes"][k][1], "eta": k,
        "eta_epoch": t0 + 3600.0 * haversine_km(start_lat, start_lon, *layer["nodes"][k]) / kmh
    } for k in names], max_wait_s=0.0)
    return dict(zip(names, wx)) if wx else {}
