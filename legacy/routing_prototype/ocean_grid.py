from dataclasses import dataclass
import math
import random
from routing_engine.land_mask import is_land, segment_intersects_land

@dataclass(frozen=True)
class OceanCell:
    row: int
    col: int
    lat: float
    lon: float
    depth_m: float
    wave_height_m: float
    wave_direction_deg: float
    wind_speed_kn: float
    wind_direction_deg: float
    current_speed_kn: float
    current_direction_deg: float
    storm_risk: float

# Primary navigable ocean turning corridors for the Indian Ocean & adjacent seas
CORRIDORS = {
    "ARABIAN_SEA_WEST": [(19.0, 70.0), (15.5, 71.0), (12.0, 72.5), (8.5, 74.5), (6.0, 77.0)],
    "WEST_COAST_INDIA": [(18.8, 72.3), (15.2, 73.2), (12.8, 74.0), (9.8, 75.6), (7.5, 77.0)],
    "SOUTH_SRI_LANKA": [(5.8, 79.2), (5.5, 80.5), (5.7, 81.8)],
    "EAST_COAST_INDIA": [(8.6, 78.4), (10.5, 80.2), (13.1, 80.5), (15.5, 81.5), (17.6, 83.5), (20.0, 86.8), (21.5, 88.2)],
    "BAY_OF_BENGAL_DEEP": [(15.0, 86.0), (12.0, 86.5), (8.5, 87.0), (6.0, 86.0)],
    "ANDAMAN_SEA": [(13.5, 93.5), (11.6, 93.0), (8.5, 94.5), (6.2, 94.5)],
    "MALACCA_STRAIT": [(6.0, 95.0), (5.8, 96.5), (4.5, 98.8), (3.0, 101.0), (1.8, 102.6), (1.22, 103.55), (1.25, 103.82)],
    "PERSIAN_GULF": [(25.2, 55.0), (25.8, 56.8), (24.0, 59.0), (22.0, 61.5), (20.0, 64.0)],
    "GULF_OF_ADEN": [(12.5, 45.0), (13.0, 48.0), (14.0, 52.0), (16.5, 54.5)]
}

class OceanGrid:
    def __init__(
        self,
        rows: int = 25,
        cols: int = 30,
        start_lat: float = 18.95,
        start_lon: float = 72.95,
        destination_lat: float = 1.29,
        destination_lon: float = 103.85,
        seed: int = 42
    ):
        self.rows = rows
        self.cols = cols
        self.start_lat = start_lat
        self.start_lon = start_lon
        self.destination_lat = destination_lat
        self.destination_lon = destination_lon

        self.cells = {}
        self._build_grid(seed)

    def _build_grid(self, seed: int) -> None:
        rng = random.Random(seed)

        # Determine domain bounds
        min_lat = min(self.start_lat, self.destination_lat)
        max_lat = max(self.start_lat, self.destination_lat)
        min_lon = min(self.start_lon, self.destination_lon)
        max_lon = max(self.start_lon, self.destination_lon)

        # Expand domain to cover around-peninsula navigation (e.g. South of Sri Lanka at 5.5°N)
        if min_lat > 5.0 and (min_lon < 78.0 and max_lon > 80.0):
            min_lat = 4.5

        min_lat = max(-10.0, min_lat - 1.5)
        max_lat = min(30.0, max_lat + 1.5)
        min_lon = max(40.0, min_lon - 1.5)
        max_lon = min(115.0, max_lon + 1.5)

        lat_step = (max_lat - min_lat) / max(1, self.rows - 1)
        lon_step = (max_lon - min_lon) / max(1, self.cols - 1)

        # 1. Build Regular Grid Nodes with physics-based marine field modeling
        for r in range(self.rows):
            for c in range(self.cols):
                lat = min_lat + r * lat_step
                lon = min_lon + c * lon_step

                # Check if cell is on land using 50m GeoJSON polygon
                cell_on_land = is_land(lat, lon)

                if cell_on_land:
                    depth = 0.0 # Impassable
                    wave_h = 0.0
                    wind_spd = 0.0
                    curr_spd = 0.0
                    storm_risk = 0.0
                else:
                    # Realistic bathymetry based on ocean basin and shelf distance
                    # Arabian Sea / Bay of Bengal abyssal plains reach 2000m-4000m, coastal shelf ~50-150m
                    is_near_coast = any(is_land(lat + dlat, lon + dlon) for dlat in [-0.3, 0, 0.3] for dlon in [-0.3, 0, 0.3])
                    if is_near_coast:
                        depth = 35.0 + abs(math.sin(lat * 0.5 + lon * 0.2)) * 80.0
                    else:
                        depth = 800.0 + abs(math.cos(lat * 0.3 + lon * 0.4)) * 2500.0

                    # Seasonal Indian Ocean hydrodynamic fields
                    # Southwest / Northeast monsoon wind and surface wave regimes
                    wave_h = 1.4 + abs(math.sin(lat * 0.08)) * 1.6 + abs(math.cos(lon * 0.05)) * 0.8
                    wind_spd = 12.0 + abs(math.sin(lat * 0.12)) * 10.0 + abs(math.cos(lon * 0.07)) * 6.0
                    curr_spd = 0.6 + abs(math.sin(lon * 0.15)) * 0.9

                    # Storm risk distribution (higher in mid-bay of Bengal cyclogenesis zone)
                    dist_to_cyclone_zone = math.hypot(lat - 12.0, lon - 86.0)
                    if dist_to_cyclone_zone < 5.0:
                        storm_risk = 0.35 + (5.0 - dist_to_cyclone_zone) * 0.08
                        wave_h = max(wave_h, 3.8)
                        wind_spd = max(wind_spd, 28.0)
                    else:
                        storm_risk = 0.04 + abs(math.sin(lat * 0.2)) * 0.04

                self.cells[(r, c)] = OceanCell(
                    row=r,
                    col=c,
                    lat=round(lat, 4),
                    lon=round(lon, 4),
                    depth_m=round(depth, 1),
                    wave_height_m=round(wave_h, 2),
                    wave_direction_deg=225.0, # Prevailing monsoon wave direction
                    wind_speed_kn=round(wind_spd, 1),
                    wind_direction_deg=230.0,
                    current_speed_kn=round(curr_spd, 2),
                    current_direction_deg=90.0, # West-to-east equatorial current
                    storm_risk=round(storm_risk, 3)
                )
        storm_center_lat = 10.5
        storm_center_lon = 84.5
        for (r, c), old in list(self.cells.items()):
            if old.depth_m > 0:
                dist_to_storm = math.hypot(old.lat - storm_center_lat, old.lon - storm_center_lon)
                if dist_to_storm < 3.5:
                    self.cells[(r, c)] = OceanCell(
                        old.row, old.col, old.lat, old.lon, old.depth_m,
                        wave_height_m=4.8,
                        wave_direction_deg=85.0,
                        wind_speed_kn=34.0,
                        wind_direction_deg=80.0,
                        current_speed_kn=0.9,
                        current_direction_deg=90.0,
                        storm_risk=0.75
                    )

    def get(self, node):
        return self.cells.get(node)

    def find_nearest_water_node(self, target_lat: float, target_lon: float) -> tuple:
        best_node = None
        min_dist = float("inf")
        for node, cell in self.cells.items():
            if cell.depth_m > 10.0:
                d = math.hypot(cell.lat - target_lat, cell.lon - target_lon)
                if d < min_dist:
                    min_dist = d
                    best_node = node
        return best_node

    def neighbors(self, node):
        r, c = node
        directions = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]
        current_cell = self.cells.get(node)

        for dr, dc in directions:
            nr, nc = r + dr, c + dc
            neighbor = (nr, nc)
            if neighbor in self.cells:
                neighbor_cell = self.cells[neighbor]
                if neighbor_cell.depth_m > 5.0:
                    # Check edge does not intersect land
                    if current_cell and not segment_intersects_land((current_cell.lat, current_cell.lon), (neighbor_cell.lat, neighbor_cell.lon)):
                        yield neighbor
