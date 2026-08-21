from dataclasses import dataclass
import math
import random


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
    storm_risk: float  # 0..1


class OceanGrid:
    def __init__(self, rows: int, cols: int, seed: int = 42):
        self.rows = rows
        self.cols = cols
        self.cells = {}
        self._build_demo_grid(seed)

    def _build_demo_grid(self, seed: int) -> None:
        rng = random.Random(seed)

        for r in range(self.rows):
            for c in range(self.cols):
                # Simple demo coordinates. Replace with real lat/lon data later.
                lat = 18.95 - r * 0.45
                lon = 72.95 + c * 0.65

                depth = 40.0 + rng.uniform(20.0, 100.0)
                wave_height = rng.uniform(1.0, 3.0)
                wave_direction = 90.0
                wind_speed = rng.uniform(8.0, 22.0)
                wind_direction = 90.0
                current_speed = rng.uniform(0.2, 1.5)
                current_direction = 90.0
                storm_risk = rng.uniform(0.0, 0.12)

                self.cells[(r, c)] = OceanCell(
                    r, c, lat, lon, depth, wave_height,
                    wave_direction, wind_speed, wind_direction,
                    current_speed, current_direction, storm_risk
                )

        # Create a deliberately dangerous storm corridor in the middle.
        center_r = self.rows // 2
        center_c = self.cols // 2
        for (r, c), old in list(self.cells.items()):
            d = math.hypot(r - center_r, c - center_c)
            if d <= min(self.rows, self.cols) * 0.16:
                self.cells[(r, c)] = OceanCell(
                    old.row, old.col, old.lat, old.lon,
                    old.depth_m,
                    wave_height_m=5.0,
                    wave_direction_deg=90.0,
                    wind_speed_kn=35.0,
                    wind_direction_deg=90.0,
                    current_speed_kn=0.8,
                    current_direction_deg=90.0,
                    storm_risk=0.85,
                )

    def get(self, node):
        return self.cells[node]

    def neighbors(self, node):
        r, c = node
        directions = [
            (-1, 0), (1, 0), (0, -1), (0, 1),
            (-1, -1), (-1, 1), (1, -1), (1, 1)
        ]

        for dr, dc in directions:
            nr, nc = r + dr, c + dc
            if 0 <= nr < self.rows and 0 <= nc < self.cols:
                yield (nr, nc)

    def update_weather(self, wave_height=None, storm_risk=None):
        """Simple demo update used to test dynamic rerouting."""
        for node, old in list(self.cells.items()):
            new_wave = old.wave_height_m if wave_height is None else wave_height
            new_storm = old.storm_risk if storm_risk is None else storm_risk

            self.cells[node] = OceanCell(
                old.row, old.col, old.lat, old.lon,
                old.depth_m, new_wave, old.wave_direction_deg,
                old.wind_speed_kn, old.wind_direction_deg,
                old.current_speed_kn, old.current_direction_deg,
                new_storm
            )
