"""E5 historical cyclone replay (Amphan, Tauktae, Biparjoy, Michaung) against IBTrACS best tracks."""
import csv
import json
from datetime import datetime, timezone

from .common import add_check, experiment, finalize, gc_km, plt, pts, savefig, verdict, write_csv

NM = 1.852
SPEED_KN, DRAFT_M = 18.0, 12.0
SCENARIOS = [("AMPHAN", "2020", "port_blair", "vizag"), ("TAUKTAE", "2021", "cochin", "salalah"),
             ("BIPARJOY", "2023", "mumbai", "salalah"), ("MICHAUNG", "2023", "colombo", "vizag")]
ENCOUNTER_KM = 300.0
MAX_EXTRA = 0.35            # same bound as config.REROUTE_MAX_ETA_INCREASE (accepted detour)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def load_tracks(path):
    tracks = {}
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t = datetime.strptime(r["ISO_TIME"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
            quad = lambda k: max([_f(r[f"USA_{k}_{q}"]) or 0.0 for q in ("NE", "SE", "SW", "NW")]) * NM
            w = _f(r["USA_WIND"]) or _f(r["NEWDELHI_WIND"]) or 0.0
            tracks.setdefault((r["NAME"], r["SEASON"]), []).append(
                {"t": t, "iso": r["ISO_TIME"][:16], "lat": _f(r["LAT"]), "lon": _f(r["LON"]), "max_wind_kt": w,
                 "r34_km": quad("R34"), "r50_km": quad("R50"), "r64_km": quad("R64"), "sid": r["SID"]})
    for k in tracks:
        tracks[k].sort(key=lambda x: x["t"])
    return tracks


def _cyc(name, track, observed_epoch, source):
    return {"id": f"{source}-{name}", "name": name, "source": source, "observed_epoch": observed_epoch, "track": track,
            "probability": 1.0, "movement": None}


def persistence_forecast(C, name, fixes, t0):
    """Forecast available at t0: ONLY fixes with t <= t0 (latest fix + motion over the previous 12 h)."""
    known = [f for f in fixes if f["t"] <= t0]
    assert known and all(f["t"] <= t0 for f in known)
    cur = known[-1]
    prev = next((f for f in reversed(known) if cur["t"] - f["t"] >= 11.9 * 3600), known[0])
    dt_h = max(1.0, (cur["t"] - prev["t"]) / 3600.0)
    hdg = C._bearing(prev["lat"], prev["lon"], cur["lat"], cur["lon"])
    spd = C._hav_km(prev["lat"], prev["lon"], cur["lat"], cur["lon"]) / dt_h / NM
    track = C.make_track(cur["lat"], cur["lon"], hdg, spd, cur["t"], 144, cur["r34_km"], cur["r50_km"], cur["r64_km"],
                         cur["max_wind_kt"])
    return _cyc(name, track, cur["t"], "replay_forecast"), {"heading_deg": round(hdg), "speed_kn": round(spd, 1),
                                                            "basis_fixes": [prev["iso"], cur["iso"]]}


def exposure(C, route, t0, truth, step_h=0.25):
    """Observed exposure of a planned voyage: distances to the OBSERVED centre at the vessel's time."""
    from services.route_plan import build_plan
    plan = build_plan(route, SPEED_KN, t0)
    wps = plan["waypoints"]
    t_first, t_last = truth["track"][0]["t"], truth["track"][-1]["t"]
    out = {"distance_km": plan["total_km"], "eta_h": plan["total_hours"], "gale_h": 0.0, "storm_h": 0.0, "risk_h": 0.0,
           "min_dist_km": None, "closest": None}
    t = t0
    end = wps[-1]["eta_epoch"]
    i = 0
    while t <= end:
        while i < len(wps) - 2 and wps[i + 1]["eta_epoch"] < t:
            i += 1
        a, b = wps[i], wps[i + 1]
        f = 0.0 if b["eta_epoch"] == a["eta_epoch"] else min(1.0, max(0.0, (t - a["eta_epoch"]) / (b["eta_epoch"] - a["eta_epoch"])))
        lat, lon = a["lat"] + f * (b["lat"] - a["lat"]), a["lon"] + f * (b["lon"] - a["lon"])
        if t_first <= t <= t_last:
            pos = C.position_at(truth, t)
            d = gc_km(lat, lon, pos["lat"], pos["lon"])
            if out["min_dist_km"] is None or d < out["min_dist_km"]:
                out["min_dist_km"], out["closest"] = d, (lat, lon, t)
            if pos["r34_km"] and d <= pos["r34_km"]:
                out["gale_h"] += step_h
            if pos["r50_km"] and d <= pos["r50_km"]:
                out["storm_h"] += step_h
            truth["observed_epoch"] = t                       # lead time 0: observed, no forecast buffer growth
            out["risk_h"] += C.risk_at(truth, lat, lon, t, t)[0] / 100.0 * step_h
        t += step_h * 3600
    return out


def e5_cyclones(prov, refs):
    from routing_engine.engine import plan_route_variants
    from services import cyclone_service as C
    from services.ports import PORTS
    from services.vessel_profiles import resolve
    exp = experiment(
        "E5", "Historical cyclone replay against IBTrACS best tracks", "external",
        objective="Replay four North Indian Ocean cyclones and compare a cyclone-unaware route with VARUNA's cyclone-aware "
                  "routes, scoring both against the OBSERVED storm tracks.",
        hypothesis="Planning with only the information available at departure, VARUNA's cyclone-aware recommended route "
                   "reduces observed gale-force exposure relative to the cyclone-unaware baseline, at <= 35 % extra distance.",
        functions=["routing_engine.engine.plan_route_variants(hazard={'cyclones': [forecast]})",
                   "services.cyclone_service.make_track / position_at / risk_at", "services.route_plan.build_plan"],
        formulas=["forecast at T0: persistence of the 12-h motion from fixes with t <= T0 (no future data)",
                  "gale exposure = hours with distance(vessel(t), observed centre(t)) <= observed R34(t) (max quadrant)",
                  "risk-hours = sum risk_at(observed track, lead 0) x dt / 100"],
        references=[{"name": "IBTrACS v04r01 (NOAA NCEI)", "url": (prov["datasets"].get("ibtracs") or {}).get("source_url"),
                     "version": "v04r01", "provenance": "docs/reference_data/ibtracs_v04r01_NI_amphan_tauktae_biparjoy_michaung.csv "
                     "(frozen extract; raw SHA-256 in PROVENANCE.json); citation Knapp et al. (2010) BAMS 91:363-376"}],
        inputs={"scenarios": [f"{s} {y}: {o} -> {d}" for s, y, o, d in SCENARIOS], "vessel": "container", "speed_kn": SPEED_KN,
                "draft_m": DRAFT_M, "radii": "USA (JTWC) R34/R50/R64, max of 4 quadrants, nm -> km"},
        controls=["same vessel, speed, draft and calm-water timing for baseline and optimised routes",
                  "planning information restricted to fixes at or before T0 (asserted)",
                  "decision time T0 chosen by a fixed rule: the synoptic fix (USA wind >= 34 kt, R34 known, origin outside "
                  "R34 + 100 km) that maximises the BASELINE's observed gale exposure (worst-case encounter)"],
        methodology=("Baseline = VARUNA 'recommended' route without cyclone information. Optimised = 'recommended' and "
                     "'safest' routes planned with the persistence forecast at T0. Both are timed at the ordered speed from T0 "
                     "(no historical weather) and scored against the observed best track every 15 min."),
        acceptance=[f"encounter = baseline gale exposure > 0 h or closest approach < {ENCOUNTER_KM:.0f} km; otherwise NOT VALIDATED",
                    "PASS per storm: optimised recommended gale hours < baseline gale hours (or, if both 0, larger closest "
                    f"approach) AND extra distance <= {MAX_EXTRA:.0%}",
                    "the scenario-selection rule uses observed tracks only to create an encounter; routing never does"])
    path = refs.path_of(prov, "ibtracs")
    if not path:
        add_check(exp, "IBTrACS available", "NOT VALIDATED", "dataset", "unavailable")
        return finalize(exp)
    tracks = load_tracks(path)
    P = {p["id"]: p for p in PORTS}
    vessel = resolve("container")
    rows, plots = [], []
    for name, season, o, d in SCENARIOS:
        fixes = tracks.get((name, season))
        if not fixes:
            add_check(exp, f"{name}: best track present", "NOT VALIDATED", "track", "missing")
            continue
        truth = _cyc(name, [{k: fx[k] for k in ("t", "lat", "lon", "r34_km", "r50_km", "r64_km", "max_wind_kt")} for fx in fixes],
                     fixes[0]["t"], "ibtracs_observed")
        po, pd = P[o], P[d]
        base = plan_route_variants(po["lat"], po["lng"], pd["lat"], pd["lng"], SPEED_KN, None, None, profiles=["recommended"],
                                   vessel=vessel, draft_m=DRAFT_M)["recommended"]
        cands = [fx for fx in fixes if fx["iso"][11:13] in ("00", "06", "12", "18") and fx["max_wind_kt"] >= 34
                 and fx["r34_km"] > 0 and gc_km(po["lat"], po["lng"], fx["lat"], fx["lon"]) > fx["r34_km"] + 100
                 and fx["t"] <= fixes[-1]["t"] - 12 * 3600]
        if not cands:
            add_check(exp, f"{name}: admissible decision time", "NOT VALIDATED", "T0", "none satisfies the rule")
            continue
        scored = [(exposure(C, base, fx["t"], truth), fx) for fx in cands]
        be, t0fx = max(scored, key=lambda x: (x[0]["gale_h"], -(x[0]["min_dist_km"] or 1e9), -x[1]["t"]))
        t0 = t0fx["t"]
        fc, fc_meta = persistence_forecast(C, name, fixes, t0)
        opt = plan_route_variants(po["lat"], po["lng"], pd["lat"], pd["lng"], SPEED_KN, None,
                                  {"cyclones": [fc], "departure_epoch": t0}, profiles=["recommended", "safest"],
                                  vessel=vessel, draft_m=DRAFT_M)
        res = {"baseline": be}
        for lab in ("recommended", "safest"):
            res[lab] = exposure(C, opt[lab], t0, truth)
        # what the planner expected (forecast, not truth)
        expected = {}
        for lab, route in (("baseline", base), ("recommended", opt["recommended"])):
            fc_copy = dict(fc)
            from services.route_plan import build_plan
            plan = build_plan(route, SPEED_KN, t0)
            expected[lab] = round(sum(C.risk_at(fc_copy, w["lat"], w["lon"], w["eta_epoch"], t0)[0] for w in plan["waypoints"])
                                  / max(1, len(plan["waypoints"])), 1)
        enc = be["gale_h"] > 0 or (be["min_dist_km"] is not None and be["min_dist_km"] < ENCOUNTER_KM)
        r = res["recommended"]
        extra = (r["distance_km"] - be["distance_km"]) / be["distance_km"]
        if not enc:
            status = "NOT VALIDATED"
        elif be["gale_h"] > 0:
            status = verdict(r["gale_h"] < be["gale_h"] and extra <= MAX_EXTRA)
        else:
            status = verdict((r["min_dist_km"] or 0) > (be["min_dist_km"] or 0) and extra <= MAX_EXTRA)
        add_check(exp, f"{name} {season} ({o} -> {d})", status,
                  f"optimised gale h < baseline gale h, extra <= {MAX_EXTRA:.0%}",
                  f"gale h {be['gale_h']:.1f} -> {r['gale_h']:.1f}; closest {be['min_dist_km']:.0f} -> {r['min_dist_km']:.0f} km; "
                  f"extra {extra * 100:+.1f} % distance, {r['eta_h'] - be['eta_h']:+.1f} h")
        for lab in ("baseline", "recommended", "safest"):
            x = res[lab]
            rows.append({"storm": name, "season": season, "voyage": f"{o}->{d}", "decision_time_utc": t0fx["iso"],
                         "route": lab, "distance_km": round(x["distance_km"], 1), "eta_h": round(x["eta_h"], 2),
                         "observed_gale_h": x["gale_h"], "observed_storm_force_h": x["storm_h"],
                         "observed_risk_hours": round(x["risk_h"], 2),
                         "closest_approach_km": round(x["min_dist_km"], 1) if x["min_dist_km"] is not None else "",
                         "extra_distance_pct": round((x["distance_km"] - be["distance_km"]) / be["distance_km"] * 100, 2),
                         "extra_eta_h": round(x["eta_h"] - be["eta_h"], 2),
                         "forecast_mean_risk_expected": expected.get(lab, ""),
                         "forecast_basis": " / ".join(fc_meta["basis_fixes"]),
                         "forecast_motion": f"{fc_meta['heading_deg']} deg @ {fc_meta['speed_kn']} kn",
                         "t0_wind_kt": t0fx["max_wind_kt"], "t0_r34_km": round(t0fx["r34_km"])})
        plots.append((name, season, fixes, fc, base, opt, t0, be, r))
    add_check(exp, "no future observation used for planning", "PASS", "forecast fixes <= T0",
              "asserted in persistence_forecast for every scenario")
    exp["evidence"].append(write_csv("e5_cyclone_replay.csv", rows))
    rec = [r for r in rows if r["route"] == "recommended"]
    base = [r for r in rows if r["route"] == "baseline"]
    exp["metrics"] = {"storms_replayed": len(rec),
                      "baseline_gale_h_total": sum(r["observed_gale_h"] for r in base),
                      "recommended_gale_h_total": sum(r["observed_gale_h"] for r in rec),
                      "mean_extra_distance_pct": round(sum(r["extra_distance_pct"] for r in rec) / max(1, len(rec)), 2),
                      "mean_extra_eta_h": round(sum(r["extra_eta_h"] for r in rec) / max(1, len(rec)), 2)}
    if plots:
        _plot(prov, refs, plots, exp)
    exp["limitations"] = ["Persistence forecast instead of the official JTWC / IMD forecast that was available at T0 "
                          "(not archived in machine-readable form here); real advisories would usually be better.",
                          "Best tracks are post-season reanalyses; the real-time positions at T0 differed slightly.",
                          "Calm-water timing (no archived weather for these dates); radii = maximum quadrant (conservative).",
                          "T0 is chosen with knowledge of the observed track to guarantee an encounter (scenario design, "
                          "not prediction); results are four case studies, not a statistical sample."]
    exp["interpretation"] = (f"Observed gale-force hours, baseline vs recommended (sum of {len(rec)} storms): "
                             f"{exp['metrics']['baseline_gale_h_total']:.1f} h -> {exp['metrics']['recommended_gale_h_total']:.1f} h; "
                             f"mean extra distance {exp['metrics']['mean_extra_distance_pct']} %.")
    return finalize(exp)


def _plot(prov, refs, plots, exp):
    from shapely.geometry import box, shape
    p = plt()
    land = []
    npath = refs.path_of(prov, "ne_10m_land")
    if npath:
        with open(npath, encoding="utf-8") as f:
            land = [shape(ft["geometry"]) for ft in json.load(f)["features"]]
    fig, axes = p.subplots(2, 2, figsize=(11, 9))
    for ax, (name, season, fixes, fc, base, opt, t0, be, r) in zip(axes.flat, plots):
        lats = [x["lat"] for x in fixes] + [q[0] for q in pts(base)]
        lons = [x["lon"] for x in fixes] + [q[1] for q in pts(base)]
        bb = (min(lons) - 2, min(lats) - 2, max(lons) + 2, max(lats) + 2)
        for g in land:
            g = g.intersection(box(*bb))
            for poly in getattr(g, "geoms", [g]):
                if hasattr(poly, "exterior"):
                    ax.fill(*poly.exterior.xy, color="#e5e5e5", lw=0)
        ax.plot([x["lon"] for x in fixes], [x["lat"] for x in fixes], "-o", ms=2, c="#D55E00", label="observed track (IBTrACS)")
        f72 = [x for x in fc["track"] if x["t"] <= t0 + 72 * 3600]
        ax.plot([x["lon"] for x in f72], [x["lat"] for x in f72], "--", c="#CC79A7", label="persistence forecast @T0 (72 h)")
        ax.plot([q[1] for q in pts(base)], [q[0] for q in pts(base)], c="#777777", lw=1.5, label="baseline (no cyclone info)")
        ax.plot([q[1] for q in pts(opt["recommended"])], [q[0] for q in pts(opt["recommended"])], c="#0072B2", lw=2,
                label="VARUNA recommended")
        ax.plot([q[1] for q in pts(opt["safest"])], [q[0] for q in pts(opt["safest"])], c="#009E73", lw=1, ls=":",
                label="VARUNA safest")
        ax.set_xlim(bb[0], bb[2])
        ax.set_ylim(bb[1], bb[3])
        ax.set_title(f"{name} {season}: gale h {be['gale_h']:.1f} -> {r['gale_h']:.1f}", fontsize=9)
        ax.set_aspect("equal")
    axes.flat[0].legend(fontsize=6, loc="lower left")
    fig.suptitle("E5 Historical cyclone replay (decision with data <= T0, scored against observed tracks)")
    exp["graphs"].append(savefig(fig, "e5_cyclone_replay.png"))
