"""
VARUNA validation suite - the single entry point.

    python Backend/scripts/validate_scenarios.py                  (from the repository root)
    options: --refresh-references  re-download the independent reference datasets
             --skip-live           skip the live-provider experiments (E11, E12)
             --only E1,E2          run a subset (reports are still regenerated)

Experiments (validation_suite/*): E0 formulas, E1 route accuracy (MARNET), E2 A* vs Dijkstra, E3 geography
(Natural Earth 1:10m), E4 depth / UKC, E5 historical cyclones (IBTrACS), E6 weather vs METAR observations,
E7 fuel, E8 emissions, E9 reliability (existing suites), E10 scalability, E11 live scenario matrix and
E12 controlled-cyclone baseline (the two experiments this script originally contained, unchanged in logic).

Writes docs/VALIDATION_REPORT.md / .pdf, docs/validation_results.json, docs/FORMULA_VALIDATION.md,
docs/SPARC_VIVA.md, a regenerated section of docs/API_AUDIT.md, docs/evidence/validation/*.csv,
docs/evidence/graphs/*.png and docs/reference_data/*. Previous outputs are archived to docs/archive/ first.
Validation-only code: production modules are called, never modified (fixtures are restored after use).
Controlled cyclones (E12) need DEMO_CYCLONE_MODE, which this script enables for itself; they are labelled.
"""
import argparse
import json
import os
import platform
import random
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DEMO_CYCLONE_MODE", "true")
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from routes.schemas import RouteRequest
from services import config
from services import cyclone_service as C
from services.ports import PORTS
from services.routing_service import InputError, analyze_route, calculate_route
from services.vessel_profiles import PROFILES, resolve
from services.voyage_monitor import monitor_voyage
from services.weather_service import get_weather_status
from routing_engine.engine import plan_route_variants
from routing_engine.land_mask import validate_route_land_safety

DOCS = os.path.join(os.path.dirname(BACKEND), "docs")
P = {p["id"]: p for p in PORTS}
ROUTES = [("Chennai", "Singapore", "chennai", "singapore"), ("Mumbai", "Singapore", "mumbai", "singapore"),
          ("Mumbai", "Colombo", "mumbai", "colombo"), ("Singapore", "Colombo", "singapore", "colombo")]
NOW = datetime.now(timezone.utc)
RESULTS = {"generated_at_utc": NOW.isoformat(), "runs": [], "checks": [], "baseline": [], "errors": []}


def check(name, ok, detail=""):
    RESULTS["checks"].append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return ok


def req(a, b, **kw):
    pa, pb = P[a], P[b]
    base = dict(start_lat=pa["lat"], start_lon=pa["lng"], destination_lat=pb["lat"], destination_lon=pb["lng"])
    base.update(kw)
    return RouteRequest(**base)


def summarize_run(label, route_name, kw, res, secs):
    rec = res["priority_metrics"]["recommended"]
    a = res["route_analyses"]["recommended"]
    cov = res["data_status"]["route_weather_coverage"]
    row = {
        "route": route_name, "case": label, "inputs": {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in kw.items()},
        "land_crossings_all_labels": sum(len(validate_route_land_safety(res[k])[1]) for k in
                                         ("recommended_route", "safest_route", "fastest_route", "fuel_efficient_route")),
        "distance_km": rec["distance_km"], "eta_hours": rec["eta_hours"], "fuel_t": rec["fuel_tons"],
        "cost_usd": rec["cost_usd"], "co2_t": rec["co2_emissions_tons"], "safety_score": rec["safety_score"],
        "route_risk": rec["route_risk_score"], "mean_sog_kn": rec["mean_sog_kn"],
        "weather_effect_h": rec["weather_effect_hours"], "weather_effect_fuel_t": rec["weather_extra_fuel_tons"],
        "draft_status": rec["draft_status"], "draft_verified_fraction": a["draft_check"]["verified_fraction"],
        "port_depth_exceeded": [c["port"] for c in a["draft_check"]["port_depth_checks"] if c["exceeds"]],
        "cii_attained": res["cii_details"].get("attained_cii"), "cii_required": res["cii_details"].get("required_cii"),
        "cii_band": res["cii_details"].get("grade"), "cii_note": res["cii_details"].get("label"),
        "weather_mode": res["data_status"]["weather"], "cyclone_mode": res["data_status"]["cyclones"],
        "weather_coverage": cov["coverage_fraction"], "beyond_horizon_points": cov["beyond_horizon_points"],
        "weather_sources": cov["by_source"], "marine_horizon_end_utc": cov["marine_horizon_end_utc"],
        "distinct_candidates": len(res["candidate_routes"]),
        "labels_sharing_recommended_track": rec["same_track_as"],
        "live_cyclones": sum(1 for c in res["cyclones"] if c["source"] != "controlled"),
        "recommended_generated_by": rec["generated_by"],
        "compute_s": round(secs, 1), "eta_forecast_mismatch_h": rec["eta_forecast_mismatch_h"],
        "_track": [(round(p["lat"], 3), round(p["lon"], 3)) for p in res["recommended_route"]],
    }
    RESULTS["runs"].append(row)
    return row


def run(route_name, a, b, label, **kw):
    t = time.time()
    try:
        res = calculate_route(req(a, b, **kw))
    except InputError as e:
        RESULTS["runs"].append({"route": route_name, "case": label, "inputs": kw, "rejected": str(e)})
        return None, None
    row = summarize_run(label, route_name, kw, res, time.time() - t)
    print(f"  {label:<34} {row['distance_km']:>7.0f} km {row['eta_hours']:>6.1f} h {row['fuel_t']:>6.0f} t "
          f"risk {row['route_risk']:>5} draft {row['draft_status']:<15} CII {row['cii_attained']} ({row['cii_band']}) "
          f"wx {row['weather_mode']} cov {row['weather_coverage']} [{row['compute_s']} s]")
    return res, row


def same_track(r1, r2):
    return r1["_track"] == r2["_track"]


def matrix():
    C.clear_controlled()
    for o, d, a, b in ROUTES:
        name = f"{o} -> {d}"
        print(f"\n=== {name}")
        rows = {}
        for st, v in PROFILES.items():
            _, rows[st] = run(name, a, b, f"{st} @ service speed, design draft", ship_type=st,
                              speed=v["service_speed_kn"], draft=v["design_draft_m"])
        _, s12 = run(name, a, b, "container 12 kn", ship_type="container", speed=12.0, draft=14.5)
        _, s24 = run(name, a, b, "container 24 kn", ship_type="container", speed=24.0, draft=14.5)
        _, d10 = run(name, a, b, "container draft 10 m", ship_type="container", speed=18.0, draft=10.0)
        _, v12 = run(name, a, b, "vlcc draft 12 m (ballast)", ship_type="vlcc", speed=13.0, draft=12.0)
        _, t3 = run(name, a, b, "container depart +3 d", ship_type="container", speed=18.0, draft=14.5,
                    departure_time=NOW + timedelta(days=3))
        _, t7 = run(name, a, b, "container depart +7 d", ship_type="container", speed=18.0, draft=14.5,
                    departure_time=NOW + timedelta(days=7))
        c18 = rows["container"]
        # --- directional checks
        check(f"{name}: zero land crossings (all labels, all runs)",
              all(r.get("land_crossings_all_labels", 0) == 0 for r in RESULTS["runs"] if r["route"] == name and "rejected" not in r))
        if same_track(s12, c18) and same_track(s24, c18):
            check(f"{name}: speed 12->18->24 kn lowers ETA", s12["eta_hours"] > c18["eta_hours"] > s24["eta_hours"],
                  f"({s12['eta_hours']} / {c18['eta_hours']} / {s24['eta_hours']} h)")
            check(f"{name}: speed 12->18->24 kn raises voyage fuel", s12["fuel_t"] < c18["fuel_t"] < s24["fuel_t"],
                  f"({s12['fuel_t']} / {c18['fuel_t']} / {s24['fuel_t']} t)")
        else:
            check(f"{name}: speed change re-planned the track (ETA still ordered)", s12["eta_hours"] > s24["eta_hours"])
        if same_track(d10, c18):
            check(f"{name}: draft 10 -> 14.5 m raises fuel (same track)", d10["fuel_t"] < c18["fuel_t"],
                  f"({d10['fuel_t']} / {c18['fuel_t']} t)")
        check(f"{name}: ship type changes fuel and CO2",
              len({rows[s]['fuel_t'] for s in rows}) == len(rows) and len({rows[s]['co2_t'] for s in rows}) == len(rows))
        check(f"{name}: CII uses each type's own reference line",
              len({rows[s]["cii_required"] for s in rows if rows[s]["cii_required"]}) >= 5)
        check(f"{name}: departure shift changes forecast-at-ETA conditions",
              (t3["weather_effect_fuel_t"], t7["weather_effect_fuel_t"]) != (c18["weather_effect_fuel_t"],) * 2,
              f"(weather fuel effect now/+3d/+7d: {c18['weather_effect_fuel_t']} / {t3['weather_effect_fuel_t']} / {t7['weather_effect_fuel_t']} t; "
              f"beyond-horizon points: {c18['beyond_horizon_points']} / {t3['beyond_horizon_points']} / {t7['beyond_horizon_points']})")
        check(f"{name}: >= 2 distinct candidate tracks", c18["distinct_candidates"] >= 2, f"({c18['distinct_candidates']})")
        changed = [s for s in rows if not same_track(rows[s], c18)]
        RESULTS["checks"].append({"check": f"{name}: ship types whose recommended track differs from the container's",
                                  "result": "INFO", "detail": ", ".join(changed) or "none (constraints not binding)"})
        print(f"  [INFO] track differs from container for: {', '.join(changed) or 'none'}")
        # --- invalid inputs are rejected, not clamped
        bad1 = run(name, a, b, "INVALID bulk @ 18 kn", ship_type="bulk", speed=18.0, draft=14.0)[0]
        bad2 = run(name, a, b, "INVALID container draft 16 m", ship_type="container", speed=18.0, draft=16.0)[0]
        check(f"{name}: impossible speed / draft rejected (HTTP 422)", bad1 is None and bad2 is None)


def baseline():
    """Varuna (weather/cyclone-aware) vs a static shortest corridor route, same scenario, same analysis."""
    print("\n=== Baseline comparison (controlled cyclones)")
    v = resolve("container")
    for o, d, a, b in ROUTES:
        pa, pb = P[a], P[b]
        start, dest = (pa["lat"], pa["lng"]), (pb["lat"], pb["lng"])
        static = plan_route_variants(*start, *dest, 18.0, None, None, profiles=["fastest"])["fastest"]   # no weather, no cyclones
        dep = time.time()
        C.clear_controlled()
        static_plan = analyze_route(static, vessel=v, speed_kn=18.0, draft=14.5, departure_epoch=dep, cyclones=[],
                                    start=start, dest=dest)[0]["plan"]["waypoints"]
        for preset in ("none", "mild", "severe"):
            C.clear_controlled()
            if preset != "none":
                C.add_controlled(name=f"BASELINE-{preset}", route=static_plan, fraction=0.5, preset=preset)
            cyc = C.get_active_cyclones()
            t = time.time()
            res = calculate_route(RouteRequest(start_lat=start[0], start_lon=start[1], destination_lat=dest[0],
                                               destination_lon=dest[1], speed=18.0, draft=14.5, ship_type="container",
                                               departure_time=datetime.fromtimestamp(dep, timezone.utc)))
            plan_s = time.time() - t
            vr = res["priority_metrics"]["recommended"]
            _, be, _ = analyze_route(static, vessel=v, speed_kn=18.0, draft=14.5, departure_epoch=dep, cyclones=cyc,
                                     start=start, dest=dest)
            row = {"route": f"{o} -> {d}", "scenario": preset,
                   "static": {k: be[k] for k in ("distance_km", "eta_hours", "fuel_tons", "safety_score", "max_cyclone_risk",
                                                 "hazard_exposure_risk_hours", "gale_exposure_hours")},
                   "varuna": {k: vr[k] for k in ("distance_km", "eta_hours", "fuel_tons", "safety_score", "max_cyclone_risk",
                                                 "hazard_exposure_risk_hours", "gale_exposure_hours")},
                   "planning_time_s": round(plan_s, 1)}
            # dynamic rerouting response on the static track (vessel at waypoint 2)
            if preset != "none":
                t = time.time()
                m = monitor_voyage(static, 2, dep, 18.0, 14.5, "container", "recommended", dest, d)
                row["reroute"] = {"action": m["decision"]["action"], "response_s": round(time.time() - t, 1),
                                  "after": (m.get("new_voyage") or {}).get("comparison")}
            RESULTS["baseline"].append(row)
            s, w = row["static"], row["varuna"]
            print(f"  {row['route']:<22} {preset:<6} static risk {s['max_cyclone_risk']:>5} exp {s['hazard_exposure_risk_hours']:>5} "
                  f"gale {s['gale_exposure_hours']:>5} h | varuna risk {w['max_cyclone_risk']:>5} exp {w['hazard_exposure_risk_hours']:>5} "
                  f"gale {w['gale_exposure_hours']:>5} h | +{w['distance_km'] - s['distance_km']:.0f} km "
                  f"{w['eta_hours'] - s['eta_hours']:+.1f} h {w['fuel_tons'] - s['fuel_tons']:+.0f} t"
                  + (f" | reroute {row['reroute']['action']} in {row['reroute']['response_s']} s" if "reroute" in row else ""))
            if preset == "severe":
                check(f"{row['route']}: severe cyclone - Varuna max risk below severe threshold, static at/above it",
                      w["max_cyclone_risk"] < config.REROUTE_SEVERE_RISK <= s["max_cyclone_risk"],
                      f"(static {s['max_cyclone_risk']}, varuna {w['max_cyclone_risk']})")
            if preset == "none":
                check(f"{row['route']}: no cyclone - no unnecessary detour (<= 5% longer than static)",
                      w["distance_km"] <= 1.05 * s["distance_km"], f"({w['distance_km']} vs {s['distance_km']} km)")
    C.clear_controlled()


def _legacy_records(t_matrix, t_base, n_matrix_checks, skipped=False):
    """E11 / E12: the original matrix and baseline experiments as experiment records."""
    from validation_suite.common import add_check, experiment, finalize, write_csv
    e11 = experiment(
        "E11", "Live scenario matrix: directional consistency with live data", "internal",
        objective="Check that live-data results respond to speed, draft, ship type and departure time in the directions the "
                  "model defines, that invalid inputs are rejected and that no label crosses land.",
        hypothesis="All directional checks hold on four reference voyages with live Open-Meteo / GDACS data.",
        functions=["services.routing_service.calculate_route (end to end, live providers)"],
        formulas=["directional assertions, e.g. ETA(12 kn) > ETA(18 kn) > ETA(24 kn) on the same track"],
        references=[{"name": "live Open-Meteo + GDACS at run time", "url": "see docs/API_AUDIT.md section 7",
                     "version": NOW.isoformat(), "provenance": "live, not frozen"}],
        inputs={"routes": [f"{o}->{d}" for o, d, _, _ in ROUTES], "cases_per_route": 16},
        controls=["same route set and cases as the 2026-10-11 run (historical results archived)"],
        methodology="The original scenario matrix of this script, unchanged.",
        acceptance=["every directional check PASS", "zero land crossings", "invalid speed / draft rejected"])
    e12 = experiment(
        "E12", "Controlled-cyclone baseline: static route vs VARUNA", "simulation",
        objective="Compare a static shortest route with VARUNA's cyclone-aware route under controlled synthetic cyclones.",
        hypothesis="With a severe controlled cyclone VARUNA keeps max risk below the severe threshold while the static route "
                   "does not; without a cyclone VARUNA adds no detour > 5 %.",
        functions=["services.routing_service.calculate_route", "services.voyage_monitor.monitor_voyage",
                   "services.cyclone_service.add_controlled"],
        formulas=["max cyclone risk vs REROUTE_SEVERE_RISK (60)", "distance ratio <= 1.05 without a cyclone"],
        references=[{"name": "controlled (synthetic) cyclones", "url": "-", "version": "presets none / mild / severe",
                     "provenance": "synthetic scenario, labelled 'controlled'"}],
        inputs={"routes": [f"{o}->{d}" for o, d, _, _ in ROUTES], "scenarios": ["none", "mild", "severe"]},
        controls=["same scenario for both routes", "live weather"], methodology="The original baseline experiment, unchanged.",
        acceptance=["severe: VARUNA max risk < 60 <= static max risk", "none: VARUNA distance <= 1.05 x static"])
    if skipped:
        for e in (e11, e12):
            add_check(e, "live experiment", "NOT VALIDATED", "run", "skipped (--skip-live)")
            finalize(e)
        return e11, e12
    for i, c in enumerate(RESULTS["checks"]):
        if c["result"] in ("PASS", "FAIL"):
            add_check(e11 if i < n_matrix_checks else e12, c["check"], c["result"], "assertion holds", c["detail"] or c["result"])
    runs = [{k: v for k, v in r.items() if k != "_track" and not isinstance(v, (dict, list))} for r in RESULTS["runs"]]
    if runs:
        e11["evidence"].append(write_csv("e11_live_matrix.csv", runs, sorted({k for r in runs for k in r})))
    base = [dict(route=b["route"], scenario=b["scenario"], **{f"static_{k}": v for k, v in b["static"].items()},
                 **{f"varuna_{k}": v for k, v in b["varuna"].items()}, planning_time_s=b["planning_time_s"],
                 reroute_action=(b.get("reroute") or {}).get("action")) for b in RESULTS["baseline"]]
    if base:
        e12["evidence"].append(write_csv("e12_controlled_baseline.csv", base, sorted({k for r in base for k in r})))
    e11["metrics"] = {"runs": len(runs), "rejected_runs": sum(1 for r in RESULTS["runs"] if "rejected" in r),
                      "weather_mode_end": get_weather_status()["mode"], "errors": len(RESULTS["errors"])}
    e12["metrics"] = {"scenarios": len(base)}
    e11["runtime_s"], e12["runtime_s"] = round(t_matrix, 1), round(t_base, 1)
    for e in (e11, e12):
        if RESULTS["errors"]:
            e["error"] = "; ".join(RESULTS["errors"])[:400]
        e["limitations"] = ["Live data: results depend on the forecast and cyclone situation at run time (not bit-reproducible).",
                            "Directional checks validate internal consistency, not accuracy."]
        if not e["checks"]:
            add_check(e, "experiment produced checks", "NOT VALIDATED", ">= 1 check", "none (see errors)")
        finalize(e)
    e11["interpretation"] = f"{sum(1 for c in e11['checks'] if c['status'] == 'PASS')}/{len(e11['checks'])} directional checks passed."
    e12["interpretation"] = f"{sum(1 for c in e12['checks'] if c['status'] == 'PASS')}/{len(e12['checks'])} baseline checks passed."
    return e11, e12


def _environment():
    import importlib
    vers = {}
    for m in ("fastapi", "pydantic", "numpy", "scipy", "shapely", "matplotlib", "requests", "networkx"):
        try:
            vers[m] = importlib.import_module(m).__version__
        except Exception:
            vers[m] = "missing"
    try:
        git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=os.path.dirname(BACKEND), capture_output=True,
                             text=True).stdout.strip() or "no commits (working tree state)"
    except OSError:
        git = "git unavailable"
    return {"python": sys.version.split()[0], "platform": platform.platform(), "packages": vers, "git": git}


def main(argv=None):
    ap = argparse.ArgumentParser(description="VARUNA validation suite")
    ap.add_argument("--refresh-references", action="store_true")
    ap.add_argument("--skip-live", action="store_true")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    import numpy as np
    from validation_suite import references as REFS
    from validation_suite import report as REP
    from validation_suite.common import FIXED_DEPARTURE, SEED, add_check, experiment, finalize
    from validation_suite import exp_cyclones, exp_depth, exp_formulas, exp_fuel, exp_routing, exp_system, exp_weather
    random.seed(SEED)
    np.random.seed(SEED)
    t_all = time.time()
    archived = REP.archive_previous()
    print(f"Archived previous validation outputs: {archived}")
    prov, ref_status = REFS.fetch_all(a.refresh_references)
    print("Reference datasets:", json.dumps(ref_status, indent=1))
    only = {x.strip().upper() for x in a.only.split(",") if x.strip()}
    by_id = {}
    steps = [("E1", lambda: exp_routing.e1_route_accuracy(prov, REFS)), ("E2", exp_routing.e2_algorithm),
             ("E3", lambda: exp_routing.e3_geography(prov, REFS)), ("E4", lambda: exp_depth.e4_depth(prov, REFS)),
             ("E5", lambda: exp_cyclones.e5_cyclones(prov, REFS)), ("E6", lambda: exp_weather.e6_weather(prov, REFS)),
             ("E7", exp_fuel.e7_fuel), ("E8", lambda: exp_fuel.e8_emissions(prov, REFS)), ("E9", exp_system.e9_reliability),
             ("E10", exp_system.e10_scalability), ("E0", lambda: exp_formulas.e0_formulas(by_id))]
    script_errors = []
    for eid, fn in steps:
        if only and eid not in only:
            continue
        print(f"\n=== {eid}")
        t = time.time()
        try:
            e = fn()
        except Exception as ex:
            traceback.print_exc()
            e = experiment(eid, f"{eid} (crashed)", "internal", objective="-", hypothesis="-", functions=[], formulas=[],
                           references=[], inputs={}, controls=[], methodology="-", acceptance=["experiment completes"])
            add_check(e, "experiment executed", "NOT VALIDATED", "completes", f"script error: {type(ex).__name__}: {ex}")
            e["error"] = f"{type(ex).__name__}: {ex}"
            finalize(e)
            script_errors.append(eid)
        e["runtime_s"] = round(time.time() - t, 1)
        by_id[eid] = e
        print(f"--- {eid} {e['status']} ({e['runtime_s']} s)")
    if not only or {"E11", "E12"} & only:
        if a.skip_live:
            e11, e12 = _legacy_records(0, 0, 0, skipped=True)
        else:
            print("\n=== E11 live scenario matrix")
            t = time.time()
            try:
                matrix()
            except Exception as ex:
                RESULTS["errors"].append(f"matrix: {ex}")
                traceback.print_exc()
            t_m, n_m = time.time() - t, len(RESULTS["checks"])
            print("\n=== E12 controlled-cyclone baseline")
            t = time.time()
            try:
                baseline()
            except Exception as ex:
                RESULTS["errors"].append(f"baseline: {ex}")
                traceback.print_exc()
            e11, e12 = _legacy_records(t_m, time.time() - t, n_m)
        by_id["E11"], by_id["E12"] = e11, e12
    exps = sorted(by_id.values(), key=lambda e: int(e["id"][1:]))
    findings = [{"experiment": e["id"], "text": f} for e in exps for f in e["findings"]]
    checks = [c for e in exps for c in e["checks"]]
    args_txt = " ".join(argv if argv is not None else sys.argv[1:])
    R = {"schema_version": 2, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
         "command": "python Backend/scripts/validate_scenarios.py" + (" " + args_txt if args_txt else ""),
         "classification": "Maritime decision-support prototype - not a certified navigation system",
         "environment": _environment(), "seed": SEED, "fixed_departure": FIXED_DEPARTURE.isoformat(),
         "reference_status": ref_status, "provenance": prov, "archived_previous": archived,
         "summary": {s: sum(1 for e in exps if e["status"] == s) for s in ("PASS", "FAIL", "NOT VALIDATED")} |
                    {"checks_total": len(checks), "checks_pass": sum(1 for c in checks if c["status"] == "PASS"),
                     "checks_fail": sum(1 for c in checks if c["status"] == "FAIL"),
                     "checks_nv": sum(1 for c in checks if c["status"] == "NOT VALIDATED")},
         "experiments": exps, "findings": findings, "script_errors": script_errors,
         "legacy_matrix_runs": [{k: v for k, v in r.items() if k != "_track"} for r in RESULTS["runs"]],
         "legacy_baseline": RESULTS["baseline"]}
    print("\n=== provider / dataset verification")
    R["providers"], R["bundled"] = REFS.verify_providers(), REFS.verify_bundled()
    R["runtime_s"] = round(time.time() - t_all, 1)
    md = REP.write_report(R)
    REP.write_formulas(R)
    REP.write_viva(R)
    REP.update_api_audit(R)
    old_pdf = os.path.join(DOCS, "VALIDATION_REPORT.pdf")
    if os.path.isfile(old_pdf):
        os.remove(old_pdf)                  # archived above; never leave a stale PDF behind
    R["pdf"] = dict(zip(("path", "status"), REP.write_pdf(md)))
    REP.write_json_results(R)
    print(f"\nExperiments: {R['summary']['PASS']} PASS, {R['summary']['FAIL']} FAIL, {R['summary']['NOT VALIDATED']} NOT VALIDATED; "
          f"checks {R['summary']['checks_pass']}/{R['summary']['checks_total']} pass; runtime {R['runtime_s']} s")
    print(f"Reports: docs/VALIDATION_REPORT.md, docs/VALIDATION_REPORT.pdf ({R['pdf']['status']}), docs/validation_results.json, "
          "docs/FORMULA_VALIDATION.md, docs/SPARC_VIVA.md, docs/API_AUDIT.md (section 7)")
    return 2 if script_errors else 0


if __name__ == "__main__":
    sys.exit(main())
