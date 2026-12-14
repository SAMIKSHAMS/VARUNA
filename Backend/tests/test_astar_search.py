"""
A* search (routing_engine/engine._search) on small, hand-built graphs - no coastline, weather,
cyclone or network data involved.

Every edge is far from any coast (clearance 10^6 km), outside piracy zones and without weather,
so its cost under every production profile is exactly its length. That makes the optimal path
checkable by hand and by an independent Dijkstra written here, separately from the engine.
Run:  python tests/test_astar_search.py   (from the Backend folder)
"""
import heapq
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routing_engine.engine import ROUTE_PROFILES, _search, haversine_km, heuristic_factor
from services.bathymetry import required_depth_m

FAR = [10 ** 6]                                      # clearance samples: no coastal-hazard cost
S_PT, D_PT = (0.0, 80.0), (0.0, 82.0)
# flow_w = 2.5 gives heuristic factor 0, i.e. A* reduces to plain Dijkstra
DIJKSTRA_PROFILE = dict(ROUTE_PROFILES["fastest"], flow_w=2.5)
PROFILES = dict(ROUTE_PROFILES, dijkstra=DIJKSTRA_PROFILE)


def gc(a, b):
    return haversine_km(a[0], a[1], b[0], b[1])


def build(nodes, links, entries, exits, direct=None, depth=None):
    """links / entries / exits: (u, v, length factor >= 1); depth: {(u, v): (out_min, in_min)}."""
    depth = depth or {}
    pos = dict(nodes, __S__=S_PT, __D__=D_PT)
    adj = {n: [] for n in nodes}
    edges = []                                        # (u, v, length, depth) for the reference Dijkstra
    for u, v, f in links:
        d, dep = gc(pos[u], pos[v]) * f, depth.get((u, v)) or depth.get((v, u))
        adj[u].append((v, d, FAR, 0.0, dep))
        adj[v].append((u, d, FAR, 0.0, dep))
        edges += [(u, v, d, dep), (v, u, d, dep)]
    ent, ext = [], []
    for v, f in entries:
        d = gc(S_PT, pos[v]) * f
        ent.append((v, d, FAR, 0.0, depth.get(("__S__", v))))
        edges.append(("__S__", v, d, depth.get(("__S__", v))))
    for u, f in exits:
        d = gc(pos[u], D_PT) * f
        ext.append((u, d, FAR, 0.0, depth.get((u, "__D__"))))
        edges.append((u, "__D__", d, depth.get((u, "__D__"))))
    dr = None
    if direct is not None:
        dr = (gc(S_PT, D_PT) * direct, FAR, 0.0, None)
        edges.append(("__S__", "__D__", dr[0], None))
    return {"nodes": nodes, "adj": adj}, ent, ext, dr, pos, edges


def run(graph, profile="recommended", draft_m=None):
    layer, ent, ext, dr, _, _ = graph
    return _search(layer, S_PT, D_PT, ent, ext, dr, PROFILES[profile], None, 18.0, draft_m=draft_m)


def names(graph, path):
    by_pos = {p: n for n, p in graph[4].items()}
    return [by_pos[tuple(p)] for p in path]


def _cost(graph, seq):
    lengths = {(u, v): d for u, v, d, _ in graph[5]}
    return sum(lengths[(u, v)] for u, v in zip(seq, seq[1:]))


def path_length(graph, path):
    return _cost(graph, names(graph, path))


def reference_dijkstra(graph, draft_m=None):
    """Independent shortest path over the same edges (cost = length), skipping too-shallow edges.
    The test graphs lie outside Malacca / Singapore, so only the open-water depth (out_min) applies."""
    out = {}
    for u, v, d, dep in graph[5]:
        if draft_m is not None and dep is not None and dep[0] < required_depth_m(draft_m):
            continue
        out.setdefault(u, []).append((v, d))
    dist, pq = {"__S__": 0.0}, [(0.0, "__S__")]
    while pq:
        du, u = heapq.heappop(pq)
        if u == "__D__":
            return du
        if du > dist[u]:
            continue
        for v, d in out.get(u, []):
            if du + d < dist.get(v, float("inf")):
                dist[v] = du + d
                heapq.heappush(pq, (du + d, v))
    return None


# S (0, 80) -> D (0, 82). A lies on the straight line, but its entry leg is long (factor 2.5):
#   S-A-D      ~389 km  fewest legs
#   S-B-C-D    ~258 km  optimal
#   S-E-A-D    ~291 km
#   S-E-D      ~622 km
DIAMOND = ({"A": (0.0, 81.0), "B": (0.5, 80.7), "C": (0.5, 81.3), "E": (-0.5, 81.0)},
           [("B", "C", 1.0), ("C", "A", 1.0), ("E", "A", 1.0)],
           [("A", 2.5), ("B", 1.0), ("E", 1.0)],
           [("A", 1.0), ("C", 1.0), ("E", 4.0)])


def test_cheapest_path_not_fewest_legs():
    g = build(*DIAMOND)
    for prof in PROFILES:
        path = run(g, prof)
        assert names(g, path) == ["__S__", "B", "C", "__D__"], (prof, names(g, path))
        assert abs(path_length(g, path) - reference_dijkstra(g)) < 1e-6, prof
    assert abs(_cost(g, ["__S__", "A", "__D__"]) - 389.2) < 1.0      # the hand-computed alternatives
    assert abs(reference_dijkstra(g) - 258.0) < 1.0


def test_zero_heuristic_is_dijkstra():
    assert heuristic_factor(DIJKSTRA_PROFILE) == 0.0
    for name, p in ROUTE_PROFILES.items():
        assert 0.0 < heuristic_factor(p) <= 1.0, name
    g = build(*DIAMOND)
    assert names(g, run(g, "dijkstra")) == names(g, run(g, "recommended"))


def test_unreachable_destination_returns_none():
    nodes, links, entries, _ = DIAMOND
    g = build(nodes, links, entries, exits=[])                       # no node connects to D
    for prof in PROFILES:
        assert run(g, prof) is None, prof
    g = build(nodes, links, entries=[], exits=[("A", 1.0)])          # nothing leaves S
    assert run(g) is None


def test_direct_leg_used_only_when_cheapest():
    g = build(*DIAMOND, direct=1.0)
    assert names(g, run(g)) == ["__S__", "__D__"]
    g = build(*DIAMOND, direct=3.0)                                  # 667 km: longer than S-B-C-D
    assert names(g, run(g)) == ["__S__", "B", "C", "__D__"]


def test_shallow_edge_skipped_only_for_deep_draft():
    shallow = required_depth_m(14.5) - 1.0                           # too shallow for 14.5 m, enough for 10 m
    assert required_depth_m(10.0) < shallow
    g = build(*DIAMOND, depth={("B", "C"): (shallow, float("inf"))})
    assert names(g, run(g)) == ["__S__", "B", "C", "__D__"]          # no draft given: depth not applied
    assert names(g, run(g, draft_m=10.0)) == ["__S__", "B", "C", "__D__"]
    path = run(g, draft_m=14.5)
    assert names(g, path) == ["__S__", "E", "A", "__D__"], names(g, path)
    assert abs(path_length(g, path) - reference_dijkstra(g, draft_m=14.5)) < 1e-6


def test_matches_reference_dijkstra_on_random_graphs():
    rng = random.Random(20261214)
    checked = unreachable = 0
    for _ in range(60):
        nodes = {f"N{i}": (round(rng.uniform(-1.5, 1.5), 4), round(rng.uniform(80.2, 81.8), 4)) for i in range(9)}
        keys = sorted(nodes)
        links = [(a, b, rng.uniform(1.0, 2.0)) for i, a in enumerate(keys) for b in keys[i + 1:] if rng.random() < 0.3]
        entries = [(k, rng.uniform(1.0, 2.0)) for k in keys if rng.random() < 0.3]
        exits = [(k, rng.uniform(1.0, 2.0)) for k in keys if rng.random() < 0.3]
        g = build(nodes, links, entries, exits)
        ref = reference_dijkstra(g)
        for prof in PROFILES:
            path = run(g, prof)
            if ref is None:
                assert path is None, prof
                continue
            seq = names(g, path)
            assert seq[0] == "__S__" and seq[-1] == "__D__" and len(set(seq)) == len(seq), (prof, seq)
            assert abs(path_length(g, path) - ref) < 1e-6, (prof, path_length(g, path), ref)
        checked += ref is not None
        unreachable += ref is None
    assert checked >= 30 and unreachable >= 1, (checked, unreachable)  # both cases really exercised


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"[PASS] {t.__name__}")
    print(f"ALL {len(tests)} A* SEARCH TESTS PASSED")
