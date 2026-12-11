"""
Distance-to-coast ("clearance") field for the Indian Ocean routing area.

A 0.1 deg land raster is built from the 50m coastline polygons, and a Euclidean
distance transform finds the nearest land cell for every sea cell; the exact
great-circle distance to that cell is stored in km. Lookups are O(1).

Used to (a) keep route variants a chosen distance offshore, (b) generate deep-water
"offshore lanes" for the safest route, and (c) score coastal-proximity risk.
"""
import math

import numpy as np
import shapely
from scipy import ndimage

from routing_engine.land_mask import _get_land_data

LAT0, LAT1 = -15.0, 32.0
LON0, LON1 = 38.0, 110.0
RES = 0.1
OPEN_OCEAN_KM = 500.0  # assumed clearance outside the raster (open ocean)

_field = None


def _build():
    global _field
    _, land = _get_land_data()
    shapely.prepare(land)
    lats = np.arange(LAT0, LAT1 + 1e-9, RES)
    lons = np.arange(LON0, LON1 + 1e-9, RES)
    lon_grid, lat_grid = np.meshgrid(lons, lats)
    mask = shapely.contains_xy(land, lon_grid.ravel(), lat_grid.ravel()).reshape(lat_grid.shape)

    _, (iy, ix) = ndimage.distance_transform_edt(~mask, return_indices=True)
    nlat = np.radians(lats[iy])
    nlon = np.radians(lons[ix])
    plat = np.radians(lat_grid)
    plon = np.radians(lon_grid)
    a = np.sin((nlat - plat) / 2) ** 2 + np.cos(plat) * np.cos(nlat) * np.sin((nlon - plon) / 2) ** 2
    dist = 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
    dist[mask] = 0.0
    _field = dist.astype(np.float32)


def clearance_km(lat: float, lon: float) -> float:
    """Approximate distance (km) from a position to the nearest coastline."""
    if _field is None:
        _build()
    if not (LAT0 <= lat <= LAT1 and LON0 <= lon <= LON1):
        return OPEN_OCEAN_KM
    i = int(round((lat - LAT0) / RES))
    j = int(round((lon - LON0) / RES))
    return float(_field[i, j])


def _haversine_km(lat1, lon1, lat2, lon2):
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(min(1.0, a)))


def segment_samples(p1, p2, step_km: float = 10.0, skip_start_km: float = 0.0, skip_end_km: float = 0.0):
    """(lat, lon) samples along a straight lat/lon segment, optionally skipping its ends."""
    length = _haversine_km(p1[0], p1[1], p2[0], p2[1])
    n = max(1, int(length / step_km))
    out = []
    for k in range(n + 1):
        f = k / n
        along = f * length
        if along < skip_start_km or (length - along) < skip_end_km:
            continue
        out.append((p1[0] + f * (p2[0] - p1[0]), p1[1] + f * (p2[1] - p1[1])))
    return out


def segment_clearances(p1, p2, step_km: float = 10.0, skip_start_km: float = 0.0, skip_end_km: float = 0.0):
    return [clearance_km(lat, lon) for lat, lon in segment_samples(p1, p2, step_km, skip_start_km, skip_end_km)]


def segment_min_clearance(p1, p2, skip_start_km: float = 0.0, skip_end_km: float = 0.0) -> float:
    c = segment_clearances(p1, p2, 8.0, skip_start_km, skip_end_km)
    return min(c) if c else float("inf")
