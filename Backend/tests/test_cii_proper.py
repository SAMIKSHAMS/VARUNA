"""
IMO CII maths - independent, hand-checkable cases.

Expected numbers were computed step by step outside the module (shown in each test)
from the formulas and tables of MEPC.352(78) / 353(78) / 354(78) and the Z factors.
Run:  python tests/test_cii_proper.py   (from the Backend folder)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routing_engine.cii_calculator import (co2_tonnes, compute_annual_cii, compute_voyage_cii_estimate, rate,
                                         rating_boundaries, reference_cii, required_cii)


def close(a, b, tol=1e-3):
    return abs(a - b) <= tol * max(1.0, abs(b))


def test_imo_g4_worked_example():
    # MEPC.354(78) text: bulk carrier, required CII 10 -> boundaries 8.6 / 9.4 / 10.6 / 11.8; attained 9 -> "B"
    b = rating_boundaries("bulk", 82000, 10.0)
    assert [round(b[k], 2) for k in ("superior", "lower", "upper", "inferior")] == [8.6, 9.4, 10.6, 11.8]
    assert rate(9.0, b) == "B"
    # boundaries are strict upper limits
    assert rate(8.6, b) == "B" and rate(8.59, b) == "A" and rate(11.8, b) == "E"


def test_bulk_reference_and_voyage():
    # CII_ref = 4745 * 82000^-0.622 = 4.16720 ; required 2026 = 0.89 * 4.16720 = 3.70881
    r = required_cii("bulk", 82000, 2026)
    assert close(r["cii_ref"], 4.16720) and close(r["required"], 3.70881) and r["z_pct"] == 11.0
    # voyage: 300 t HFO x 3.114 = 934.2 t CO2; 2,000 nm; AER = 934.2e6 / (82000 x 2000) = 5.69634
    v = compute_voyage_cii_estimate({"cii_type": "bulk", "dwt": 82000, "gt": 44000, "fuel_type": "hfo"},
                                    2000 * 1.852, 300.0, 2026)
    assert close(v["co2_emissions_tons"], 934.2) and close(v["attained_cii"], 5.696)
    # boundaries 3.1896 / 3.4863 / 3.9313 / 4.3764 -> 5.696 is E (indicative only)
    assert v["grade"] == "E" and v["is_official_annual_rating"] is False
    assert "not an IMO" in v["label"]


def test_container():
    # ref = 1984 * 100000^-0.489 = 7.12101; required = 6.33770; container exp(d3) = 1.07 (not 1.06)
    r = required_cii("container", 100000, 2026)
    assert close(r["cii_ref"], 7.12101) and close(r["required"], 6.33770)
    b = rating_boundaries("container", 100000, r["required"])
    assert close(b["upper"], 6.7813)
    # 900 t HFO over 3,000 nm: AER = 2802.6e6 / (100000 x 3000) = 9.342 -> above 7.5419 -> E
    v = compute_voyage_cii_estimate({"cii_type": "container", "dwt": 100000, "gt": 90000, "fuel_type": "hfo"},
                                    3000 * 1.852, 900.0, 2026)
    assert close(v["attained_cii"], 9.342) and v["grade"] == "E"


def test_size_bands():
    # LNG 65k-100k DWT: a = 14479E10, c = 2.673 -> 85,000 DWT: 9.64721
    assert close(reference_cii("lng_carrier", 85000)["cii_ref"], 9.64721)
    # LNG < 65k DWT uses fixed capacity 65,000 with a = 14779E10: 20.17101
    r = reference_cii("lng_carrier", 50000)
    assert close(r["cii_ref"], 20.17101) and r["capacity_used"] == 65000
    # LNG >= 100k: a = 9.827, c = 0 -> constant
    assert close(reference_cii("lng_carrier", 150000)["cii_ref"], 9.827)
    # General cargo < 20k DWT: 588 * 12000^-0.3885 = 15.29732
    assert close(reference_cii("general_cargo", 12000)["cii_ref"], 15.29732)
    # Gas carrier < 65k DWT: 8104 * 55000^-0.639 = 7.57893
    assert close(reference_cii("gas_carrier", 55000)["cii_ref"], 7.57893)
    # Bulk >= 279k DWT is capped at 279,000: 4745 * 279000^-0.622 = 1.94568
    assert close(reference_cii("bulk", 300000)["cii_ref"], 1.94568)


def test_reduction_factors():
    # 2027 Z = 13.625 %: LNG 85k required = 9.64721 * 0.86375 = 8.33278
    assert close(required_cii("lng_carrier", 85000, 2027)["required"], 8.33278)
    assert required_cii("bulk", 82000, 2031) is None       # no adopted Z yet


def test_capacity_not_scaled_by_draft():
    # The regulatory capacity is the summer-load-line DWT, independent of the voyage draft
    vessel = {"cii_type": "tanker", "dwt": 115000, "gt": 62000, "fuel_type": "hfo"}
    a = compute_voyage_cii_estimate(vessel, 3000.0, 100.0, 2026)
    assert a["capacity_value"] == 115000


def test_fuel_factor_lng():
    # 100 t LNG x 2.750 = 275 t CO2
    v = compute_voyage_cii_estimate({"cii_type": "lng_carrier", "dwt": 85000, "gt": 115000, "fuel_type": "lng"},
                                    1852.0, 100.0, 2026)
    assert close(v["co2_emissions_tons"], 275.0)


def test_co2_mixed_fuels():
    # 1,000 t HFO x 3.114 + 50 t MGO x 3.206 = 3,114 + 160.3 = 3,274.3 t CO2
    assert close(co2_tonnes({"hfo": 1000.0, "mgo": 50.0}), 3274.3)
    assert co2_tonnes({}) == 0.0
    # a fuel without an IMO carbon factor is an error, never silently counted as zero CO2
    try:
        co2_tonnes({"coal": 10.0})
        raise AssertionError("unknown fuel accepted")
    except ValueError as e:
        assert "coal" in str(e)


def test_missing_and_invalid_inputs():
    vessel = {"cii_type": "bulk", "dwt": 82000, "gt": 44000, "fuel_type": "hfo"}
    assert compute_voyage_cii_estimate(vessel, 0, 10, 2026)["error"]
    assert compute_voyage_cii_estimate(vessel, 100, None, 2026)["error"]
    assert compute_voyage_cii_estimate({"cii_type": "submarine", "dwt": 1}, 100, 10, 2026)["error"]
    small = compute_voyage_cii_estimate({"cii_type": "general_cargo", "dwt": 3000, "gt": 2000, "fuel_type": "hfo"},
                                        500, 5, 2026)
    assert small["grade"] is None and "does not apply" in small["applicability"]
    assert compute_voyage_cii_estimate(vessel, 100, 10, 2032)["required_cii"] is None


def test_annual_chain():
    # 82k DWT bulk, 60,000 nm/year, 7,000 t HFO: AER = 21798e6 / (82000*60000) = 4.43049 -> > 4.3764 -> E
    r = compute_annual_cii("bulk", 82000, 60000, {"hfo": 7000.0}, 2026, gt=44000)
    assert close(r["attained_cii"], 4.43049) and r["rating"] == "E" and r["correction_factors_applied"] is False
    # 5,500 t HFO: 17127e6 / (82000*60000) = 3.48110, just below the lower boundary 3.4863 -> B
    r = compute_annual_cii("bulk", 82000, 60000, {"hfo": 5500.0}, 2026, gt=44000)
    assert close(r["attained_cii"], 3.48110) and r["rating"] == "B"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"[PASS] {t.__name__}")
    print(f"ALL {len(tests)} CII TESTS PASSED")
