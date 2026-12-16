"""
IMO Carbon Intensity Indicator (CII) - regulatory maths and a clearly separated
single-voyage estimate.

Regulatory (annual) chain, MARPOL Annex VI reg. 28 with G1-G4 (see imo_cii_constants):
  CO2 [g]            = sum_j FC_j [g] x CF_j
  attained CII       = CO2 / (Capacity x D_t)          gCO2 / (dwt.nm)  or  gCO2 / (GT.nm)
                       Capacity = DWT at summer load line (cargo ships) or GT (ro-ro, cruise),
                       D_t = distance travelled in the calendar year (nm)
  CII_ref            = a x Capacity^(-c)                (band-specific a, c; some bands fix Capacity)
  required CII       = (1 - Z/100) x CII_ref            (Z for the reporting year)
  boundaries         = exp(d_i) x required CII, i = 1..4
  rating             A < superior <= B < lower <= C < upper <= D < inferior <= E

compute_annual_cii()  implements that chain for annual totals (without the G5 correction
                      factors / voyage adjustments, which are reported as not applied).
compute_voyage_cii_estimate()  applies the same formula to ONE voyage. A single voyage
                      excludes port stays, idling, ballast legs and the rest of the year, so the
                      result is labelled an INDICATIVE VOYAGE CARBON INTENSITY with an
                      indicative band - never an IMO rating.
"""
import math
from typing import Dict, Optional

from routing_engine.imo_cii_constants import (CARBON_FACTORS, MIN_GT_FOR_CII, RATING_VECTORS, REDUCTION_FACTORS_Z,
                                            REFERENCE_LINES, SOURCES)

KM_PER_NM = 1.852


def _band(bands, capacity):
    for b in bands:
        if capacity >= b["lo"] and (b["hi"] is None or capacity < b["hi"]):
            return b
    raise ValueError("capacity outside the defined bands")


def reference_cii(cii_type: str, capacity: float) -> Dict:
    """CII_ref = a x Capacity^(-c) for the ship type and its size band (G2, MEPC.353(78)).

    Bands that fix the capacity (e.g. bulk carriers >= 279,000 DWT) use that fixed value; it is
    returned as capacity_used. Raises KeyError for an unknown type, ValueError outside the bands.
    """
    spec = REFERENCE_LINES[cii_type]
    band = _band(spec["bands"], capacity)
    cap_used = band.get("fixed_capacity", capacity)
    return {"cii_ref": band["a"] * math.pow(cap_used, -band["c"]), "a": band["a"], "c": band["c"],
            "capacity_used": cap_used, "basis": spec["basis"]}


def required_cii(cii_type: str, capacity: float, year: int) -> Optional[Dict]:
    """Required CII = (1 - Z/100) x CII_ref for the reporting year (G3, MEPC.338(76)).

    Returns the reference_cii() fields plus z_pct and required, or None for a year without an
    adopted Z factor.
    """
    z = REDUCTION_FACTORS_Z.get(int(year))
    if z is None:
        return None
    ref = reference_cii(cii_type, capacity)
    return dict(ref, z_pct=z, required=(1.0 - z / 100.0) * ref["cii_ref"])


def rating_boundaries(cii_type: str, capacity: float, required: float) -> Dict:
    """A/B/C/D/E boundaries: exp(d_i) x required CII with the type's dd vector (G4, MEPC.354(78)).

    RATING_VECTORS stores exp(d_i) already, so each boundary is a plain product.
    """
    dd = _band(RATING_VECTORS[cii_type], capacity)["dd"]
    return {"superior": dd[0] * required, "lower": dd[1] * required,
            "upper": dd[2] * required, "inferior": dd[3] * required, "dd_vector": dd}


def rate(attained: float, b: Dict) -> str:
    """Rating letter for an attained CII; each boundary is an exclusive upper limit (G4).

    attained < superior -> A, < lower -> B, < upper -> C, < inferior -> D, otherwise E.
    """
    if attained < b["superior"]:
        return "A"
    if attained < b["lower"]:
        return "B"
    if attained < b["upper"]:
        return "C"
    if attained < b["inferior"]:
        return "D"
    return "E"


def co2_tonnes(fuel_by_type: Dict[str, float]) -> float:
    """Tonnes of CO2 = sum of fuel tonnes x IMO carbon factor CF (t CO2 / t fuel) per fuel type.

    Keys are CARBON_FACTORS ids (hfo, lfo, mgo, lng, ...); an unknown fuel raises ValueError rather
    than being silently ignored.
    """
    total = 0.0
    for fuel, t in fuel_by_type.items():
        if fuel not in CARBON_FACTORS:
            raise ValueError(f"No IMO carbon factor for fuel '{fuel}'")
        total += t * CARBON_FACTORS[fuel]["cf"]
    return total


def _capacity(vessel: Dict) -> float:
    basis = REFERENCE_LINES[vessel["cii_type"]]["basis"]
    return float(vessel["gt"] if basis == "GT" else vessel["dwt"])


def compute_annual_cii(cii_type: str, capacity: float, distance_nm: float, fuel_by_type: Dict[str, float],
                       year: int, gt: Optional[float] = None) -> Dict:
    """Annual attained CII and rating (regulatory chain, no G5 corrections)."""
    if cii_type not in REFERENCE_LINES:
        return {"error": f"No IMO CII reference line for ship type '{cii_type}'", "rating": None}
    if not capacity or capacity <= 0 or not distance_nm or distance_nm <= 0:
        return {"error": "Capacity and distance must be > 0", "rating": None}
    co2 = co2_tonnes(fuel_by_type)
    if co2 <= 0:
        return {"error": "Fuel consumption must be > 0", "rating": None}
    attained = co2 * 1e6 / (capacity * distance_nm)
    req = required_cii(cii_type, capacity, year)
    out = {"attained_cii": attained, "co2_t": co2, "capacity": capacity, "distance_nm": distance_nm,
           "basis": REFERENCE_LINES[cii_type]["basis"], "year": year,
           "correction_factors_applied": False, "sources": SOURCES}
    if gt is not None and gt < MIN_GT_FOR_CII:
        return dict(out, rating=None, error=f"CII not applicable below {MIN_GT_FOR_CII:,} GT")
    if req is None:
        return dict(out, rating=None, error=f"No adopted reduction factor Z for {year}")
    b = rating_boundaries(cii_type, capacity, req["required"])
    return dict(out, cii_ref=req["cii_ref"], required_cii=req["required"], z_pct=req["z_pct"],
                boundaries=b, rating=rate(attained, b))


def compute_voyage_cii_estimate(vessel: Dict, distance_km: float, fuel_t: float, year: int,
                                fuel_by_type: Optional[Dict[str, float]] = None) -> Dict:
    """
    Indicative carbon intensity of ONE voyage, compared with the annual required CII.
    vessel: resolved vessel profile (cii_type, dwt, gt, fuel_type).
    """
    base = {"estimate_type": "voyage", "is_official_annual_rating": False,
            "grade": None, "attained_cii": None, "required_cii": None, "co2_emissions_tons": None,
            "label": "Indicative voyage carbon intensity (not an IMO CII rating)"}
    cii_type = vessel.get("cii_type")
    if cii_type not in REFERENCE_LINES:
        return dict(base, error=f"No IMO CII reference line for ship type '{cii_type}'")
    if distance_km is None or distance_km <= 0:
        return dict(base, error="CII unavailable: route distance must be > 0")
    if fuel_t is None or fuel_t <= 0:
        return dict(base, error="CII unavailable: fuel consumption must be > 0")
    fuel_by_type = fuel_by_type or {vessel.get("fuel_type", "hfo"): fuel_t}
    try:
        co2 = co2_tonnes(fuel_by_type)
    except ValueError as e:
        return dict(base, error=str(e))
    capacity = _capacity(vessel)
    distance_nm = distance_km / KM_PER_NM
    attained = co2 * 1e6 / (capacity * distance_nm)
    fuel = vessel.get("fuel_type", "hfo")
    out = dict(base, attained_cii=round(attained, 3), co2_emissions_tons=round(co2, 1),
               fuel_consumed_tons=round(fuel_t, 1), capacity_value=capacity,
               capacity_basis=REFERENCE_LINES[cii_type]["basis"], distance_nm=round(distance_nm, 1),
               ship_type=REFERENCE_LINES[cii_type]["label"], year=year,
               emission_factor_used=f"{CARBON_FACTORS[fuel]['cf']} t CO2/t fuel ({CARBON_FACTORS[fuel]['name']})",
               unit=f"gCO2/({REFERENCE_LINES[cii_type]['basis']}.nm)", sources=SOURCES,
               correction_factors_applied=False)
    applicable = vessel.get("gt") is None or vessel["gt"] >= MIN_GT_FOR_CII
    req = required_cii(cii_type, capacity, year)
    if not applicable:
        return dict(out, applicability=f"Below {MIN_GT_FOR_CII:,} GT: CII regulation does not apply",
                    regulatory_note="Voyage carbon intensity shown for information only.")
    if req is None:
        return dict(out, applicability="CII applies",
                    regulatory_note=f"No adopted reduction factor Z for {year}: required CII not available.")
    b = rating_boundaries(cii_type, capacity, req["required"])
    return dict(out,
                applicability="CII applies (>= 5,000 GT); rating is annual",
                reference_cii=round(req["cii_ref"], 3), required_cii=round(req["required"], 3),
                reduction_target_pct=f"{req['z_pct']:g}% ({year})",
                reference_line={"a": req["a"], "c": req["c"], "capacity_used": req["capacity_used"]},
                boundaries={"A_below": round(b["superior"], 3), "B_below": round(b["lower"], 3),
                            "C_below": round(b["upper"], 3), "D_below": round(b["inferior"], 3)},
                grade=rate(attained, b),
                grade_label="Indicative band for this voyage only",
                ratio_to_required=round(attained / req["required"], 3),
                regulatory_note=("Single-voyage estimate: the official CII is an ANNUAL figure from IMO DCS "
                                 "data (all voyages, port and idle time, G5 corrections). This band only "
                                 "compares route alternatives and is not an IMO rating."))


# Backward-compatible name used elsewhere in the codebase
compute_imo_cii = compute_voyage_cii_estimate
