"""E7 fuel validation (route comparison + sensitivity) and E8 emissions validation (CO2 / indicative CII cross-check)."""
import json
import math
import os
import subprocess
import sys

import numpy as np

from .common import (BACKEND, FIXED_EPOCH, add_check, demo_mode, experiment, finalize, plt, savefig, verdict, write_csv)

FUEL_PAIRS = [("mumbai", "singapore"), ("chennai", "singapore"), ("mumbai", "colombo"), ("dubai", "mumbai"),
              ("salalah", "colombo"), ("colombo", "singapore")]
# MEPC.353(78) Table 1 (a, c) and MEPC.354(78) Table 1 (d1..d4), transcribed for three ship types (see provenance note)
IMO_REF_LINES = {"container": (1984.0, 0.489, (0.83, 0.94, 1.07, 1.19)),
                 "bulk": (4745.0, 0.622, (0.86, 0.94, 1.06, 1.18)),
                 "tanker": (5247.0, 0.610, (0.82, 0.93, 1.08, 1.28))}
IMO_Z_2023_2026 = {2023: 5.0, 2024: 7.0, 2025: 9.0, 2026: 11.0}     # MEPC.338(76), % below the 2019 reference
CF_MAP = {"hfo": "hfo", "lfo": "lfo", "mgo": "diesel_gas_oil", "lng": "lng", "lpg_propane": "lpg_propane",
          "lpg_butane": "lpg_butane", "ethane": "ethane", "methanol": "methanol", "ethanol": "ethanol"}

_ROUTE_EVALS = []        # shared with E8


def _slope(xs, ys):
    lx, ly = np.log(xs), np.log(ys)
    return float(np.polyfit(lx, ly, 1)[0])


def e7_fuel():
    from routing_engine.engine import forecast_node_weather, plan_route_variants
    from services.ports import PORTS
    from services.routing_service import analyze_route
    from services.vessel_profiles import resolve
    from services.voyage_model import me_fuel_tpd, segment_performance
    exp = experiment(
        "E7", "Fuel validation: route comparison and sensitivity", "simulation",
        objective="Compare shortest-distance, weather-aware and fuel-optimised routes under identical conditions and "
                  "verify the sensitivity of the fuel model to speed, draft, waves and currents.",
        hypothesis="Under identical (synthetic) conditions the fuel-optimised route never burns more than the shortest route "
                   "(+1 % tolerance); the fuel model follows its stated laws (ME power ~ v^3, ~ T^(2/3)) and responds "
                   "monotonically to waves and currents.",
        functions=["routing_engine.engine.plan_route_variants", "services.routing_service.analyze_route",
                   "services.voyage_model.segment_performance", "services.voyage_model.me_fuel_tpd"],
        formulas=["ME fuel/day = ME_ref (v/v_ref)^3 (T/T_design)^(2/3) [x m when slowed voluntarily]",
                  "STW = v (1 + (0.02 + 0.04 w) Hs^1.5)^(-1/3); SOG = STW + current along track",
                  "voyage fuel = sum (hours_i / 24) (ME_i + AUX)"],
        references=[{"name": "Admiralty-coefficient / cube-law approximation as used in the Third IMO GHG Study 2014 "
                             "(P = P_ref (T/T_ref)^0.66 (V/V_ref)^3)", "url": "https://www.imo.org/en/OurWork/Environment/Pages/Greenhouse-Gas-Studies-2014.aspx",
                     "version": "2014", "provenance": "formula family reference (engineering approximation); not a data benchmark"}],
        inputs={"pairs": [f"{a}->{b}" for a, b in FUEL_PAIRS], "vessel": "container", "speed_kn": 18.0, "draft_m": 14.5,
                "environment": "DEMO deterministic synthetic weather field (identical for every route)",
                "departure": "2026-12-01T00:00Z (fixed)"},
        controls=["same vessel, speed, draft, departure and environment for all three route types",
                  "no cyclones", "sensitivity: one factor varied at a time around 18 kn / 14.5 m / calm water"],
        methodology=("Shortest = 'fastest' profile without weather (pure distance cost); weather-aware = 'recommended' with "
                     "node weather; fuel-optimised = 'fuel_efficient' with node weather. All three analysed by the production "
                     "voyage model in the same synthetic environment. Sensitivity: log-log slopes and monotonicity."),
        acceptance=["fuel-optimised fuel <= shortest fuel x 1.01 in every pair",
                    "ME fuel vs speed log-log slope = 3.00 +- 0.01; ME fuel vs draft slope = 0.667 +- 0.01",
                    "fuel per nm increases with head-sea Hs, decreases with favourable current; head seas >= following seas",
                    "comparison with measured vessel performance data: NOT VALIDATED unless such data are available"])
    P = {p["id"]: p for p in PORTS}
    v = resolve("container")
    rows = []
    _ROUTE_EVALS.clear()
    with demo_mode(True):
        for a, b in FUEL_PAIRS:
            pa, pb = P[a], P[b]
            start, dest = (pa["lat"], pa["lng"]), (pb["lat"], pb["lng"])
            wx = forecast_node_weather(start[0], start[1], 18.0, FIXED_EPOCH, dest[0], dest[1])
            routes = {"shortest": plan_route_variants(*start, *dest, 18.0, None, None, profiles=["fastest"], vessel=v, draft_m=14.5)["fastest"],
                      "weather_aware": plan_route_variants(*start, *dest, 18.0, wx, None, profiles=["recommended"], vessel=v, draft_m=14.5)["recommended"],
                      "fuel_optimised": plan_route_variants(*start, *dest, 18.0, wx, None, profiles=["fuel_efficient"], vessel=v, draft_m=14.5)["fuel_efficient"]}
            for kind, route in routes.items():
                _, e, cii = analyze_route(route, vessel=v, speed_kn=18.0, draft=14.5, departure_epoch=FIXED_EPOCH, cyclones=[],
                                          start=start, dest=dest)
                rows.append({"pair": f"{a}->{b}", "route": kind, "distance_km": e["distance_km"], "eta_h": e["eta_hours"],
                             "fuel_t": e["fuel_tons"], "co2_t": e["co2_emissions_tons"], "weather_extra_fuel_t": e["weather_extra_fuel_tons"],
                             "calm_water_fuel_t": e["calm_water_fuel_tons"], "mean_sog_kn": e["mean_sog_kn"],
                             "data": "ESTIMATED (model, synthetic environment)"})
                _ROUTE_EVALS.append({"vessel": v, "entry": e, "cii": cii, "pair": f"{a}->{b}", "route": kind})
    exp["evidence"].append(write_csv("e7_fuel_routes.csv", rows))
    viol, deltas = [], []
    for a, b in FUEL_PAIRS:
        g = {r["route"]: r for r in rows if r["pair"] == f"{a}->{b}"}
        d = (g["fuel_optimised"]["fuel_t"] - g["shortest"]["fuel_t"]) / g["shortest"]["fuel_t"] * 100
        deltas.append(d)
        if g["fuel_optimised"]["fuel_t"] > g["shortest"]["fuel_t"] * 1.01:
            viol.append(f"{a}->{b} ({d:+.1f} %)")
    add_check(exp, "fuel-optimised <= shortest + 1 % (every pair)", verdict(not viol), "no violation",
              f"mean {np.mean(deltas):+.2f} %, range {min(deltas):+.2f} .. {max(deltas):+.2f} %" + (f"; violations: {', '.join(viol)}" if viol else ""))
    if viol:
        exp["findings"].append("The 'fuel_efficient' search profile is a weighted heuristic (distance x weather / current / wave "
                               "terms evaluated at node ETAs), not a fuel minimiser: in " + ", ".join(viol) +
                               " its route burns more than the shortest route when evaluated by the voyage model.")
    # ---- sensitivity (controlled, one factor at a time)
    sens = []
    speeds = np.arange(10.0, 24.01, 1.0)
    me = [me_fuel_tpd(v, s, 14.5) for s in speeds]
    per_nm = [(m + v["aux_fuel_tpd"]) / 24.0 / s for m, s in zip(me, speeds)]
    s_speed = _slope(speeds, me)
    s_speed_nm = _slope(speeds, per_nm)
    drafts = np.arange(v["min_draft_m"], v["design_draft_m"] + 0.01, 0.5)
    s_draft = _slope(drafts, [me_fuel_tpd(v, 18.0, t) for t in drafts])
    for s, m, f in zip(speeds, me, per_nm):
        sens.append({"factor": "speed_kn", "value": s, "me_tpd": m, "fuel_t_per_nm": f})
    for t in drafts:
        sens.append({"factor": "draft_m", "value": t, "me_tpd": me_fuel_tpd(v, 18.0, t)})
    calm = {"wave_height_m": None, "wave_direction_deg": None, "wind_speed_kt": None, "current_speed_kt": None,
            "current_direction_deg": None}
    hs_vals = np.arange(0.0, 6.01, 0.5)
    head, follow = [], []
    for hs in hs_vals:
        for lab, wdir, store in (("head", 0.0, head), ("following", 180.0, follow)):
            w = dict(calm, wave_height_m=hs, wave_direction_deg=wdir)
            sp = segment_performance(v, 18.0, 14.5, 0.0, w, w)
            f = (sp["me_tpd"] + sp["aux_tpd"]) / 24.0 / sp["sog_kn"]
            store.append(f)
            sens.append({"factor": f"wave_height_m_{lab}", "value": hs, "sog_kn": sp["sog_kn"], "fuel_t_per_nm": f,
                         "voluntary_reduction": sp["voluntary_reduction"]})
    cur_vals = np.arange(-2.0, 2.01, 0.5)
    cur = []
    for c in cur_vals:
        w = dict(calm, current_speed_kt=abs(c), current_direction_deg=0.0 if c >= 0 else 180.0)
        sp = segment_performance(v, 18.0, 14.5, 0.0, w, w)
        f = (sp["me_tpd"] + sp["aux_tpd"]) / 24.0 / sp["sog_kn"]
        cur.append(f)
        sens.append({"factor": "current_along_kn", "value": c, "sog_kn": sp["sog_kn"], "fuel_t_per_nm": f})
    exp["evidence"].append(write_csv("e7_fuel_sensitivity.csv", sens, sorted({k for r in sens for k in r})))
    mono = lambda xs: all(x <= y + 1e-12 for x, y in zip(xs, xs[1:]))
    add_check(exp, "ME fuel ~ v^3 (log-log slope)", verdict(abs(s_speed - 3) <= 0.01), "3.00 +- 0.01", f"{s_speed:.4f}")
    add_check(exp, "ME fuel ~ T^(2/3) (log-log slope)", verdict(abs(s_draft - 2 / 3) <= 0.01), "0.667 +- 0.01", f"{s_draft:.4f}")
    # waves: monotonic until the voluntary-reduction step (speed is cut at the vessel limit, which LOWERS fuel/nm)
    below = [f for f, hs in zip(head, hs_vals) if hs < v["hs_limit_m"]]
    add_check(exp, "fuel/nm rises with head-sea Hs (below the vessel limit)", verdict(mono(below)), "monotonic",
              f"{below[0]:.4f} -> {below[-1]:.4f} t/nm (Hs 0 -> {hs_vals[len(below) - 1]} m)")
    add_check(exp, "head seas cost at least as much as following seas", verdict(all(h >= f - 1e-12 for h, f in zip(head, follow))),
              "head >= following", f"at 4 m: head {head[8]:.4f} vs following {follow[8]:.4f} t/nm")
    add_check(exp, "fuel/nm falls with favourable current", verdict(mono(cur[::-1])), "monotonic decreasing",
              f"{cur[0]:.4f} (-2 kn) -> {cur[-1]:.4f} (+2 kn) t/nm")
    add_check(exp, "fuel model vs measured vessel performance (noon reports / sea trials)", "NOT VALIDATED",
              "measured consumption", "no published speed-consumption data for these representative vessels were available")
    exp["metrics"] = {"speed_slope_me": round(s_speed, 4), "speed_slope_fuel_per_nm": round(s_speed_nm, 4),
                      "draft_slope_me": round(s_draft, 4), "fuel_opt_vs_shortest_pct": [round(d, 2) for d in deltas],
                      "mean_fuel_opt_vs_shortest_pct": round(float(np.mean(deltas)), 2)}
    p = plt()
    fig, ax = p.subplots(2, 3, figsize=(13, 7))
    x = np.arange(len(FUEL_PAIRS))
    for k, (kind, col) in enumerate((("shortest", "#999999"), ("weather_aware", "#0072B2"), ("fuel_optimised", "#009E73"))):
        ax[0, 0].bar(x + (k - 1) * 0.27, [r["fuel_t"] for r in rows if r["route"] == kind], 0.27, label=kind, color=col)
    ax[0, 0].set_xticks(x, [f"{a}-{b}" for a, b in FUEL_PAIRS], rotation=45, ha="right", fontsize=7)
    ax[0, 0].set_ylabel("estimated fuel (t)")
    ax[0, 0].legend(fontsize=7)
    ax[0, 0].set_title("E7 Route types, identical synthetic conditions")
    ax[0, 1].loglog(speeds, me, "o-")
    ax[0, 1].set_xlabel("speed (kn)")
    ax[0, 1].set_ylabel("ME fuel (t/day)")
    ax[0, 1].set_title(f"Speed: slope {s_speed:.3f} (cube law)")
    ax[0, 2].plot(drafts, [me_fuel_tpd(v, 18.0, t) for t in drafts], "o-")
    ax[0, 2].set_xlabel("draft (m)")
    ax[0, 2].set_ylabel("ME fuel (t/day)")
    ax[0, 2].set_title(f"Draft: slope {s_draft:.3f} (2/3 law)")
    ax[1, 0].plot(hs_vals, head, "o-", label="head seas")
    ax[1, 0].plot(hs_vals, follow, "s--", label="following seas")
    ax[1, 0].axvline(v["hs_limit_m"], c="grey", ls=":", label="vessel Hs limit")
    ax[1, 0].set_xlabel("Hs (m)")
    ax[1, 0].set_ylabel("fuel (t/nm)")
    ax[1, 0].legend(fontsize=7)
    ax[1, 0].set_title("Waves")
    ax[1, 1].plot(cur_vals, cur, "o-")
    ax[1, 1].set_xlabel("current along track (kn)")
    ax[1, 1].set_ylabel("fuel (t/nm)")
    ax[1, 1].set_title("Currents")
    ax[1, 2].bar(x, deltas, color=["#D55E00" if d > 1 else "#009E73" for d in deltas])
    ax[1, 2].axhline(1, ls="--", c="grey")
    ax[1, 2].set_xticks(x, [f"{a}-{b}" for a, b in FUEL_PAIRS], rotation=45, ha="right", fontsize=7)
    ax[1, 2].set_ylabel("fuel-optimised vs shortest (%)")
    ax[1, 2].set_title("Estimated fuel difference (not measured)")
    exp["graphs"].append(savefig(fig, "e7_fuel.png"))
    exp["limitations"] = ["All fuel numbers are MODEL ESTIMATES in a synthetic environment; no real-world savings are claimed.",
                          "The cube law and the wave added-resistance model are uncalibrated engineering approximations.",
                          "The voluntary speed reduction step makes fuel/nm non-monotonic at the vessel's Hs limit (by design)."]
    exp["interpretation"] = (f"Estimated fuel of the fuel-optimised route vs the shortest route: mean {np.mean(deltas):+.2f} % "
                             "(estimated, synthetic environment).")
    return finalize(exp)


def e8_emissions(prov, refs):
    from routing_engine.cii_calculator import compute_voyage_cii_estimate, reference_cii, required_cii
    from routing_engine.imo_cii_constants import CARBON_FACTORS
    from services.vessel_profiles import resolve
    exp = experiment(
        "E8", "Emissions validation: CO2 and indicative CII cross-check", "external",
        objective="Independently recompute CO2 and the indicative voyage CII from IMO factors and compare with the backend.",
        hypothesis="Backend CO2 = fuel x Cf(IMO) and attained CII = CO2 / (capacity x distance) to rounding precision; "
                   "the CII reference line equals MEPC.353(78).",
        functions=["routing_engine.cii_calculator.compute_voyage_cii_estimate", "routing_engine.cii_calculator.reference_cii",
                   "routing_engine.imo_cii_constants.CARBON_FACTORS"],
        formulas=["CO2 [t] = fuel [t] x Cf", "attained CII = CO2 [g] / (capacity [DWT] x distance [nm])",
                  "CII_ref = a x capacity^-c; required = (1 - Z/100) CII_ref"],
        references=[{"name": "IMO MEPC.364(79) Cf table (transcribed)", "url": (prov["datasets"].get("imo_cf") or {}).get("source_url"),
                     "version": "MEPC.364(79)", "provenance": "docs/reference_data/imo_co2_conversion_factors.json (manually transcribed)"},
                    {"name": "IMO MEPC.353(78) / MEPC.354(78) / MEPC.338(76) (a, c, d-vectors, Z 2023-2026), transcribed",
                     "url": "https://www.imo.org/", "version": "2022", "provenance": "values typed into exp_fuel.py (transcribed)"}],
        inputs={"route_evaluations": "the 18 E7 route evaluations + 7 vessel classes on one 3,000 km voyage"},
        controls=["identical fuel and distance passed to the backend and to the independent calculation"],
        methodology="Compare every backend Cf with the IMO table; recompute CO2 and attained CII independently; compare the "
                    "reference and required CII lines; run the existing IMO worked-example test (tests/test_cii_proper.py).",
        acceptance=["every backend Cf equals the IMO value", "CO2 relative difference <= 0.1 %; attained CII relative difference "
                    "<= 0.5 % (backend rounds to 3 decimals)", "reference CII equals a x DWT^-c within 0.1 %",
                    "existing IMO worked-example test passes", "official ANNUAL CII rating: NOT VALIDATED (needs IMO DCS annual data)"])
    with open(refs.path_of(prov, "imo_cf"), encoding="utf-8") as f:
        imo = json.load(f)["factors"]
    bad = [k for k, ref in CF_MAP.items() if abs(CARBON_FACTORS[k]["cf"] - imo[ref]) > 1e-9]
    add_check(exp, "backend Cf equals IMO table", verdict(not bad), "all equal", f"{len(CF_MAP) - len(bad)}/{len(CF_MAP)} equal"
              + (f"; differ: {bad}" if bad else ""))
    rows = []
    evals = list(_ROUTE_EVALS)
    for st in ("container", "bulk", "tanker", "vlcc", "general_cargo", "lng_carrier", "lpg_carrier"):
        vv = resolve(st)
        fuel = 300.0                                            # fixed fuel (t) for the arithmetic cross-check
        evals.append({"vessel": vv, "entry": {"distance_km": 3000.0, "fuel_tons": round(fuel, 1)},
                      "cii": compute_voyage_cii_estimate(vv, 3000.0, round(fuel, 1), 2026), "pair": "synthetic 3000 km", "route": st})
    worst_co2 = worst_cii = 0.0
    for ev in evals:
        vv, e, cii = ev["vessel"], ev["entry"], ev["cii"]
        cf = imo[CF_MAP[vv.get("fuel_type", "hfo")]]
        co2 = e["fuel_tons"] * cf
        cap = cii.get("capacity_value")
        nm = e["distance_km"] / 1.852
        att = co2 * 1e6 / (cap * nm) if cap else None
        dco2 = abs(cii["co2_emissions_tons"] - co2) / co2
        dcii = abs(cii["attained_cii"] - att) / att if att else None
        worst_co2 = max(worst_co2, dco2)
        worst_cii = max(worst_cii, dcii or 0)
        rows.append({"case": f"{ev['pair']} / {ev['route']}", "ship_type": vv["ship_type"], "fuel_type": vv.get("fuel_type"),
                     "fuel_t": e["fuel_tons"], "cf_imo": cf, "co2_independent_t": co2, "co2_backend_t": cii["co2_emissions_tons"],
                     "co2_rel_diff": dco2, "attained_independent": att, "attained_backend": cii["attained_cii"],
                     "cii_rel_diff": dcii, "capacity": cap, "grade_indicative": cii.get("grade")})
    exp["evidence"].append(write_csv("e8_emissions.csv", rows))
    add_check(exp, "CO2 = fuel x Cf (independent)", verdict(worst_co2 <= 0.001), "<= 0.1 %", f"max {worst_co2 * 100:.4f} % over {len(rows)} cases")
    add_check(exp, "attained CII = CO2 / (capacity x nm) (independent)", verdict(worst_cii <= 0.005), "<= 0.5 %",
              f"max {worst_cii * 100:.4f} %")
    ref_rows, worst_ref = [], 0.0
    for t, (a, c, dd) in IMO_REF_LINES.items():
        cap = resolve(t)["dwt"]
        mine = a * cap ** (-c)
        prod = reference_cii(t, cap)
        prodv = prod["cii_ref"]
        req = required_cii(t, cap, 2026)
        reqv = req["required"]
        worst_ref = max(worst_ref, abs(prodv - mine) / mine, abs(reqv - (1 - IMO_Z_2023_2026[2026] / 100) * mine) / mine)
        ref_rows.append({"type": t, "dwt": cap, "ref_independent": mine, "ref_backend": prodv,
                         "required_2026_independent": (1 - 0.11) * mine, "required_2026_backend": reqv})
    exp["evidence"].append(write_csv("e8_cii_reference_lines.csv", ref_rows))
    add_check(exp, "reference / required CII lines = MEPC.353(78) & Z(2026) = 11 %", verdict(worst_ref <= 0.001), "<= 0.1 %",
              f"max {worst_ref * 100:.4f} %")
    r = subprocess.run([sys.executable, "tests/test_cii_proper.py"], cwd=BACKEND, capture_output=True, text=True, timeout=300)
    last = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
    add_check(exp, "existing IMO worked-example test (tests/test_cii_proper.py)", verdict(r.returncode == 0), "exit 0", last)
    add_check(exp, "official annual CII rating", "NOT VALIDATED", "IMO DCS annual data", "VARUNA computes an indicative single-voyage "
              "figure only (no port / idle time, no G5 correction factors)")
    exp["metrics"] = {"cases": len(rows), "max_co2_rel_diff": worst_co2, "max_cii_rel_diff": worst_cii,
                      "max_reference_line_rel_diff": worst_ref}
    p = plt()
    fig, ax = p.subplots(figsize=(5, 4))
    ax.scatter([r["co2_independent_t"] for r in rows], [r["co2_backend_t"] for r in rows], c="#0072B2", s=14)
    mx = max(r["co2_independent_t"] for r in rows)
    ax.plot([0, mx], [0, mx], "k--", lw=0.8)
    ax.set_xlabel("independent CO2 = fuel x Cf (t)")
    ax.set_ylabel("backend CO2 (t)")
    ax.set_title("E8 CO2 cross-check")
    exp["graphs"].append(savefig(fig, "e8_emissions.png"))
    exp["limitations"] = ["Cf and CII constants are transcribed by the validation author, not downloaded from IMO.",
                          "Tank-to-wake CO2 only (no methane slip, no well-to-wake).",
                          "The voyage figure is indicative; the regulatory CII is an annual DCS-based rating."]
    exp["interpretation"] = "Emission arithmetic and constants agree with the IMO factors to rounding precision."
    return finalize(exp)
