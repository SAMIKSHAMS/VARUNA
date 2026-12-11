"""E9 reliability (reuses the existing test suites) and E10 scalability (cold / warm, demo / live)."""
import json
import os
import re
import statistics
import subprocess
import sys
import time

from .common import BACKEND, REPO, Timer, add_check, demo_mode, experiment, finalize, percentile, plt, savefig, verdict, write_csv

SUITES = [  # (script, reliability topics it covers)
    ("tests/test_regressions.py", "missing coastline/depth data, partial cyclone provider failure, provider failure + secret "
                                  "redaction, stale cache, speed change, dynamic rerouting, renamed modules"),
    ("tests/test_data_resilience.py", "HTTP 429/5xx/timeouts, retries, stale cache, forecast horizon, partial data, demo labels"),
    ("tests/test_integrations.py", "malformed responses, recovery after outage, cyclone cone, cross-check parsers, config"),
    ("tests/test_rerouting.py", "dynamic rerouting decisions with controlled cyclones"),
    ("tests/test_api_security.py", "invalid API inputs, unauthorised admin access, CORS, 503 without coastline (2 live servers)"),
    ("tests/test_voyage_model.py", "speed / ETA / fuel model invariants"),
    ("tests/test_graph_and_api.py", "graph land safety for all 325 port pairs, API contract"),
]
SCALE_PAIRS = [("mumbai", "singapore"), ("chennai", "singapore"), ("mumbai", "colombo"), ("colombo", "singapore"),
               ("dubai", "mumbai"), ("salalah", "colombo"), ("cochin", "chennai"), ("vizag", "port_blair"),
               ("kandla", "dubai"), ("tuticorin", "colombo")]


def e9_reliability():
    exp = experiment(
        "E9", "Reliability: failure handling, invalid input, rerouting", "internal",
        objective="Confirm graceful degradation under provider failures, partial cyclone data, missing datasets, stale "
                  "caches, invalid inputs, speed changes and dynamic rerouting.",
        hypothesis="Every existing reliability suite passes on the current code.",
        functions=["services.net / weather_service / cyclone_service / voyage_monitor / routes.* (through the suites)"],
        formulas=["n/a (behavioural tests with mocks, fixtures and real server processes)"],
        references=[{"name": "VARUNA test suites (Backend/tests)", "url": "Backend/tests/", "version": "repository state at run time",
                     "provenance": "re-used unchanged; executed as subprocesses"}],
        inputs={"suites": [s for s, _ in SUITES]}, controls=["each suite runs in a fresh process; mocks never reach production caches"],
        methodology="Run each suite as `python <suite>` from Backend/, record exit code, duration and the final summary line.",
        acceptance=["every suite exits with code 0"])
    rows = []
    for script, topics in SUITES:
        t = time.time()
        try:
            r = subprocess.run([sys.executable, script], cwd=BACKEND, capture_output=True, text=True, timeout=1500,
                               env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            code, out = r.returncode, (r.stdout + r.stderr).strip().splitlines()
        except subprocess.TimeoutExpired:
            code, out = -1, ["TIMEOUT"]
        last = next((l for l in reversed(out) if l.strip()), "")
        n = re.search(r"ALL (\d+)", last)
        rows.append({"suite": script, "covers": topics, "exit_code": code, "seconds": round(time.time() - t, 1),
                     "summary": last[:160], "passed_count": int(n.group(1)) if n else "", "pass_lines": sum(1 for l in out if "[PASS]" in l or "[OK]" in l)})
        add_check(exp, script, verdict(code == 0), "exit 0", f"{last[:100]} ({rows[-1]['seconds']} s)")
    exp["evidence"].append(write_csv("e9_reliability.csv", rows))
    exp["metrics"] = {"suites": len(rows), "suites_passed": sum(1 for r in rows if r["exit_code"] == 0),
                      "assertion_lines_passed": sum(r["pass_lines"] for r in rows)}
    exp["limitations"] = ["Failure modes are simulated with mocks / fixtures; no chaos testing against real provider outages.",
                          "test_graph_and_api and test_api_security use real data / real server processes."]
    exp["interpretation"] = f"{exp['metrics']['suites_passed']}/{len(rows)} suites passed."
    return finalize(exp)


PROBE = ("import time; t0 = time.perf_counter(); import sys; sys.path.insert(0, {scripts!r}); "
         "from validation_suite.exp_system import cold_start_probe; cold_start_probe(t0)")


def cold_start_probe(t0):
    """Executed in a FRESH interpreter (see PROBE): t0 is taken before any VARUNA import. DEMO mode."""
    sys.path.insert(0, BACKEND)
    from services import config
    config.DEMO_MODE = True
    from routes.schemas import RouteRequest
    from routing_engine import land_mask
    from routing_engine.engine import _get_layer
    from services.ports import PORTS
    from services.routing_service import calculate_route
    t_imp = time.perf_counter()
    land_mask._get_land_data()
    t_land = time.perf_counter()
    layer = _get_layer()
    t_graph = time.perf_counter()
    P = {p["id"]: p for p in PORTS}
    a, b = P["chennai"], P["singapore"]
    req = RouteRequest(start_lat=a["lat"], start_lon=a["lng"], destination_lat=b["lat"], destination_lon=b["lng"])
    calculate_route(req)
    t_first = time.perf_counter()
    calculate_route(req)
    t_second = time.perf_counter()
    print(json.dumps({"import_s": t_imp - t0, "land_mask_s": t_land - t_imp, "graph_build_s": t_graph - t_land,
                      "first_route_s": t_first - t_graph, "second_route_s": t_second - t_first,
                      "cold_total_to_first_route_s": t_first - t0, "graph_nodes": len(layer["nodes"])}))


def e10_scalability():
    from routes.schemas import RouteRequest
    from routing_engine.engine import _get_layer, plan_route_variants
    from services import cyclone_service as C
    from services import weather_service as W
    from services.ports import PORTS
    from services.routing_service import calculate_route
    exp = experiment(
        "E10", "Scalability: port pairs, graph size, repeated requests, cold vs warm", "internal",
        objective="Measure end-to-end and search latency across port pairs, cold-start vs warm-cache behaviour and stability "
                  "under repeated requests.",
        hypothesis="Warm end-to-end DEMO requests stay interactive (p95 <= 5 s), cold start to the first route <= 60 s, and "
                   "latency does not degrade over repeated requests.",
        functions=["services.routing_service.calculate_route (end to end)", "routing_engine.engine._get_layer (graph build)",
                   "routing_engine.engine.plan_route_variants (search)"],
        formulas=["latency percentiles p50 / p95 over repeated requests"],
        references=[{"name": "local measurement", "url": "-", "version": f"Python {sys.version.split()[0]}",
                     "provenance": "time.perf_counter on this machine (see reproducibility)"}],
        inputs={"pairs": [f"{a}->{b}" for a, b in SCALE_PAIRS], "repeats": 3, "cold_probes": 2, "live_pair": "chennai->singapore"},
        controls=["DEMO weather for the latency matrix (no network)", "cold start measured in fresh processes",
                  "live cold / warm: in-memory forecast cache cleared, then the same request twice"],
        methodology=("(1) two fresh processes measure import, land mask, graph build and the first/second route; (2) in-process, "
                     "10 pairs x 3 repeats end to end in DEMO mode; (3) search-only nodes expanded vs route length; "
                     "(4) one live request with a cold forecast cache, then warm."),
        acceptance=["warm DEMO end-to-end p95 <= 5 s", "cold start to first route <= 60 s",
                    "no request errors; mean of the 3rd repeat <= 1.5 x mean of the 1st repeat"])
    rows = []
    cold = []
    for k in range(2):
        r = subprocess.run([sys.executable, "-c", PROBE.format(scripts=os.path.join(BACKEND, "scripts"))],
                           cwd=REPO, capture_output=True, text=True, timeout=600, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        line = next((l for l in reversed(r.stdout.splitlines()) if l.startswith("{")), None)
        if line:
            cold.append(json.loads(line))
            rows.append(dict(kind="cold_start_probe", run=k + 1, **json.loads(line)))
    P = {p["id"]: p for p in PORTS}
    lat, errors, per_rep = [], 0, {0: [], 1: [], 2: []}
    with demo_mode(True), _no_demo_cyclones(C):
        for rep in range(3):
            for a, b in SCALE_PAIRS:
                pa, pb = P[a], P[b]
                try:
                    with Timer() as t:
                        res = calculate_route(RouteRequest(start_lat=pa["lat"], start_lon=pa["lng"], destination_lat=pb["lat"],
                                                           destination_lon=pb["lng"]))
                    lat.append(t.s)
                    per_rep[rep].append(t.s)
                    rows.append({"kind": "warm_demo_end_to_end", "pair": f"{a}->{b}", "repeat": rep + 1, "seconds": t.s,
                                 "distance_km": res["distance_km"], "candidates": len(res["candidate_routes"])})
                except Exception as e:
                    errors += 1
                    rows.append({"kind": "warm_demo_end_to_end", "pair": f"{a}->{b}", "repeat": rep + 1, "error": repr(e)[:120]})
        for a, b in SCALE_PAIRS:
            pa, pb = P[a], P[b]
            _, meta = plan_route_variants(pa["lat"], pa["lng"], pb["lat"], pb["lng"], 18.0, None, None, with_meta=True)
            for prof, m in meta.items():
                rows.append({"kind": "search_only", "pair": f"{a}->{b}", "profile": prof, "nodes_expanded": m["nodes_expanded"],
                             "search_ms": m["search_ms"]})
    # live cold vs warm (network); recorded as NOT VALIDATED if the provider is unavailable
    live = {}
    try:
        W.clear_cache()
        a, b = P["chennai"], P["singapore"]
        req = RouteRequest(start_lat=a["lat"], start_lon=a["lng"], destination_lat=b["lat"], destination_lon=b["lng"])
        with Timer() as t1:
            r1 = calculate_route(req)
        with Timer() as t2:
            r2 = calculate_route(req)
        live = {"cold_s": t1.s, "warm_s": t2.s, "weather_mode": r2["data_status"]["weather"],
                "coverage": r2["data_status"]["route_weather_coverage"]["coverage_fraction"]}
        rows.append(dict(kind="live_cold_warm", **live))
    except Exception as e:
        live = {"error": repr(e)[:160]}
    exp["evidence"].append(write_csv("e10_scalability.csv", rows, sorted({k for r in rows for k in r})))
    layer = _get_layer()
    p50, p95 = percentile(lat, 0.5), percentile(lat, 0.95)
    exp["metrics"] = {"graph_nodes": len(layer["nodes"]), "graph_undirected_edges": sum(len(v) for v in layer["adj"].values()) // 2,
                      "warm_requests": len(lat), "errors": errors, "warm_p50_s": p50, "warm_p95_s": p95, "warm_max_s": max(lat) if lat else None,
                      "cold": cold, "live": live,
                      "repeat_means_s": [statistics.mean(per_rep[k]) for k in per_rep if per_rep[k]]}
    m = exp["metrics"]
    add_check(exp, "warm DEMO end-to-end p95 <= 5 s", verdict(p95 is not None and p95 <= 5), "<= 5 s", f"p50 {p50:.2f} s, p95 {p95:.2f} s, n={len(lat)}")
    if cold:
        worst = max(c["cold_total_to_first_route_s"] for c in cold)
        add_check(exp, "cold start to first route <= 60 s", verdict(worst <= 60), "<= 60 s",
                  f"{worst:.1f} s (graph build {statistics.mean(c['graph_build_s'] for c in cold):.1f} s)")
    else:
        add_check(exp, "cold start to first route", "NOT VALIDATED", "probe output", "probe failed")
    rm = m["repeat_means_s"]
    add_check(exp, "no errors; no degradation over repeats", verdict(errors == 0 and len(rm) == 3 and rm[2] <= 1.5 * rm[0]),
              "0 errors, 3rd <= 1.5 x 1st", f"{errors} errors; repeat means {', '.join(f'{x:.2f}' for x in rm)} s")
    if "cold_s" in live:
        add_check(exp, "live request: cold vs warm forecast cache", "PASS" if live["warm_s"] <= live["cold_s"] else "FAIL",
                  "warm <= cold", f"cold {live['cold_s']:.1f} s, warm {live['warm_s']:.1f} s (weather {live['weather_mode']}, "
                  f"coverage {live['coverage']})")
    else:
        add_check(exp, "live request: cold vs warm forecast cache", "NOT VALIDATED", "live provider", live.get("error"))
    p = plt()
    fig, ax = p.subplots(1, 2, figsize=(10, 3.6))
    ax[0].boxplot([per_rep[k] for k in per_rep], tick_labels=["repeat 1", "repeat 2", "repeat 3"])
    ax[0].set_ylabel("end-to-end latency (s), DEMO")
    ax[0].set_title("E10 Warm requests, 10 pairs")
    so = [r for r in rows if r["kind"] == "search_only"]
    from .common import gc_km
    dist = {f"{a}->{b}": gc_km(P[a]["lat"], P[a]["lng"], P[b]["lat"], P[b]["lng"]) for a, b in SCALE_PAIRS}
    ax[1].scatter([dist[r["pair"]] for r in so], [r["nodes_expanded"] for r in so], s=14, c="#0072B2")
    ax[1].set_xlabel("great-circle distance (km)")
    ax[1].set_ylabel("A* nodes expanded")
    ax[1].set_title(f"Search effort (graph {m['graph_nodes']} nodes, {m['graph_undirected_edges']} edges)")
    exp["graphs"].append(savefig(fig, "e10_scalability.png"))
    exp["limitations"] = ["Single machine, single user; no concurrent-load test.",
                          "The graph is fixed (354 nodes); 'graph size' scaling is reported as search effort vs route length.",
                          "Live latency depends on the provider and the free-tier call budget."]
    exp["interpretation"] = f"Warm DEMO requests p50 {p50:.2f} s / p95 {p95:.2f} s; cold start {cold[0]['cold_total_to_first_route_s']:.1f} s." if cold else ""
    return finalize(exp)


class _no_demo_cyclones:
    """Validation fixture: the DEMO scripted cyclones are excluded so every pair is measured on equal terms."""

    def __init__(self, C):
        self.C = C

    def __enter__(self):
        self.old = self.C._demo_scenario
        self.C._demo_scenario = lambda now: []

    def __exit__(self, *a):
        self.C._demo_scenario = self.old
