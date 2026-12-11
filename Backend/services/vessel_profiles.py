"""
Vessel classes used by the voyage model (data/vessel_profiles.json).

The profiles are REPRESENTATIVE DEFAULTS (model assumptions), each overridable per
request. What a vessel class changes in Varuna, and nothing else:

  routing      draft (with bathymetry) blocks graph edges that are too shallow;
               hs_limit_m / wind_limit_kt scale the heavy-weather edge cost, so rough seas
               push a low-limit vessel (general cargo) further away than a tanker;
               operating speed sets the ETA at which forecasts and cyclone positions are read
  performance  speed range, fuel curve (cube law in speed, Admiralty 2/3 law in displacement),
               fuel type (CO2 factor, price), voluntary speed reduction above the limits
  CII          IMO ship type, DWT / GT capacity and size band
  cost         daily hire
"""
import copy
import json
import math
import os

_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "vessel_profiles.json")

with open(_PATH, encoding="utf-8") as _f:
    _DOC = json.load(_f)

PROFILES = _DOC["profiles"]
ABOUT = _DOC["_about"]
FIELDS = _DOC["_fields"]

ALIASES = {
    "container_ship": "container", "containership": "container",
    "bulk_carrier": "bulk", "bulker": "bulk",
    "oil_tanker": "tanker", "aframax": "tanker", "crude_tanker": "vlcc",
    "general": "general_cargo", "general_cargo_ship": "general_cargo",
    "lng": "lng_carrier", "lpg": "lpg_carrier", "gas_carrier": "lpg_carrier",
}

OVERRIDABLE = ("dwt", "gt", "design_draft_m", "min_draft_m", "service_speed_kn", "min_speed_kn", "max_speed_kn",
               "ref_speed_kn", "me_fuel_tpd_at_ref", "aux_fuel_tpd", "fuel_type", "hs_limit_m", "wind_limit_kt",
               "daily_hire_usd")
FUEL_TYPES = ("hfo", "mgo", "lng")
# Plausibility bounds for overrides (reject typos / NaN / absurd values; not design limits)
OVERRIDE_BOUNDS = {
    "dwt": (100.0, 600000.0), "gt": (100.0, 300000.0), "design_draft_m": (1.0, 30.0), "min_draft_m": (0.5, 30.0),
    "service_speed_kn": (2.0, 40.0), "min_speed_kn": (1.0, 40.0), "max_speed_kn": (2.0, 45.0),
    "ref_speed_kn": (2.0, 40.0), "me_fuel_tpd_at_ref": (0.1, 500.0), "aux_fuel_tpd": (0.0, 50.0),
    "hs_limit_m": (0.5, 20.0), "wind_limit_kt": (5.0, 120.0), "daily_hire_usd": (0.0, 1e6),
}


class VesselError(ValueError):
    pass


def canonical_type(ship_type: str) -> str:
    key = (ship_type or "container").strip().lower().replace("-", "_").replace(" ", "_")
    key = ALIASES.get(key, key)
    if key not in PROFILES:
        raise VesselError(f"Unknown ship type '{ship_type}'. Supported: {', '.join(sorted(PROFILES))}")
    return key


def resolve(ship_type: str, overrides: dict = None) -> dict:
    """Profile for a ship type with per-request overrides applied (validated)."""
    key = canonical_type(ship_type)
    v = copy.deepcopy(PROFILES[key])
    v["ship_type"] = key
    applied = {}
    for k, val in (overrides or {}).items():
        if val is None:
            continue
        if k not in OVERRIDABLE:
            raise VesselError(f"Vessel parameter '{k}' cannot be overridden")
        if k == "fuel_type":
            if val not in FUEL_TYPES:
                raise VesselError(f"fuel_type must be one of {FUEL_TYPES}")
        else:
            try:
                val = float(val)
            except (TypeError, ValueError):
                raise VesselError(f"Vessel parameter '{k}' must be a number")
            lo, hi = OVERRIDE_BOUNDS[k]
            if not math.isfinite(val) or val < lo or val > hi or (val <= 0 and k != "aux_fuel_tpd"):
                raise VesselError(f"Vessel parameter '{k}'={val!r} is outside the plausible range {lo:g}-{hi:g}")
        v[k] = val
        applied[k] = val
    if v["min_speed_kn"] >= v["max_speed_kn"]:
        raise VesselError("min_speed_kn must be below max_speed_kn")
    if v["min_draft_m"] >= v["design_draft_m"]:
        raise VesselError("min_draft_m must be below design_draft_m")
    v["overrides_applied"] = applied
    v["is_default_profile"] = not applied
    return v


def validate_operating(vessel: dict, speed_kn: float, draft_m: float) -> list:
    """Physically/operationally impossible inputs for this vessel class -> error messages."""
    errors = []
    if not (vessel["min_speed_kn"] <= speed_kn <= vessel["max_speed_kn"]):
        errors.append(f"Operating speed {speed_kn:g} kn is outside the {vessel['label']} range "
                      f"{vessel['min_speed_kn']:g}-{vessel['max_speed_kn']:g} kn")
    if not (vessel["min_draft_m"] <= draft_m <= vessel["design_draft_m"] + 1e-6):
        errors.append(f"Draft {draft_m:g} m is outside the {vessel['label']} range "
                      f"{vessel['min_draft_m']:g} m (ballast) - {vessel['design_draft_m']:g} m (summer draft)")
    return errors


def public_profiles() -> dict:
    return {"about": ABOUT, "fields": FIELDS,
            "profiles": {k: dict(v, ship_type=k) for k, v in PROFILES.items()}}
