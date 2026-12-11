"""
Coastline (land) mask: Natural Earth 1:50m land polygons clipped to the routing area
(data/coastline/land_50m_indian_ocean.json, path configurable with VARUNA_LAND_MASK_PATH).

The mask is a SAFETY dependency: without it no segment can be checked against the coast. A
missing, unreadable or empty dataset therefore raises LandMaskUnavailable; it is never replaced
by empty geometry (which would classify every route, including ones over land, as water-only).
"""
import json
import logging
import os
import threading

from shapely.geometry import LineString, Point, shape
from shapely.ops import unary_union
from shapely.prepared import prep

from services import config

log = logging.getLogger("varuna.land_mask")
_PREPARED_LAND = None
_LAND_UNION = None
_LOAD_LOCK = threading.Lock()


class LandMaskUnavailable(RuntimeError):
    """The coastline dataset is missing or unusable: routes cannot be validated."""


def _load(path):
    if not os.path.isfile(path):
        raise LandMaskUnavailable(f"coastline dataset not found ({os.path.basename(path)}); "
                                  "set VARUNA_LAND_MASK_PATH or restore Backend/data/coastline/")
    try:
        with open(path, "r", encoding="utf-8") as f:
            geojson = json.load(f)
        polygons = [shape(feat["geometry"]) for feat in geojson.get("features", []) if feat.get("geometry")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise LandMaskUnavailable(f"coastline dataset unreadable: {type(e).__name__}") from e
    polygons = [p if p.is_valid else p.buffer(0) for p in polygons]
    union = unary_union([p for p in polygons if not p.is_empty]) if polygons else None
    if union is None or union.is_empty or union.geom_type not in ("Polygon", "MultiPolygon", "GeometryCollection"):
        raise LandMaskUnavailable("coastline dataset contains no land polygons")
    return union


def _get_land_data():
    """(prepared land geometry, land union). Raises LandMaskUnavailable instead of returning empty land."""
    global _PREPARED_LAND, _LAND_UNION
    if _PREPARED_LAND is not None:
        return _PREPARED_LAND, _LAND_UNION
    with _LOAD_LOCK:
        if _PREPARED_LAND is None:
            union = _load(config.LAND_MASK_PATH)
            _LAND_UNION, _PREPARED_LAND = union, prep(union)
            log.info("Land mask loaded: %d polygon part(s)", len(getattr(union, "geoms", [union])))
    return _PREPARED_LAND, _LAND_UNION


def available() -> bool:
    try:
        _get_land_data()
        return True
    except LandMaskUnavailable:
        return False


def reset_cache():
    """Forget the loaded mask (tests switch VARUNA_LAND_MASK_PATH)."""
    global _PREPARED_LAND, _LAND_UNION
    with _LOAD_LOCK:
        _PREPARED_LAND = _LAND_UNION = None

def is_land(lat: float, lon: float) -> bool:
    prepared_land, _ = _get_land_data()
    return prepared_land.contains(Point(lon, lat))

def segment_intersects_land(p1: tuple, p2: tuple) -> bool:
    """p1 and p2 are (lat, lon)"""
    prepared_land, _ = _get_land_data()
    line = LineString([(p1[1], p1[0]), (p2[1], p2[0])])
    return prepared_land.intersects(line)

def validate_route_land_safety(route: list) -> tuple:
    """
    route is list of dicts with 'lat' and 'lon' (or tuples)
    Returns (is_safe: bool, invalid_segments: list)
    """
    if not route or len(route) < 2:
        return True, []

    coords = []
    for p in route:
        if isinstance(p, dict):
            coords.append((float(p['lat']), float(p['lon'])))
        else:
            coords.append((float(p[0]), float(p[1])))

    invalid_segments = []
    for i in range(len(coords) - 1):
        if segment_intersects_land(coords[i], coords[i+1]):
            invalid_segments.append({
                'segment_index': i,
                'from': coords[i],
                'to': coords[i+1]
            })

    return (len(invalid_segments) == 0), invalid_segments
