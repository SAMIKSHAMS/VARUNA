"""
Indicative depth / under-keel-clearance (UKC) checks from gridded bathymetry.

Data: GEBCO 2020 grid (15 arc-second source; see data/bathymetry/README.md), subset from
NOAA ERDDAP: a 2-arc-minute regional grid plus 15-30 arc-second tiles for the straits and
gulfs on the routing graph. GEBCO is NOT a navigational chart ("should not be used for
navigation or any purpose relating to safety at sea"). Every depth sample is classified:

  ok          open water (>= NEARSHORE_UNVERIFIED_KM from the coast, outside narrow
              straits and port approach zones) and the gridded depth meets the required depth
  conflict    open water and even the DEEPEST cell of the 3x3 neighbourhood is shallower than
              the required depth, continuously over >= MIN_SHALLOW_RUN_KM of track (isolated
              shallow cells are reported as unverified, not as conflicts)
  unverified  port approach zone, near the coast, inside a narrow strait, marginal (centre
              cell too shallow but a neighbour deep enough), a short shallow patch, or no data

Validation notes (2026-10-11): the previously used NOAA ETOPO1 grid showed 2-13 m in the Malacca / Singapore
traffic lanes (false shoals). GEBCO 2020 shows 31-42 m in the Malacca lanes, 33 m in the Singapore
Strait TSS, 21 m in Phillip Channel and 17 m on One Fathom Bank, consistent with the charted
picture, so the Malacca lanes are now checked (indicatively); the Singapore Strait, port approaches
and other narrow channels remain 'unverified'. (ETOPO1 is no longer used anywhere in Varuna.)

Required depth = draft + UKC, UKC = max(UKC_MIN_M, UKC_OPEN_SEA_FRACTION x draft); inside the
Straits of Malacca and Singapore UKC = max(that, 3.5 m) (IMO-adopted Straits rules).

A route is only reported "draft-feasible" for the parts that could be verified; port
approaches and narrow straits are always reported as unverified (consult ENCs / port authority).
"""
import math
import os

import numpy as np

from services import config

_DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "bathymetry",
                     "gebco2020_indian_ocean.npz")
SOURCE = ("GEBCO 2020 grid (GEBCO Compilation Group 2020, doi:10.5285/a29c5465-b138-234d-e053-6c86abc040b9), "
          "via NOAA ERDDAP - not for navigation")

# Narrow waters where a 1-2' grid is unreliable: every sample inside is 'unverified'.
NARROW_WATERS = [
    {"name": "Singapore Strait", "lat": (0.95, 1.50), "lon": (103.30, 104.60)},
    {"name": "Palk Strait / Adam's Bridge", "lat": (8.80, 10.40), "lon": (78.80, 80.40)},
    {"name": "Gulf of Kutch", "lat": (22.20, 23.20), "lon": (68.80, 70.60)},
    {"name": "Gulf of Khambhat", "lat": (20.50, 22.50), "lon": (71.90, 73.00)},
    {"name": "Strait of Hormuz", "lat": (25.80, 27.00), "lon": (55.80, 57.20)},
    {"name": "Bab-el-Mandeb", "lat": (12.30, 13.00), "lon": (43.10, 43.60)},
    {"name": "Hooghly / Haldia approaches", "lat": (21.00, 22.70), "lon": (87.70, 88.60)},
]
# Area where the IMO-adopted Straits of Malacca and Singapore UKC rule (>= 3.5 m) applies
MALACCA_SINGAPORE = {"lat": (0.9, 6.2), "lon": (94.8, 104.6)}
MIN_SHALLOW_RUN_KM = 20.0

_grids = None


def _load():
    global _grids
    if _grids is not None:
        return _grids
    _grids = []
    try:
        z = np.load(_DATA)
        for key in [str(k) for k in z["_order"]]:      # finest tiles first, regional grid last
            meta = z[key + "_meta"]
            _grids.append({"name": key, "alt": z[key + "_alt"], "lat0": float(meta[0]), "dlat": float(meta[1]), "nlat": int(meta[2]),
                           "lon0": float(meta[3]), "dlon": float(meta[4]), "nlon": int(meta[5])})
    except (OSError, KeyError, ValueError):
        _grids = []
    return _grids


def available() -> bool:
    return bool(_load())


def _cell(lat, lon):
    for g in _load():
        i = int(round((lat - g["lat0"]) / g["dlat"]))
        j = int(round((lon - g["lon0"]) / g["dlon"]))
        if 0 <= i < g["nlat"] and 0 <= j < g["nlon"]:
            return g, i, j
    return None, None, None


def depth_m(lat: float, lon: float):
    """Gridded depth below MSL in metres (positive), 0 for land cells, None outside the data."""
    g, i, j = _cell(lat, lon)
    if g is None:
        return None
    return float(max(0, -int(g["alt"][i, j])))


def deepest_neighbour_m(lat: float, lon: float):
    """Deepest depth in the 3x3 neighbourhood (robust against single-cell artefacts)."""
    g, i, j = _cell(lat, lon)
    if g is None:
        return None
    block = g["alt"][max(0, i - 1):i + 2, max(0, j - 1):j + 2]
    return float(max(0, -int(block.min())))


def _in_box(lat, lon, box):
    return box["lat"][0] <= lat <= box["lat"][1] and box["lon"][0] <= lon <= box["lon"][1]


def narrow_water(lat, lon):
    for z in NARROW_WATERS:
        if _in_box(lat, lon, z):
            return z["name"]
    return None


def required_depth_m(draft_m: float, lat: float = None, lon: float = None) -> float:
    ukc = max(config.UKC_MIN_M, config.UKC_OPEN_SEA_FRACTION * draft_m)
    if lat is not None and _in_box(lat, lon, MALACCA_SINGAPORE):
        ukc = max(ukc, config.UKC_MALACCA_SINGAPORE_M)
    return round(draft_m + ukc, 2)


def classify(lat, lon, draft_m, clearance_km=None, in_port_zone=False):
    """(status, info) for one position: status in ok / conflict / unverified."""
    req = required_depth_m(draft_m, lat, lon)
    d = depth_m(lat, lon)
    info = {"lat": round(lat, 4), "lon": round(lon, 4), "grid_depth_m": d, "required_depth_m": req}
    if in_port_zone:
        return "unverified", dict(info, reason="port approach zone (channel depths not resolved by grid)")
    nw = narrow_water(lat, lon)
    if nw:
        return "unverified", dict(info, reason=f"narrow water: {nw}")
    if d is None:
        return "unverified", dict(info, reason="no bathymetry data")
    if clearance_km is not None and clearance_km < config.NEARSHORE_UNVERIFIED_KM and d < req + 20.0:
        return "unverified", dict(info, reason="near-shore cell (grid unreliable)")
    if d >= req:
        return "ok", info
    deep = deepest_neighbour_m(lat, lon)
    info["deepest_neighbour_m"] = deep
    if deep is not None and deep < req:
        return "conflict", dict(info, reason=f"gridded depth {deep:.0f} m < required {req:.1f} m")
    return "unverified", dict(info, reason="marginal: grid depth varies around the required depth")


def edge_depth_profile(samples, clearances, step_km=10.0):
    """
    Per-edge summary used by the router so draft can be applied without resampling:
    (sustained depth outside Malacca/Singapore, sustained depth inside). The sustained depth
    is the minimum, over every run of consecutive reliable samples spanning MIN_SHALLOW_RUN_KM,
    of the deepest value in that run - so only a continuous shallow stretch can block an edge.
    Reliable = open-water samples (not narrow water, not near shore, data present).
    """
    w = int(math.ceil(MIN_SHALLOW_RUN_KM / step_km)) + 1
    out_min, in_min = math.inf, math.inf
    run = []
    for (lat, lon), c in list(zip(samples, clearances)) + [((None, None), None)]:
        deep = None
        if lat is not None and not narrow_water(lat, lon) and not (c is not None and c < config.NEARSHORE_UNVERIFIED_KM):
            deep = deepest_neighbour_m(lat, lon)
        if deep is None:
            run = []
            continue
        run.append((deep, _in_box(lat, lon, MALACCA_SINGAPORE)))
        if len(run) >= w:
            window = run[-w:]
            top = max(d for d, _ in window)
            if any(z for _, z in window):
                in_min = min(in_min, top)
            else:
                out_min = min(out_min, top)
    return out_min, in_min


def edge_blocked(profile, draft_m) -> bool:
    """True when gridded open-water depth along the edge is below the required depth for this draft."""
    if not profile or draft_m is None:
        return False
    out_min, in_min = profile
    return out_min < required_depth_m(draft_m) or in_min < required_depth_m(draft_m, *_MS_REF)


_MS_REF = (3.0, 100.0)   # a point inside the Malacca/Singapore box (selects its UKC rule)


def _haversine_km(lat1, lon1, lat2, lon2):
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(min(1.0, a)))


def route_draft_check(route, draft_m, step_km=5.0, port_zone_km=40.0, clearance_fn=None, ports=None,
                      port_ends=(True, True)):
    """
    Check a whole route (list of {lat, lon}) for a draft. Returns a summary with
    km verified / unverified, conflicts (positions, depths) and an overall status:
      CONFLICT                 gridded open-water depth below draft + UKC somewhere
      PASS_OPEN_WATER          no conflict in the verified parts (port approaches / straits unverified)
      UNVERIFIED               bathymetry unavailable, or no sample of the route could be verified
    `ports`: optional [{"name", "depth_m"}] for origin / destination indicative depth comparison.
    """
    if not available():
        return {"status": "UNVERIFIED", "source": SOURCE, "reason": "bathymetry file not available",
                "draft_m": draft_m, "conflicts": [], "verified_km": 0.0, "unverified_km": None}
    pts = [(p["lat"], p["lon"]) if isinstance(p, dict) else p for p in route]
    start, end = pts[0], pts[-1]
    samples = []
    for a, b in zip(pts, pts[1:]):
        seg = _haversine_km(a[0], a[1], b[0], b[1])
        n = max(1, int(math.ceil(seg / step_km)))
        for k in range(n):
            f = (k + 0.5) / n
            lat, lon = a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])
            in_port = ((port_ends[0] and _haversine_km(lat, lon, *start) < port_zone_km)
                       or (port_ends[1] and _haversine_km(lat, lon, *end) < port_zone_km))
            c = clearance_fn(lat, lon) if clearance_fn else None
            status, info = classify(lat, lon, draft_m, c, in_port)
            samples.append([status, info, seg / n])
    # A conflict must be sustained over MIN_SHALLOW_RUN_KM; shorter shallow patches are unverified
    i = 0
    while i < len(samples):
        if samples[i][0] != "conflict":
            i += 1
            continue
        j = i
        while j < len(samples) and samples[j][0] == "conflict":
            j += 1
        if sum(s[2] for s in samples[i:j]) < MIN_SHALLOW_RUN_KM:
            for s in samples[i:j]:
                s[0] = "unverified"
                s[1] = dict(s[1], reason="short shallow patch in grid (< 20 km): not conclusive")
        i = j
    total = verified = unverified = 0.0
    conflicts, unverified_reasons, min_ok = [], {}, None
    for status, info, piece in samples:
        total += piece
        lat, lon = info["lat"], info["lon"]
        if status == "ok":
            verified += piece
            min_ok = info["grid_depth_m"] if min_ok is None else min(min_ok, info["grid_depth_m"])
        elif status == "conflict":
            verified += piece
            if not conflicts or _haversine_km(lat, lon, conflicts[-1]["lat"], conflicts[-1]["lon"]) > 20.0:
                conflicts.append(info)
        else:
            unverified += piece
            key = info["reason"].split(":")[0]
            unverified_reasons[key] = round(unverified_reasons.get(key, 0.0) + piece, 1)
    port_checks = []
    for p in ports or []:
        if p.get("depth_m") is None:
            continue
        need = round(draft_m * (1.0 + config.UKC_PORT_FRACTION), 2)
        port_checks.append({"port": p.get("name"), "registry_depth_m": p["depth_m"],
                            "draft_m": draft_m, "exceeds": draft_m > p["depth_m"],
                            "required_depth_m": need, "insufficient_ukc": p["depth_m"] < need,
                            "ukc_rule": f"draft + {config.UKC_PORT_FRACTION * 100:g}% (typical; port rules vary)",
                            "note": "indicative registry value - verify with the port authority"})
    # Unknown depth is never reported as safe: with nothing verifiable the route is UNVERIFIED.
    status = "CONFLICT" if conflicts else "PASS_OPEN_WATER" if verified > 0 else "UNVERIFIED"
    return {
        "status": status,
        "draft_m": draft_m,
        "ukc_rule": (f"UKC >= max({config.UKC_MIN_M:g} m, {config.UKC_OPEN_SEA_FRACTION * 100:g}% of draft); "
                     f">= {config.UKC_MALACCA_SINGAPORE_M:g} m in the Straits of Malacca & Singapore"),
        "required_depth_open_sea_m": required_depth_m(draft_m),
        "required_depth_malacca_m": required_depth_m(draft_m, *_MS_REF),
        "total_km": round(total, 1),
        "verified_km": round(verified, 1),
        "unverified_km": round(unverified, 1),
        "verified_fraction": round(verified / total, 3) if total else 0.0,
        "unverified_breakdown_km": unverified_reasons,
        "min_verified_depth_m": min_ok,
        "conflicts": conflicts[:20],
        "port_depth_checks": port_checks,
        "source": SOURCE,
        "statement": ("Gridded depth is below draft + UKC on part of this route." if conflicts else
                      "No depth conflict found in the open-water parts that could be checked. Port approaches "
                      "and narrow straits are NOT verified at this resolution: consult ENCs and port authorities."
                      if verified > 0 else
                      "No part of this route could be depth-checked: depth is UNKNOWN (not assumed safe)."),
    }
