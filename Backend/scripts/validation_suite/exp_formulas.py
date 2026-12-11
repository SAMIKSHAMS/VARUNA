"""E0 formula verification: every implemented formula, its classification, source and a numerical check."""
import math

from .common import FIXED_EPOCH, add_check, experiment, finalize, gc_km, vincenty_km, verdict, write_csv

KINDS = ("established formula", "published constant", "engineering approximation", "self-designed model")


def e0_formulas(results_by_id):
    from routing_engine.engine import haversine_km as eng_hav
    from routing_engine.weather_penalty import compute_weather_penalty
    from services import config
    from services import cyclone_service as C
    from services.route_plan import bearing_deg, haversine_km, voyage_cost
    from services.ports import PORTS
    from services.vessel_profiles import resolve
    from services.voyage_model import segment_performance
    exp = experiment(
        "E0", "Formula verification and classification", "algorithm",
        objective="List every formula the prototype uses, classify it and verify its implementation numerically.",
        hypothesis="Each implementation reproduces its stated formula; established formulas agree with independent references.",
        functions=["see the formula table"], formulas=["see docs/FORMULA_VALIDATION.md"],
        references=[{"name": "Vincenty (1975) Direct and inverse solutions of geodesics on the ellipsoid, Survey Review 23(176)",
                     "url": "https://doi.org/10.1179/sre.1975.23.176.88", "version": "-", "provenance": "independent WGS84 reference implementation in common.py"}],
        inputs={"points": "VARUNA port registry (26 ports) and the E1 pairs"}, controls=["pure functions, no network"],
        methodology="Compare each implementation with an independent re-implementation or a published value; formulas that are "
                    "self-designed scoring models are verified for internal properties only and marked as such.",
        acceptance=["haversine == independent haversine (rel. diff <= 0.01 %; radius 6371.0 vs 6371.0088 km)",
                    "spherical vs WGS84 distance difference reported (expected <= 0.6 %); bearings within 0.5 deg",
                    "documented anchor values reproduced exactly (wave penalty, 1-2-3 buffer, Rankine anchors, cost arithmetic)",
                    "self-designed models: NOT VALIDATED externally (internal properties only)"])
    F = []

    def rec(name, impl, formula, kind, source, assumption, method, status, evidence):
        assert kind in KINDS
        F.append({"formula": name, "implementation": impl, "expression": formula, "classification": kind, "source": source,
                  "assumptions": assumption, "validation": method, "status": status, "evidence": evidence})

    ports = [(p["lat"], p["lng"]) for p in PORTS]
    pairs = [(a, b) for i, a in enumerate(ports) for b in ports[i + 1:]]
    d_rel = max(abs(haversine_km(*a, *b) - gc_km(*a, *b)) / gc_km(*a, *b) for a, b in pairs)
    e_rel = max(abs(eng_hav(*a, *b) - haversine_km(*a, *b)) for a, b in pairs)
    v_rel = max(abs(haversine_km(*a, *b) - vincenty_km(*a, *b)[0]) / vincenty_km(*a, *b)[0] for a, b in pairs if gc_km(*a, *b) > 50)
    brg = max(abs(((bearing_deg(*a, *b) - vincenty_km(*a, *b)[1]) + 180) % 360 - 180) for a, b in pairs if gc_km(*a, *b) > 50)
    s1 = add_check(exp, "haversine = independent haversine", verdict(d_rel <= 1e-4 and e_rel < 1e-9), "<= 0.01 %",
                   f"max {d_rel * 100:.5f} % over {len(pairs)} port pairs; engine/route_plan copies identical")
    rec("Great-circle distance (haversine)", "services/route_plan.haversine_km, routing_engine/engine.haversine_km",
        "d = 2R asin(sqrt(sin^2(dphi/2) + cos phi1 cos phi2 sin^2(dlambda/2))), R = 6371 km", "established formula",
        "Sinnott (1984) Sky & Telescope 68(2):159; spherical Earth", "sphere instead of WGS84 ellipsoid",
        "independent re-implementation + WGS84 Vincenty", s1,
        f"max rel. diff vs independent {d_rel * 100:.5f} %; spherical vs WGS84 up to {v_rel * 100:.3f} %")
    s2 = add_check(exp, "spherical vs WGS84 (Vincenty) distance", verdict(v_rel <= 0.006), "<= 0.6 %", f"max {v_rel * 100:.3f} %")
    s3 = add_check(exp, "initial bearing vs WGS84 azimuth", verdict(brg <= 0.5), "<= 0.5 deg", f"max {brg:.3f} deg")
    rec("Initial great-circle bearing", "services/route_plan.bearing_deg",
        "theta = atan2(sin dl cos phi2, cos phi1 sin phi2 - sin phi1 cos phi2 cos dl)", "established formula",
        "standard spherical trigonometry", "sphere", "vs Vincenty forward azimuth", s3, f"max {brg:.3f} deg")
    # wave added resistance (documented anchor values)
    h4, f4 = compute_weather_penalty(4.0, 0.0, 0.0), compute_weather_penalty(4.0, 180.0, 0.0)
    s4 = add_check(exp, "wave penalty anchors (4 m head 1.48, following 1.16)", verdict(abs(h4 - 1.48) < 1e-9 and abs(f4 - 1.16) < 1e-9),
                   "1.48 / 1.16", f"{h4:.4f} / {f4:.4f}")
    rec("Wave added-resistance multiplier", "routing_engine/weather_penalty.compute_weather_penalty",
        "m = 1 + (0.02 + 0.04 w) Hs^1.5, w = (1 + cos(rel))/2", "self-designed model",
        "prototype; inspired by added resistance growing with wave height and being largest in head seas (no calibration source)",
        "uncalibrated coefficients 0.02 / 0.04, exponent 1.5", "documented anchor values reproduced", s4,
        f"head 4 m {h4:.3f}, following 4 m {f4:.3f}; external calibration NOT VALIDATED")
    v = resolve("container")
    w = {"wave_height_m": 3.0, "wave_direction_deg": 0.0, "wind_speed_kt": None, "current_speed_kt": None, "current_direction_deg": None}
    sp = segment_performance(v, 18.0, 14.5, 0.0, w, w)
    stw = 18.0 * compute_weather_penalty(3.0, 0.0, 0.0) ** (-1 / 3)
    s5 = add_check(exp, "constant-power speed loss STW = v m^(-1/3)", verdict(abs(sp["stw_kn"] - round(stw, 2)) <= 0.005),
                   f"{stw:.3f} kn", f"{sp['stw_kn']} kn")
    rec("Involuntary speed loss at constant power", "services/voyage_model.segment_performance", "P ~ m v^3 => STW = v m^(-1/3)",
        "engineering approximation", "propeller-law / cube-law assumption (P ~ v^3)", "constant power, no propulsive-efficiency change",
        "closed form vs implementation", s5, f"Hs 3 m head: {sp['stw_kn']} kn")
    e7 = results_by_id.get("E7", {}).get("metrics", {})
    rec("Main-engine fuel vs speed (cube law)", "services/voyage_model.me_fuel_tpd", "ME = ME_ref (v / v_ref)^3",
        "engineering approximation", "Admiralty / cube law as used in IMO GHG Study bottom-up models", "valid near service speed",
        "log-log slope (E7)", "PASS" if abs((e7.get("speed_slope_me") or 0) - 3) <= 0.01 else "FAIL", f"slope {e7.get('speed_slope_me')}")
    rec("Fuel vs draft (Admiralty 2/3 law)", "services/voyage_model.me_fuel_tpd", "ME ~ (T / T_design)^(2/3)",
        "engineering approximation", "Admiralty coefficient (displacement^(2/3)); displacement ~ draft assumed",
        "wall-sided hull (overstates the effect at ballast)", "log-log slope (E7)",
        "PASS" if abs((e7.get("draft_slope_me") or 0) - 2 / 3) <= 0.01 else "FAIL", f"slope {e7.get('draft_slope_me')}")
    rec("Voluntary speed reduction", "services/voyage_model.segment_performance", "STW = 0.75 v when Hs >= Hs_lim or wind >= wind_lim",
        "self-designed model", "configurable assumption (VARUNA_HEAVY_WEATHER_SPEED_FACTOR)", "single step rule",
        "internal (E7 wave sensitivity)", "NOT VALIDATED", "no master-behaviour data")
    # cyclone: 1-2-3 rule buffer
    b = [C.avoidance_buffer_km(h) for h in (24, 48, 72)]
    s6 = add_check(exp, "1-2-3 rule buffer (100/200/300 NM at 24/48/72 h)",
                   verdict(all(abs(x - y) < 1e-6 for x, y in zip(b, (185.2, 370.4, 555.6)))), "185.2 / 370.4 / 555.6 km",
                   " / ".join(f"{x:.1f}" for x in b))
    rec("Cyclone avoidance buffer (mariner's 1-2-3 rule)", "services/cyclone_service.avoidance_buffer_km",
        "R34 + 100 / 200 / 300 NM at 24 / 48 / 72 h lead", "established formula",
        "traditional mariner's 1-2-3 rule (NOAA National Hurricane Center marine guidance)", "linear interpolation, 50 NM at 0 h",
        "anchor values", s6, " / ".join(f"{x:.1f} km" for x in b))
    cyc = {"track": [{"t": FIXED_EPOCH, "lat": 15.0, "lon": 88.0, "r34_km": 250.0, "r50_km": 120.0, "r64_km": 60.0,
                      "max_wind_kt": 100.0}], "observed_epoch": FIXED_EPOCH, "probability": 1.0}
    from routing_engine.engine import haversine_km as hk
    pt_at = lambda dkm: (15.0, 88.0 + dkm / (111.32 * math.cos(math.radians(15.0))))
    w_rmw = C.wind_model_kt(cyc, *pt_at(40.0), FIXED_EPOCH)
    w_r34 = C.wind_model_kt(cyc, *pt_at(250.0), FIXED_EPOCH)
    s7 = add_check(exp, "Rankine vortex anchors (vmax at RMW, 34 kt at R34)", verdict(abs(w_rmw - 100) < 1.0 and abs(w_r34 - 34) < 1.0),
                   "100 kt / 34 kt", f"{w_rmw:.1f} / {w_r34:.1f} kt")
    rec("Cyclone wind field (modified Rankine vortex)", "services/cyclone_service.wind_model_kt",
        "V = Vmax (r / RMW) inside; V = Vmax (RMW / r)^b outside, b fitted so V(R34) = 34 kt", "established formula",
        "Rankine-vortex parametric profile (Depperman 1947 family)", "RMW fixed at 40 km; symmetric storm",
        "anchor values", s7, f"V(RMW) {w_rmw:.1f} kt, V(R34) {w_r34:.1f} kt")
    risks = [C.risk_at(cyc, *pt_at(d), FIXED_EPOCH, FIXED_EPOCH)[0] for d in range(0, 900, 25)]
    mono = all(x >= y - 1e-9 for x, y in zip(risks, risks[1:]))
    s8 = add_check(exp, "cyclone risk score non-increasing with distance", verdict(mono), "monotonic", f"{risks[0]} -> {risks[-1]}")
    rec("Cyclone risk score (100/88/72 inside R64/R50/R34, 60->15 in buffer)", "services/cyclone_service.risk_at",
        "piecewise score x intensity factor x probability", "self-designed model", "VARUNA design choice", "scores are ordinal, not probabilities",
        "monotonicity only; external NOT VALIDATED", s8, "monotonic with distance" if mono else "non-monotonic")
    rec("Waypoint safety score", "safety_engine/safety_risk.assess_route", "max(weighted mean, 0.85 x worst of wave/wind/cyclone/depth)",
        "self-designed model", "VARUNA design choice (weights in safety_risk.WEIGHTS)", "not a probability of loss",
        "range checks in test suites only", "NOT VALIDATED", "no incident data to calibrate against")
    rec("Recommended-route score J", "services/routing_service.select_routes",
        "J = w_t (T/Tmin - 1) 100 + w_c (C/Cmin - 1) 100 + w_r (R - Rmin) + w_cy (E - Emin)", "self-designed model",
        "policy weights (config SCORE_W_*)", "linear trade-off", "policy, not a measurable quantity", "NOT VALIDATED", "policy choice")
    rec("Required depth / UKC", "services/bathymetry.required_depth_m", "T + max(2 m, 0.20 T) [+ >= 3.5 m in Malacca/Singapore]",
        "engineering approximation", "20 % of draft: open-sea rule of thumb; 3.5 m: IMO-adopted Straits of Malacca & Singapore UKC",
        "no squat / tide", "independent implementation (E4)", results_by_id.get("E4", {}).get("checks", [{}])[0].get("status", "NOT VALIDATED"),
        "see E4")
    rec("CO2 = fuel x Cf", "routing_engine/cii_calculator.co2_tonnes", "CO2 = sum fuel_j x Cf_j", "published constant",
        "IMO MEPC.364(79) Cf table", "tank-to-wake", "independent recomputation (E8)",
        next((c["status"] for c in results_by_id.get("E8", {}).get("checks", []) if c["check"].startswith("CO2")), "NOT VALIDATED"), "see E8")
    rec("Attained / reference / required CII", "routing_engine/cii_calculator", "CII = CO2 g / (DWT nm); ref = a Cap^-c; req = (1-Z) ref",
        "published constant", "IMO MEPC.352/353/354(78), MEPC.338(76)", "single voyage (indicative)", "independent recomputation (E8)",
        next((c["status"] for c in results_by_id.get("E8", {}).get("checks", []) if c["check"].startswith("reference")), "NOT VALIDATED"), "see E8")
    cost = voyage_cost(100.0, 48.0, dict(v, fuel_type="hfo"))
    exp_cost = round(100.0 * config.FUEL_PRICE_USD_PER_T["hfo"] + 2.0 * v["daily_hire_usd"])
    s9 = add_check(exp, "voyage cost arithmetic", verdict(cost["total_usd"] == exp_cost), exp_cost, cost["total_usd"])
    rec("Voyage cost", "services/route_plan.voyage_cost", "fuel t x price + hours / 24 x daily hire", "engineering approximation",
        "indicative prices (config), not market quotes", "constant prices", "arithmetic check", s9, f"{cost['total_usd']} USD")
    rec("A* heuristic", "routing_engine/engine.heuristic_factor", "h = (1 - flow_w 0.4) x great-circle distance", "established formula",
        "Hart, Nilsson & Raphael (1968): admissible + consistent heuristic => optimal A*", "static costs",
        "exhaustive h vs h* and edge checks (E2)",
        "PASS" if results_by_id.get("E2", {}).get("status") == "PASS" else results_by_id.get("E2", {}).get("status", "NOT VALIDATED"), "see E2")
    exp["evidence"].append(write_csv("e0_formulas.csv", F))
    exp["formula_table"] = F
    exp["metrics"] = {"formulas": len(F), "by_classification": {k: sum(1 for f in F if f["classification"] == k) for k in KINDS},
                      "by_status": {s: sum(1 for f in F if f["status"] == s) for s in ("PASS", "FAIL", "NOT VALIDATED")}}
    add_check(exp, "self-designed scoring models validated externally", "NOT VALIDATED", "calibration data",
              f"{exp['metrics']['by_classification']['self-designed model']} self-designed models; no calibration data")
    exp["limitations"] = ["Passing a formula check proves the implementation matches the stated formula, not that the formula "
                          "describes real ships or storms (see E6 / E7 for what could be checked externally)."]
    exp["interpretation"] = f"{len(F)} formulas: " + ", ".join(f"{v} {k}" for k, v in exp["metrics"]["by_classification"].items()) + "."
    return finalize(exp)
