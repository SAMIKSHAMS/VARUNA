"""E1 route accuracy, E2 algorithm validation (A* vs Dijkstra), E3 geographical validation."""
import heapq
import json
import math
import statistics
import time
import tracemalloc
from collections import defaultdict

import numpy as np

from .common import (FIXED_EPOCH, Timer, add_check, demo_mode, experiment, finalize, gc_km, path_km, percentile, plt,
                     pts, savefig, verdict, write_csv)

# 14 supported port pairs (short coastal hops to cross-basin voyages)
PAIRS = [("mumbai", "singapore"), ("chennai", "singapore"), ("mumbai", "colombo"), ("colombo", "singapore"),
         ("dubai", "mumbai"), ("salalah", "colombo"), ("cochin", "chennai"), ("vizag", "port_blair"),
         ("kandla", "dubai"), ("chennai", "chittagong"), ("jnpt", "salalah"), ("tuticorin", "colombo"),
         ("paradip", "singapore"), ("mormugao", "cochin")]
MARNET_BOX = (30.0, -40.0, 125.0, 35.0)


def _ports():
    from services.ports import PORTS
    return {p["id"]: p for p in PORTS}


# ------------------------------------------------------------------ E1: route accuracy vs MARNET

def _marnet_graph(path):
    with open(path, encoding="utf-8") as f:
        gj = json.load(f)
    key = lambda c: (round(c[1], 5), round(c[0], 5))          # (lat, lon); ~1 m merge tolerance
    adj = defaultdict(list)
    lo0, la0, lo1, la1 = MARNET_BOX
    n_edges = 0
    for ft in gj["features"]:
        g = ft.get("geometry") or {}
        lines = [g["coordinates"]] if g.get("type") == "LineString" else g.get("coordinates", []) if g.get("type") == "MultiLineString" else []
        for coords in lines:
            for a, b in zip(coords, coords[1:]):              # every vertex is a node (junctions mid-line)
                if not (lo0 <= a[0] <= lo1 and la0 <= a[1] <= la1 and lo0 <= b[0] <= lo1 and la0 <= b[1] <= la1):
                    continue
                u, v = key(a), key(b)
                if u == v:
                    continue
                d = gc_km(a[1], a[0], b[1], b[0])
                adj[u].append((v, d))
                adj[v].append((u, d))
                n_edges += 1
    return adj, n_edges


def _dijkstra_simple(adj, src, dst):
    dist, pq, seen = {src: 0.0}, [(0.0, src)], set()
    while pq:
        c, u = heapq.heappop(pq)
        if u in seen:
            continue
        seen.add(u)
        if u == dst:
            return c
        for v, w in adj[u]:
            if c + w < dist.get(v, math.inf):
                dist[v] = c + w
                heapq.heappush(pq, (c + w, v))
    return None


def e1_route_accuracy(prov, refs):
    from routing_engine.engine import plan_route_variants
    from services.route_plan import build_plan
    exp = experiment(
        "E1", "Route accuracy against an independent maritime network", "external",
        objective="Quantify how far VARUNA's shortest feasible route distance departs from an independently built "
                  "maritime routing network between the same endpoints.",
        hypothesis="VARUNA's shortest-distance ('fastest', no weather) route length is within 10 % (MAPE) of the "
                   "MARNET network shortest path between identical endpoints.",
        functions=["routing_engine.engine.plan_route_variants(profiles=['fastest'], weather=None, hazard=None)",
                   "routing_engine.engine.snap_to_water", "services.route_plan.build_plan (haversine segment sum)"],
        formulas=["d = sum over segments of 2R asin(sqrt(sin^2(dphi/2) + cos phi1 cos phi2 sin^2(dlambda/2)))",
                  "abs error = |D_varuna - D_ref|; % error = (D_varuna - D_ref) / D_ref x 100; MAPE = mean |% error|"],
        references=[{"name": "MARNET / Eurostat SeaRoute network (searoute-py packaging)",
                     "url": (prov["datasets"].get("marnet") or {}).get("source_url"),
                     "version": (prov["datasets"].get("marnet") or {}).get("version"),
                     "provenance": "docs/reference_data/marnet_searoute.geojson (frozen copy, SHA-256 in PROVENANCE.json)"}],
        inputs={"pairs": [f"{a}->{b}" for a, b in PAIRS], "speed_kn": 18.0, "profile": "fastest (pure distance cost)"},
        controls=["identical endpoints: VARUNA's water-snapped port points are used as both routes' endpoints",
                  "identical domain: MARNET restricted to lon 30-125 E, lat 40 S-35 N (VARUNA's region)",
                  "no weather, no cyclones, no draft limit (pure geometric shortest feasible route)",
                  "both distances on the same sphere (independent haversine, R = 6371.0088 km)"],
        methodology=("Reference distance = great-circle leg from the VARUNA start point to the nearest MARNET node + "
                     "Dijkstra shortest path on MARNET (independent implementation) + leg from the nearest MARNET node to "
                     "the VARUNA end point. VARUNA distance = production plan total. Errors per pair, MAPE overall."),
        acceptance=["MAPE <= 10 % (planning-grade agreement; VARUNA keeps coastal clearance lanes 8-160 km offshore "
                    "while MARNET follows traffic lanes, so a few % systematic excess is expected)",
                    "every pair |% error| <= 20 %"])
    mpath = refs.path_of(prov, "marnet")
    if not mpath:
        add_check(exp, "MARNET reference available", "NOT VALIDATED", "dataset", "unavailable")
        return finalize(exp)
    adj, n_edges = _marnet_graph(mpath)
    keys = list(adj)
    karr = np.array(keys)
    P = _ports()
    rows = []
    for a, b in PAIRS:
        pa, pb = P[a], P[b]
        route = plan_route_variants(pa["lat"], pa["lng"], pb["lat"], pb["lng"], 18.0, None, None, profiles=["fastest"])["fastest"]
        r = pts(route)
        d_var = build_plan(route, 18.0, FIXED_EPOCH)["total_km"]
        s, e = r[0], r[-1]
        # nearest MARNET nodes (planar pre-select, exact haversine choice)
        def nearest(p):
            cand = np.argsort((karr[:, 0] - p[0]) ** 2 + ((karr[:, 1] - p[1]) * math.cos(math.radians(p[0]))) ** 2)[:10]
            best = min(cand, key=lambda i: gc_km(p[0], p[1], karr[i][0], karr[i][1]))
            return keys[best], gc_km(p[0], p[1], karr[best][0], karr[best][1])
        (ns, ds), (ne, de) = nearest(s), nearest(e)
        net = _dijkstra_simple(adj, ns, ne)
        if net is None:
            rows.append({"pair": f"{a}->{b}", "status": "no MARNET path"})
            continue
        d_ref = ds + net + de
        err = d_var - d_ref
        rows.append({"pair": f"{a}->{b}", "varuna_km": round(d_var, 1), "varuna_km_independent_haversine": round(path_km(r), 1),
                     "reference_km": round(d_ref, 1), "reference_network_km": round(net, 1),
                     "snap_start_km": round(ds, 1), "snap_end_km": round(de, 1), "abs_error_km": round(abs(err), 1),
                     "pct_error": round(err / d_ref * 100, 2), "great_circle_km": round(gc_km(s[0], s[1], e[0], e[1]), 1),
                     "varuna_nm": round(d_var / 1.852, 1), "reference_nm": round(d_ref / 1.852, 1)})
    ok_rows = [r for r in rows if "pct_error" in r]
    exp["evidence"].append(write_csv("e1_route_accuracy.csv", ok_rows))
    if len(ok_rows) < 10:
        add_check(exp, ">= 10 pairs with a reference distance", "NOT VALIDATED", ">= 10", len(ok_rows))
        return finalize(exp)
    pe = [r["pct_error"] for r in ok_rows]
    mape = sum(abs(x) for x in pe) / len(pe)
    exp["metrics"] = {"pairs": len(ok_rows), "mape_pct": round(mape, 2), "mean_signed_pct": round(statistics.mean(pe), 2),
                      "max_abs_pct": round(max(abs(x) for x in pe), 2), "mean_abs_error_km": round(statistics.mean(r["abs_error_km"] for r in ok_rows), 1),
                      "marnet_edges_in_domain": n_edges,
                      "max_snap_km": round(max(max(r["snap_start_km"], r["snap_end_km"]) for r in ok_rows), 1),
                      "haversine_consistency_max_km": round(max(abs(r["varuna_km"] - r["varuna_km_independent_haversine"]) for r in ok_rows), 3)}
    near = [r["pct_error"] for r in ok_rows if max(r["snap_start_km"], r["snap_end_km"]) <= 50.0]
    exp["metrics"]["mape_pct_snap_le_50km"] = round(sum(abs(x) for x in near) / len(near), 2) if near else None
    exp["metrics"]["pairs_snap_le_50km"] = len(near)
    add_check(exp, "MAPE <= 10 %", verdict(mape <= 10.0), "<= 10 %", f"{mape:.2f} % over {len(ok_rows)} pairs")
    add_check(exp, "every pair |% error| <= 20 %", verdict(max(abs(x) for x in pe) <= 20.0), "<= 20 %",
              f"max {max(abs(x) for x in pe):.2f} %")
    add_check(exp, "production distance equals independent haversine sum", verdict(exp["metrics"]["haversine_consistency_max_km"] < 0.5),
              "< 0.5 km", f"{exp['metrics']['haversine_consistency_max_km']} km")
    add_check(exp, "comparison with OFFICIAL published distance tables (e.g. NGA Pub. 151)", "NOT VALIDATED",
              "official table values", "not retrieved: no machine-readable official table was accessible; MARNET is a model reference")
    p = plt()
    fig, ax = p.subplots(1, 2, figsize=(11, 4))
    names = [r["pair"] for r in ok_rows]
    x = np.arange(len(names))
    ax[0].bar(x - 0.2, [r["varuna_km"] for r in ok_rows], 0.4, label="VARUNA (fastest)", color="#0072B2")
    ax[0].bar(x + 0.2, [r["reference_km"] for r in ok_rows], 0.4, label="MARNET reference", color="#E69F00")
    ax[0].set_xticks(x, names, rotation=60, ha="right")
    ax[0].set_ylabel("distance (km)")
    ax[0].legend()
    ax[0].set_title("E1 Route distance: VARUNA vs MARNET")
    ax[1].bar(x, pe, color=["#D55E00" if abs(v) > 10 else "#009E73" for v in pe])
    ax[1].axhline(10, ls="--", c="grey")
    ax[1].axhline(-10, ls="--", c="grey")
    ax[1].set_xticks(x, names, rotation=60, ha="right")
    ax[1].set_ylabel("% error (VARUNA - ref) / ref")
    ax[1].set_title(f"Percentage error (MAPE {mape:.1f} %)")
    exp["graphs"].append(savefig(fig, "e1_route_accuracy.png"))
    exp["limitations"] = [
        "MARNET is an independent network MODEL; agreement shows consistency with another routing model, not with sailed distances.",
        "Differences have both signs by construction: VARUNA keeps clearance lanes off the coast (longer); MARNET is a coarse "
        "polyline network and its reference adds straight snap legs from the endpoints to the nearest MARNET node (longer).",
        "Pairs whose endpoint is > 50 km from the MARNET network carry a long straight snap leg; a sensitivity MAPE without them is reported.",
        "Official port-to-port distance tables (NGA Pub. 151) were not available in machine-readable form: NOT VALIDATED."]
    exp["interpretation"] = (f"Mean absolute percentage error {mape:.1f} % (signed mean {statistics.mean(pe):+.1f} %; "
                             f"{exp['metrics']['mape_pct_snap_le_50km']} % on the {len(near)} pairs whose endpoints are within 50 km of "
                             "MARNET). The pre-registered expectation of a POSITIVE bias was not observed: VARUNA's string-pulled "
                             "tracks are on average shorter than the coarser MARNET polylines plus snap legs.")
    return finalize(exp)


# ------------------------------------------------------------------ E2: A* (production) vs Dijkstra (independent)

def _capture_search_args(start, dest, profile, node_wx, vessel, draft):
    """Run the production planner once and capture the exact inputs it gives to engine._search."""
    from routing_engine import engine
    captured = {}
    real = engine._search

    def spy(*args, **kw):
        captured["args"] = args
        return real(*args, **kw)
    engine._search = spy
    try:
        engine.plan_route_variants(start[0], start[1], dest[0], dest[1], 18.0, node_wx, None, profiles=[profile],
                                   vessel=vessel, draft_m=draft)
    finally:
        engine._search = real
    return captured["args"]


class Instance:
    """Graph instance exactly as the production search sees it (same adjacency, costs and constraints)."""

    def __init__(self, args):
        from routing_engine import engine
        from services import bathymetry
        (self.layer, self.s_pt, self.d_pt, entries, exits, direct, self.profile, wx, self.speed, self.hazard,
         self.vessel, self.draft) = args
        self.wx = wx or {}
        nodes = self.layer["nodes"]
        self.coord = lambda n: self.s_pt if n == "__S__" else self.d_pt if n == "__D__" else nodes[n]
        self.edges = defaultdict(list)
        for e in entries:
            self.edges["__S__"].append(tuple(e))
        if direct:
            self.edges["__S__"].append(("__D__",) + tuple(direct))
        for u, nb in self.layer["adj"].items():
            self.edges[u].extend(tuple(n) for n in nb)
        for k, *e in exits:
            self.edges[k].append(("__D__",) + tuple(e))
        self._engine, self._bathy = engine, bathymetry

    def cost(self, u, e):
        v, d, clear, pir, depth = e
        if self.draft is not None and self._bathy.edge_blocked(depth, self.draft):
            return None                                      # same constraint as production
        pu, pv = self.coord(u), self.coord(v)
        brg = self._engine._bearing_deg(pu[0], pu[1], pv[0], pv[1])
        return self._engine._edge_cost(self.profile, d, clear, pir, self.wx.get(u), self.wx.get(v), brg, self.speed, self.vessel)

    def all_costs(self):
        out = defaultdict(dict)
        for u, es in self.edges.items():
            for e in es:
                w = self.cost(u, e)
                if w is not None:
                    out[u][e[0]] = min(w, out[u].get(e[0], math.inf))
        return out

    def h(self, n):
        c = self.coord(n)
        return self._engine.heuristic_factor(self.profile) * self._engine.haversine_km(c[0], c[1], self.d_pt[0], self.d_pt[1])


def dijkstra(inst):
    """Independent Dijkstra (no heuristic). Returns (cost, path names, heap pops, settled)."""
    dist, prev, pq, seen, pops = {"__S__": 0.0}, {"__S__": None}, [(0.0, "__S__")], set(), 0
    while pq:
        c, u = heapq.heappop(pq)
        pops += 1
        if u in seen:
            continue
        seen.add(u)
        if u == "__D__":
            break
        for e in inst.edges.get(u, ()):
            w = inst.cost(u, e)
            if w is None:
                continue
            if c + w < dist.get(e[0], math.inf):
                dist[e[0]] = c + w
                prev[e[0]] = u
                heapq.heappush(pq, (c + w, e[0]))
    if "__D__" not in seen:
        return None, None, pops, len(seen)
    path, n = [], "__D__"
    while n is not None:
        path.append(n)
        n = prev[n]
    return dist["__D__"], path[::-1], pops, len(seen)


def _names_from_coords(inst, coords, costs):
    lookup = defaultdict(list)
    for n in list(inst.layer["nodes"]) + ["__S__", "__D__"]:
        c = inst.coord(n)
        lookup[(round(c[0], 9), round(c[1], 9))].append(n)
    names = []
    for c in coords:
        cands = lookup.get((round(c[0], 9), round(c[1], 9)), [])
        if names and len(cands) > 1:
            cands = [n for n in cands if n in costs.get(names[-1], {})] or cands
        if not cands:
            return None
        names.append(cands[0])
    return names


def _reverse_costs_to_go(costs):
    radj = defaultdict(list)
    for u, vs in costs.items():
        for v, w in vs.items():
            radj[v].append((u, w))
    dist, pq = {"__D__": 0.0}, [(0.0, "__D__")]
    while pq:
        c, v = heapq.heappop(pq)
        if c > dist[v]:
            continue
        for u, w in radj[v]:
            if c + w < dist.get(u, math.inf):
                dist[u] = c + w
                heapq.heappush(pq, (c + w, u))
    return dist


def e2_algorithm():
    from routing_engine import engine
    from routing_engine.engine import ROUTE_PROFILES, forecast_node_weather
    from services.vessel_profiles import resolve
    exp = experiment(
        "E2", "Algorithm validation: production A* vs independent Dijkstra", "algorithm",
        objective="Verify that the production A* returns minimum-cost paths and that its heuristic is admissible and consistent.",
        hypothesis="On identical graphs, costs and constraints the production A* path cost equals the independent "
                   "Dijkstra optimum in every case, with fewer node expansions.",
        functions=["routing_engine.engine._search (production A*)", "routing_engine.engine._edge_cost",
                   "routing_engine.engine.heuristic_factor", "services.bathymetry.edge_blocked"],
        formulas=["edge cost c(u,v) = d (1 + hazard_w H + piracy_w P + storm_w S) x flow factor",
                  "h(n) = (1 - flow_w (1 - 0.6)) x greatcircle(n, destination)",
                  "admissible: h(n) <= h*(n) (exact cost-to-go); consistent: h(u) <= c(u,v) + h(v)"],
        references=[{"name": "Hart, Nilsson, Raphael (1968) A formal basis for the heuristic determination of minimum cost paths, "
                             "IEEE Trans. SSC 4(2):100-107", "url": "https://doi.org/10.1109/TSSC.1968.300136",
                     "version": "-", "provenance": "standard algorithm reference (optimality of A* with a consistent heuristic)"},
                    {"name": "Dijkstra (1959) A note on two problems in connexion with graphs, Numer. Math. 1:269-271",
                     "url": "https://doi.org/10.1007/BF01386390", "version": "-", "provenance": "standard algorithm reference"}],
        inputs={"pairs": len(PAIRS), "profiles": list(ROUTE_PROFILES), "weather": ["none", "DEMO synthetic node field"],
                "vessel": "container", "draft_m": 14.5, "speed_kn": 18.0},
        controls=["identical inputs captured from the production planner (spy on engine._search, restored afterwards)",
                  "identical edge-cost function and draft constraint", "static costs (no cyclones: time-dependent costs "
                  "break the optimality guarantee of both algorithms)", "fixed departure, deterministic DEMO weather"],
        methodology=("For every pair x profile x weather case: run production A* and the independent Dijkstra (median of 3 "
                     "runs for time; tracemalloc peak for memory; heap pops counted the same way). Recompute the A* path "
                     "cost with the shared cost function. Compute exact cost-to-go h* by reverse Dijkstra and test h <= h* "
                     "on every reachable node and h(u) <= c(u,v) + h(v) on every edge."),
        acceptance=["A* cost == Dijkstra cost (relative difference <= 1e-9) in 100 % of cases",
                    "zero admissibility and zero consistency violations (tolerance 1e-9)",
                    "A* expands no more nodes than Dijkstra on average"])
    P = _ports()
    vessel = resolve("container")
    rows, viol_adm, viol_con, checked_nodes, checked_edges, h_plot = [], 0, 0, 0, 0, []
    for a, b in PAIRS:
        pa, pb = P[a], P[b]
        start, dest = (pa["lat"], pa["lng"]), (pb["lat"], pb["lng"])
        with demo_mode(True):
            demo_wx = forecast_node_weather(start[0], start[1], 18.0, FIXED_EPOCH, dest[0], dest[1])
        for wx_name, node_wx in (("none", None), ("demo", demo_wx)):
            for prof in ROUTE_PROFILES:
                args = _capture_search_args(start, dest, prof, node_wx, vessel, 14.5)
                inst = Instance(args)
                times_a, times_d = [], []
                for _ in range(3):
                    with Timer() as t:
                        path = engine._search(*args)
                    times_a.append(t.s)
                    exp_a = engine._search.last_expanded
                    with Timer() as t:
                        dc, dpath, pops, settled = dijkstra(inst)
                    times_d.append(t.s)
                tracemalloc.start()
                engine._search(*args)
                mem_a = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
                tracemalloc.start()
                dijkstra(inst)
                mem_d = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
                costs = inst.all_costs()
                names = _names_from_coords(inst, path, costs) if path else None
                ac = sum(costs[u][v] for u, v in zip(names, names[1:])) if names else None
                hstar = _reverse_costs_to_go(costs)
                for n, hs in hstar.items():
                    checked_nodes += 1
                    hn = inst.h(n)
                    if hn > hs + 1e-9:
                        viol_adm += 1
                    if wx_name == "demo" and prof == "fuel_efficient" and (a, b) in PAIRS[:4]:
                        h_plot.append((hs, hn))
                for u, vs in costs.items():
                    for v, w in vs.items():
                        checked_edges += 1
                        if inst.h(u) > w + inst.h(v) + 1e-9:
                            viol_con += 1
                rel = abs(ac - dc) / dc if (ac is not None and dc) else None
                rows.append({"pair": f"{a}->{b}", "weather": wx_name, "profile": prof, "astar_cost": ac, "dijkstra_cost": dc,
                             "relative_difference": rel, "same_path": names == dpath if names and dpath else False,
                             "astar_expanded": exp_a, "dijkstra_pops": pops, "dijkstra_settled": settled,
                             "astar_ms": statistics.median(times_a) * 1000, "dijkstra_ms": statistics.median(times_d) * 1000,
                             "astar_peak_kib": mem_a / 1024, "dijkstra_peak_kib": mem_d / 1024,
                             "heuristic_factor": engine.heuristic_factor(inst.profile)})
    exp["evidence"].append(write_csv("e2_astar_vs_dijkstra.csv", rows))
    ok = [r for r in rows if r["relative_difference"] is not None]
    equal = sum(1 for r in ok if r["relative_difference"] <= 1e-9)
    layer = engine._get_layer()
    exp["metrics"] = {
        "cases": len(rows), "cases_with_both_paths": len(ok), "equal_cost_cases": equal,
        "max_relative_difference": max((r["relative_difference"] for r in ok), default=None),
        "identical_paths": sum(1 for r in rows if r["same_path"]),
        "mean_astar_expanded": statistics.mean(r["astar_expanded"] for r in rows),
        "mean_dijkstra_pops": statistics.mean(r["dijkstra_pops"] for r in rows),
        "mean_astar_ms": statistics.mean(r["astar_ms"] for r in rows), "mean_dijkstra_ms": statistics.mean(r["dijkstra_ms"] for r in rows),
        "mean_astar_peak_kib": statistics.mean(r["astar_peak_kib"] for r in rows),
        "mean_dijkstra_peak_kib": statistics.mean(r["dijkstra_peak_kib"] for r in rows),
        "admissibility_nodes_checked": checked_nodes, "admissibility_violations": viol_adm,
        "consistency_edges_checked": checked_edges, "consistency_violations": viol_con,
        "graph_nodes": len(layer["nodes"]), "graph_undirected_edges": sum(len(v) for v in layer["adj"].values()) // 2}
    m = exp["metrics"]
    add_check(exp, "A* cost equals Dijkstra optimum", verdict(equal == len(ok) == len(rows)), "100 % of cases",
              f"{equal}/{len(rows)} (max rel. diff {m['max_relative_difference']:.2e})")
    add_check(exp, "heuristic admissible (h <= h*)", verdict(viol_adm == 0), "0 violations",
              f"{viol_adm} violations on {checked_nodes} node checks")
    add_check(exp, "heuristic consistent (h(u) <= c(u,v) + h(v))", verdict(viol_con == 0), "0 violations",
              f"{viol_con} violations on {checked_edges} edge checks")
    add_check(exp, "A* expands fewer nodes than Dijkstra (mean)", verdict(m["mean_astar_expanded"] <= m["mean_dijkstra_pops"]),
              "A* <= Dijkstra", f"{m['mean_astar_expanded']:.0f} vs {m['mean_dijkstra_pops']:.0f} heap pops")
    p = plt()
    fig, ax = p.subplots(1, 3, figsize=(13, 3.8))
    ax[0].scatter([r["dijkstra_cost"] for r in ok], [r["astar_cost"] for r in ok], s=12, c="#0072B2")
    lim = max(r["dijkstra_cost"] for r in ok)
    ax[0].plot([0, lim], [0, lim], "k--", lw=0.8)
    ax[0].set_xlabel("Dijkstra optimal cost")
    ax[0].set_ylabel("production A* path cost")
    ax[0].set_title("Optimal cost (identity = optimal)")
    ax[1].bar(["A* expanded", "Dijkstra pops"], [m["mean_astar_expanded"], m["mean_dijkstra_pops"]], color=["#0072B2", "#E69F00"])
    ax[1].set_title("Mean nodes explored")
    if h_plot:
        ax[2].scatter([x for x, _ in h_plot], [y for _, y in h_plot], s=4, c="#009E73", alpha=0.6)
        mx = max(x for x, _ in h_plot)
        ax[2].plot([0, mx], [0, mx], "k--", lw=0.8)
    ax[2].set_xlabel("exact cost-to-go h*(n)")
    ax[2].set_ylabel("heuristic h(n)")
    ax[2].set_title("Admissibility: all points below identity")
    exp["graphs"].append(savefig(fig, "e2_astar_vs_dijkstra.png"))
    exp["limitations"] = ["Optimality is proven for static costs only; with moving cyclones the edge cost depends on arrival "
                          "time and neither algorithm guarantees optimality (time-dependent shortest path).",
                          "The candidate path is post-processed (string pulling, densification) after the search; "
                          "this experiment validates the search, not the post-processing."]
    exp["interpretation"] = (f"Production A* reached the Dijkstra optimum in {equal}/{len(rows)} cases with "
                             f"{m['mean_astar_expanded']:.0f} vs {m['mean_dijkstra_pops']:.0f} mean expansions.")
    return finalize(exp)


# ------------------------------------------------------------------ E3: geographical validation

def _densify(route, step_km=2.0):
    out = []
    for a, b in zip(route, route[1:]):
        d = gc_km(a[0], a[1], b[0], b[1])
        n = max(1, int(math.ceil(d / step_km)))
        for k in range(n):
            f = k / n
            out.append((a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), d / n))
    out.append((route[-1][0], route[-1][1], 0.0))
    return out


def e3_geography(prov, refs):
    import shapely
    from shapely.geometry import shape
    from shapely.prepared import prep
    from routing_engine.engine import PORT_ZONE_KM, forecast_node_weather, plan_route_variants
    from routing_engine.land_mask import validate_route_land_safety
    from services import bathymetry
    from services.vessel_profiles import resolve
    exp = experiment(
        "E3", "Geographical validation against an independent higher-resolution coastline", "external",
        objective="Check every route segment for land crossings and measure coastline clearance and dataset coverage.",
        hypothesis="No VARUNA route (all four labels, 14 pairs) touches land in the Natural Earth 1:10m coastline "
                   "outside the port approach zones.",
        functions=["routing_engine.land_mask.validate_route_land_safety (1:50m, production)",
                   "routing_engine.engine.plan_route_variants", "services.bathymetry.depth_m (coverage)"],
        formulas=["sample every 2 km along each segment; clearance = distance to the nearest 1:10m coastline segment "
                  "(local equirectangular projection at the sample latitude)"],
        references=[{"name": "Natural Earth 1:10m land", "url": (prov["datasets"].get("ne_10m_land") or {}).get("source_url"),
                     "version": (prov["datasets"].get("ne_10m_land") or {}).get("version"),
                     "provenance": "docs/reference_data/ne_10m_land_indian_ocean.geojson (clipped, frozen)"}],
        inputs={"pairs": len(PAIRS), "labels": ["fastest", "fuel_efficient", "recommended", "safest"],
                "port_zone_km": PORT_ZONE_KM, "sample_step_km": 2.0},
        controls=["DEMO synthetic node weather (deterministic)", "no cyclones", "container, draft 14.5 m, 18 kn"],
        methodology=("Generate the four candidate tracks per pair with the production planner; re-check them with the "
                     "production 1:50m mask; then test 2-km samples and every segment against the independent 1:10m land "
                     "polygons; report samples on land, clearance statistics outside port approach zones and GEBCO coverage."),
        acceptance=["0 land crossings with the production 1:50m mask",
                    "0 samples on 1:10m land outside the 40-km port approach zones",
                    "hydrographic (ENC / charted) verification is reported NOT VALIDATED unless a chart source is available"])
    npath = refs.path_of(prov, "ne_10m_land")
    if not npath:
        add_check(exp, "NE 1:10m land available", "NOT VALIDATED", "dataset", "unavailable")
        return finalize(exp)
    with open(npath, encoding="utf-8") as f:
        gj = json.load(f)
    land = shapely.union_all([shape(ft["geometry"]) for ft in gj["features"]])
    pland = prep(land)
    # coastline segments for nearest-distance queries
    segs = []
    for poly in getattr(land, "geoms", [land]):
        for ring in [poly.exterior] + list(poly.interiors):
            c = np.asarray(ring.coords)
            segs.extend(zip(c[:-1], c[1:]))
    seg_arr = np.array(segs)                                     # (n, 2, 2) lon/lat
    tree = shapely.STRtree(shapely.linestrings(seg_arr))
    P = _ports()
    vessel = resolve("container")
    rows, clear_all = [], []
    for a, b in PAIRS:
        pa, pb = P[a], P[b]
        with demo_mode(True):
            wx = forecast_node_weather(pa["lat"], pa["lng"], 18.0, FIXED_EPOCH, pb["lat"], pb["lng"])
            variants = plan_route_variants(pa["lat"], pa["lng"], pb["lat"], pb["lng"], 18.0, wx, None, vessel=vessel, draft_m=14.5)
        seen = {}
        for label, route in variants.items():
            key = tuple(map(tuple, pts(route)))
            if key in seen:
                rows.append(dict(seen[key], label=label, duplicate_of=seen[key]["label"]))
                continue
            r = pts(route)
            ok50, bad50 = validate_route_land_safety(route)
            samples = _densify(r)
            s0, s1 = r[0], r[-1]
            outside = [(la, lo, w) for la, lo, w in samples
                       if gc_km(la, lo, s0[0], s0[1]) > PORT_ZONE_KM and gc_km(la, lo, s1[0], s1[1]) > PORT_ZONE_KM]
            inside = len(samples) - len(outside)
            on_land = [(la, lo, w) for la, lo, w in outside if pland.contains(shapely.Point(lo, la))]
            on_land_port = sum(1 for la, lo, w in samples if pland.contains(shapely.Point(lo, la))) - len(on_land)
            seg_cross = sum(1 for p1, p2 in zip(r, r[1:]) if gc_km(*p1, *s0) > PORT_ZONE_KM and gc_km(*p1, *s1) > PORT_ZONE_KM
                            and gc_km(*p2, *s0) > PORT_ZONE_KM and gc_km(*p2, *s1) > PORT_ZONE_KM
                            and pland.intersects(shapely.LineString([(p1[1], p1[0]), (p2[1], p2[0])])))
            clear = []
            if outside:
                parr = shapely.points([(lo, la) for la, lo, _ in outside])
                idx = tree.query_nearest(parr, all_matches=False)
                for pi, si in zip(idx[0], idx[1]):
                    la, lo, _ = outside[pi]
                    (x1, y1), (x2, y2) = seg_arr[si]
                    k = math.cos(math.radians(la))
                    ax_, ay, bx, by, px, py = x1 * k, y1, x2 * k, y2, lo * k, la
                    dx, dy = bx - ax_, by - ay
                    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax_) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
                    clear.append(math.hypot(px - (ax_ + t * dx), py - (ay + t * dy)) * 111.195)
            clear_all += clear
            depth_cov = sum(1 for la, lo, _ in samples[::5] if bathymetry.depth_m(la, lo) is not None) / max(1, len(samples[::5]))
            row = {"pair": f"{a}->{b}", "label": label, "duplicate_of": "", "km": round(path_km(r), 1),
                   "crossings_50m_production": len(bad50), "samples": len(samples), "samples_in_port_zones": inside,
                   "samples_on_10m_land_outside_port_zones": len(on_land),
                   "km_on_10m_land_outside_port_zones": round(sum(w for *_, w in on_land), 2),
                   "samples_on_10m_land_inside_port_zones": on_land_port, "segments_crossing_10m_land_open_water": seg_cross,
                   "on_land_positions": "; ".join(f"{la:.3f}N {lo:.3f}E" for la, lo, _ in on_land[:5]),
                   "min_clearance_km": round(min(clear), 2) if clear else None,
                   "p5_clearance_km": round(percentile(clear, 0.05), 1) if clear else None,
                   "median_clearance_km": round(percentile(clear, 0.5), 1) if clear else None,
                   "gebco_coverage": round(depth_cov, 3), "ne10_coverage": 1.0}
            seen[key] = row
            rows.append(row)
    exp["evidence"].append(write_csv("e3_geography.csv", rows))
    uniq = [r for r in rows if not r["duplicate_of"]]
    c50 = sum(r["crossings_50m_production"] for r in uniq)
    on10 = sum(r["samples_on_10m_land_outside_port_zones"] for r in uniq)
    exp["metrics"] = {"routes_checked": len(uniq), "labels_checked": len(rows), "crossings_50m": c50,
                      "samples_on_10m_land_outside_port_zones": on10,
                      "km_on_10m_land_outside_port_zones": round(sum(r["km_on_10m_land_outside_port_zones"] for r in uniq), 2),
                      "segments_crossing_10m_land_open_water": sum(r["segments_crossing_10m_land_open_water"] for r in uniq),
                      "samples_on_10m_land_inside_port_zones": sum(r["samples_on_10m_land_inside_port_zones"] for r in uniq),
                      "min_clearance_km": round(min(clear_all), 2), "p5_clearance_km": round(percentile(clear_all, 0.05), 1),
                      "median_clearance_km": round(percentile(clear_all, 0.5), 1),
                      "mean_gebco_coverage": round(statistics.mean(r["gebco_coverage"] for r in uniq), 3)}
    add_check(exp, "0 crossings with the production 1:50m mask", verdict(c50 == 0), 0, c50)
    add_check(exp, "0 samples on independent 1:10m land outside port zones", verdict(on10 == 0), 0,
              f"{on10} samples ({exp['metrics']['km_on_10m_land_outside_port_zones']} km)")
    add_check(exp, "verification against official hydrographic charts (ENC)", "NOT VALIDATED", "ENC / charted data",
              "no ENC or charted data accessible; GEBCO is a grid, not a chart")
    p = plt()
    fig, ax = p.subplots(1, 2, figsize=(11, 3.6))
    ax[0].hist([c for c in clear_all if c < 300], bins=60, color="#0072B2")
    ax[0].set_xlabel("distance to 1:10m coastline (km), outside port zones")
    ax[0].set_ylabel("route samples")
    ax[0].set_title("E3 Coastline clearance (samples < 300 km)")
    ax[1].bar(range(len(uniq)), [r["gebco_coverage"] * 100 for r in uniq], color="#009E73")
    ax[1].set_ylabel("% samples with GEBCO depth")
    ax[1].set_xlabel("distinct routes")
    ax[1].set_title("Bathymetry dataset coverage")
    exp["graphs"].append(savefig(fig, "e3_geography.png"))
    exp["limitations"] = ["Natural Earth 1:10m and 1:50m share a producer; agreement is a resolution check, not an "
                          "independent hydrographic survey.",
                          "Port approach zones (40 km) are excluded because both datasets end at generalised coastlines "
                          "where ports sit; the samples on land there are reported separately.",
                          "Clearance is computed in a local equirectangular projection (error < 1 % below 35 deg latitude)."]
    for r in uniq:
        if r["samples_on_10m_land_outside_port_zones"]:
            exp["findings"].append(f"{r['pair']} ({r['label']}): {r['samples_on_10m_land_outside_port_zones']} samples "
                                   f"({r['km_on_10m_land_outside_port_zones']} km) on Natural Earth 1:10m land outside port zones at "
                                   f"{r['on_land_positions']} - land present at 1:10m but not in the 1:50m mask used for routing.")
    exp["interpretation"] = (f"{len(uniq)} distinct tracks; {on10} open-water samples on 1:10m land; median clearance "
                             f"{exp['metrics']['median_clearance_km']} km, minimum {exp['metrics']['min_clearance_km']} km.")
    return finalize(exp)
