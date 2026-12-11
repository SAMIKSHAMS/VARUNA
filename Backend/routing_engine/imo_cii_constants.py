"""
IMO operational Carbon Intensity Indicator (CII) constants - MARPOL Annex VI regulation 28.

Verified on 2026-10-11 against the IMO resolution texts (wwwcdn.imo.org):
  G1  MEPC.352(78)  CII calculation guidelines (attained CII = sum CO2 / (Capacity x D_t))
  G2  MEPC.353(78)  reference lines, Table 1 (parameters a, c; CII_ref = a * Capacity^-c)
  G3  MEPC.338(76)  reduction factors Z 2023-2026, as amended at MEPC 83 (2025) for 2027-2030
                    (13.625 / 16.250 / 18.875 / 21.500 %, confirmed by DNV's MEPC 83 summary;
                    the amending resolution is cited by class societies as MEPC.400(83))
  G4  MEPC.354(78)  rating boundaries, Table 1 (dd vectors after exponential transformation)
  CF  MEPC.352(78)  Table of carbon conversion factors (t CO2 / t fuel)

Applicability (regulation 28): ships of 5,000 GT and above of the listed types; the
rating is ANNUAL, from IMO DCS data. Correction factors and voyage adjustments of
MEPC.355(78) (G5) are NOT implemented here.
"""

# ------------------------------------------------------------------------------
# Carbon conversion factors CF (t CO2 per t fuel), MEPC.352(78) G1
# Very-low-sulphur fuel oil has no separate CF in G1; Varuna costs VLSFO but uses
# the HFO factor 3.114 (an assumption: some VLSFO grades are closer to LFO, 3.151).
# ------------------------------------------------------------------------------
CARBON_FACTORS = {
    "hfo": {"name": "Heavy fuel oil (used for VLSFO)", "cf": 3.114},
    "lfo": {"name": "Light fuel oil", "cf": 3.151},
    "mgo": {"name": "Diesel / gas oil (MGO/MDO)", "cf": 3.206},
    "lng": {"name": "Liquefied natural gas", "cf": 2.750},
    "lpg_propane": {"name": "LPG (propane)", "cf": 3.000},
    "lpg_butane": {"name": "LPG (butane)", "cf": 3.030},
    "ethane": {"name": "Ethane", "cf": 2.927},
    "methanol": {"name": "Methanol", "cf": 1.375},
    "ethanol": {"name": "Ethanol", "cf": 1.913},
}

# ------------------------------------------------------------------------------
# Reduction factor Z (% below the 2019 reference line), G3
# ------------------------------------------------------------------------------
REDUCTION_FACTORS_Z = {
    2023: 5.0, 2024: 7.0, 2025: 9.0, 2026: 11.0,        # MEPC.338(76)
    2027: 13.625, 2028: 16.250, 2029: 18.875, 2030: 21.500,  # MEPC 83 amendment
}

# ------------------------------------------------------------------------------
# Reference lines, MEPC.353(78) Table 1.
# Each band: capacity range [lo, hi) in DWT or GT, optional fixed capacity used in the
# reference line, a and c.  CII_ref = a * Capacity ** (-c)
# ------------------------------------------------------------------------------
REFERENCE_LINES = {
    "bulk": {"label": "Bulk carrier", "basis": "DWT", "bands": [
        {"lo": 279000, "hi": None, "fixed_capacity": 279000, "a": 4745.0, "c": 0.622},
        {"lo": 0, "hi": 279000, "a": 4745.0, "c": 0.622}]},
    "gas_carrier": {"label": "Gas carrier", "basis": "DWT", "bands": [
        {"lo": 65000, "hi": None, "a": 14405e7, "c": 2.071},
        {"lo": 0, "hi": 65000, "a": 8104.0, "c": 0.639}]},
    "tanker": {"label": "Tanker", "basis": "DWT", "bands": [{"lo": 0, "hi": None, "a": 5247.0, "c": 0.610}]},
    "container": {"label": "Container ship", "basis": "DWT", "bands": [{"lo": 0, "hi": None, "a": 1984.0, "c": 0.489}]},
    "general_cargo": {"label": "General cargo ship", "basis": "DWT", "bands": [
        {"lo": 20000, "hi": None, "a": 31948.0, "c": 0.792},
        {"lo": 0, "hi": 20000, "a": 588.0, "c": 0.3885}]},
    "refrigerated_cargo": {"label": "Refrigerated cargo carrier", "basis": "DWT",
                           "bands": [{"lo": 0, "hi": None, "a": 4600.0, "c": 0.557}]},
    "combination_carrier": {"label": "Combination carrier", "basis": "DWT",
                            "bands": [{"lo": 0, "hi": None, "a": 5119.0, "c": 0.622}]},
    "lng_carrier": {"label": "LNG carrier", "basis": "DWT", "bands": [
        {"lo": 100000, "hi": None, "a": 9.827, "c": 0.000},
        {"lo": 65000, "hi": 100000, "a": 14479e10, "c": 2.673},
        {"lo": 0, "hi": 65000, "fixed_capacity": 65000, "a": 14779e10, "c": 2.673}]},
    "ro_ro_vehicle": {"label": "Ro-ro cargo ship (vehicle carrier)", "basis": "GT", "bands": [
        {"lo": 57700, "hi": None, "fixed_capacity": 57700, "a": 3627.0, "c": 0.590},
        {"lo": 30000, "hi": 57700, "a": 3627.0, "c": 0.590},
        {"lo": 0, "hi": 30000, "a": 330.0, "c": 0.329}]},
    "ro_ro_cargo": {"label": "Ro-ro cargo ship", "basis": "GT", "bands": [{"lo": 0, "hi": None, "a": 1967.0, "c": 0.485}]},
    "ro_ro_passenger": {"label": "Ro-ro passenger ship", "basis": "GT",
                        "bands": [{"lo": 0, "hi": None, "a": 2023.0, "c": 0.460}]},
    "cruise_passenger": {"label": "Cruise passenger ship", "basis": "GT",
                         "bands": [{"lo": 0, "hi": None, "a": 930.0, "c": 0.383}]},
}

# ------------------------------------------------------------------------------
# Rating boundaries, MEPC.354(78) Table 1: (exp(d1), exp(d2), exp(d3), exp(d4)).
# superior = exp(d1) * required CII, lower = exp(d2) * ..., upper = exp(d3) * ...,
# inferior = exp(d4) * ...   A: < superior; B: < lower; C: < upper; D: < inferior; else E.
# ------------------------------------------------------------------------------
RATING_VECTORS = {
    "bulk": [{"lo": 0, "hi": None, "dd": (0.86, 0.94, 1.06, 1.18)}],
    "gas_carrier": [{"lo": 65000, "hi": None, "dd": (0.81, 0.91, 1.12, 1.44)},
                    {"lo": 0, "hi": 65000, "dd": (0.85, 0.95, 1.06, 1.25)}],
    "tanker": [{"lo": 0, "hi": None, "dd": (0.82, 0.93, 1.08, 1.28)}],
    "container": [{"lo": 0, "hi": None, "dd": (0.83, 0.94, 1.07, 1.19)}],
    "general_cargo": [{"lo": 0, "hi": None, "dd": (0.83, 0.94, 1.06, 1.19)}],
    "refrigerated_cargo": [{"lo": 0, "hi": None, "dd": (0.78, 0.91, 1.07, 1.20)}],
    "combination_carrier": [{"lo": 0, "hi": None, "dd": (0.87, 0.96, 1.06, 1.14)}],
    "lng_carrier": [{"lo": 100000, "hi": None, "dd": (0.89, 0.98, 1.06, 1.13)},
                    {"lo": 0, "hi": 100000, "dd": (0.78, 0.92, 1.10, 1.37)}],
    "ro_ro_vehicle": [{"lo": 0, "hi": None, "dd": (0.86, 0.94, 1.06, 1.16)}],
    "ro_ro_cargo": [{"lo": 0, "hi": None, "dd": (0.76, 0.89, 1.08, 1.27)}],
    "ro_ro_passenger": [{"lo": 0, "hi": None, "dd": (0.76, 0.92, 1.14, 1.30)}],
    "cruise_passenger": [{"lo": 0, "hi": None, "dd": (0.87, 0.95, 1.06, 1.16)}],
}

MIN_GT_FOR_CII = 5000

SOURCES = {
    "calculation": "MEPC.352(78) (G1)",
    "reference_lines": "MEPC.353(78) Table 1 (G2)",
    "reduction_factors": "MEPC.338(76) (G3), 2027-2030 amended at MEPC 83",
    "rating_boundaries": "MEPC.354(78) Table 1 (G4)",
    "carbon_factors": "MEPC.352(78) (G1) CF table",
}
