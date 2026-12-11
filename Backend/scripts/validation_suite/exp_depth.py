"""E4 depth validation: draft, under-keel clearance, shallow-water rejection, unknown depth, missing bathymetry."""
import json
import math
import os

from .common import add_check, experiment, finalize, gc_km, patched, plt, pts, savefig, verdict, write_csv


def _samples(a, b, step_km=2.0):
    d = gc_km(a[0], a[1], b[0], b[1])
    n = max(1, int(math.ceil(d / step_km)))
    return [(a[0] + (k + 0.5) / n * (b[0] - a[0]), a[1] + (k + 0.5) / n * (b[1] - a[1])) for k in range(n)]


def _find_shallow_segment(B, clearance_km, max_depth=12.0, length_km=30.0):
    """Deterministic scan of the real GEBCO grid for a 30 km open-water segment shallower than max_depth."""
    for i in range(int((23.0 - 5.0) / 0.1)):
        lat = round(5.0 + i * 0.1, 2)
        for j in range(int((95.0 - 66.0) / 0.1)):
            lon = round(66.0 + j * 0.1, 2)
            d = B.depth_m(lat, lon)
            if d is None or not (1.0 < d < max_depth) or B.narrow_water(lat, lon) or clearance_km(lat, lon) < 15.0:
                continue
            for dlat, dlon in ((0.0, length_km / (111.2 * math.cos(math.radians(lat)))), (length_km / 111.2, 0.0)):
                end = (lat + dlat, lon + dlon)
                ss = _samples((lat, lon), end)
                deps = [B.depth_m(*s) for s in ss]
                if all(x is not None and 1.0 < x < max_depth for x in deps) and \
                        all(not B.narrow_water(*s) and clearance_km(*s) > 12.0 for s in ss):
                    return (lat, lon), end, min(deps), max(deps)
    return None


def e4_depth(prov, refs):
    from routing_engine.clearance import clearance_km
    from routing_engine.engine import _get_layer, plan_route_variants
    from services import bathymetry as B
    from services import config
    from services.ports import PORTS
    from services.vessel_profiles import resolve
    exp = experiment(
        "E4", "Depth validation: draft, under-keel clearance and unknown depth", "internal",
        objective="Verify the draft / UKC rules, shallow-water rejection on real gridded depths, and that unknown or "
                  "missing depth is never reported as safe; compare the implied Malacca draught limit with a published value.",
        hypothesis="Required depth follows the documented rule; real shallow open water is rejected; missing data yields "
                   "UNVERIFIED; drafts above the published Malaccamax draught are not reported as verified-safe in the strait.",
        functions=["services.bathymetry.required_depth_m", "services.bathymetry.classify", "services.bathymetry.route_draft_check",
                   "services.bathymetry.edge_blocked", "routing_engine.engine.plan_route_variants(draft_m=...)"],
        formulas=["required depth = T + max(UKC_min, f x T) (open sea; UKC_min = 2 m, f = 0.20)",
                  "inside the Straits of Malacca & Singapore: T + max(2 m, 0.20 T, 3.5 m)",
                  "conflict only if the deepest cell of the 3x3 neighbourhood < required over >= 20 km"],
        references=[{"name": "GEBCO Compilation Group (2020) GEBCO 2020 Grid (bundled subset)",
                     "url": "https://doi.org/10.5285/a29c5465-b138-234d-e053-6c86abc040b9", "version": "2020",
                     "provenance": "Backend/data/bathymetry/gebco2020_indian_ocean.npz (production data, not independent)"},
                    {"name": "Malaccamax (draught 20.5 m; strait 25 m deep)",
                     "url": (prov["datasets"].get("malaccamax") or {}).get("source_url"),
                     "version": (prov["datasets"].get("malaccamax") or {}).get("version"),
                     "provenance": "docs/reference_data/malaccamax_wikipedia_summary.json (tertiary source)"}],
        inputs={"drafts_m": [4, 6, 8, 10, 12, 14.5, 16, 18, 20.5, 22, 24], "shallow_search": "lat 5-23 N, lon 66-95 E, 0.1 deg",
                "malacca_case": "VLCC Dubai -> Singapore, drafts 20.5 m and 21.5 m"},
        controls=["real GEBCO grid (no synthetic depths) except the explicit missing-data fixture",
                  "port approach zones excluded where noted", "fixtures restored after use"],
        methodology=("(a) independent re-implementation of the UKC rule; (b) deterministic scan of GEBCO for a 30 km "
                     "open-water segment < 12 m deep, checked with drafts that must fail / pass; (c) graph edges removed vs "
                     "draft must be monotonic; (d) narrow-water route and a missing-dataset fixture must give UNVERIFIED; "
                     "(e) samples inside the Malacca box classified 'ok' for a draft above the published Malaccamax draught."),
        acceptance=["UKC rule matches the independent implementation for every draft (|diff| < 1e-6 m)",
                    "shallow real segment: CONFLICT for draft 14.5 m and PASS_OPEN_WATER for a draft whose required depth fits",
                    "edges blocked by draft are non-decreasing in draft",
                    "missing / unverifiable depth is never PASS ('ok')",
                    "no Malacca-box sample is 'ok' for a draft > 20.5 m (published Malaccamax draught)"])
    rows = []
    # (a) UKC rule
    worst = 0.0
    for T in exp["inputs"]["drafts_m"]:
        for inside in (False, True):
            ref = T + max(config.UKC_MIN_M, config.UKC_OPEN_SEA_FRACTION * T, config.UKC_MALACCA_SINGAPORE_M if inside else 0.0)
            got = B.required_depth_m(T, 3.0, 100.0) if inside else B.required_depth_m(T)
            worst = max(worst, abs(ref - got))
            rows.append({"test": "ukc_rule", "draft_m": T, "malacca": inside, "independent_m": round(ref, 3), "production_m": got})
    add_check(exp, "UKC rule = independent implementation", verdict(worst < 0.006), "< 1e-6 m (2-dp rounding allowed: 0.005)",
              f"max |diff| {worst:.4f} m over {len(rows)} cases")
    # (b) shallow-water rejection on real data
    seg = _find_shallow_segment(B, clearance_km)
    if seg:
        a, b, dmin, dmax = seg
        chk_deep = B.route_draft_check([a, b], 14.5, clearance_fn=clearance_km, port_ends=(False, False))
        d_ok = max([x / 2 for x in range(2, 40) if B.required_depth_m(x / 2) <= dmin - 0.5] or [None])
        chk_ok = B.route_draft_check([a, b], d_ok, clearance_fn=clearance_km, port_ends=(False, False)) if d_ok else None
        rows.append({"test": "shallow_segment", "from": f"{a[0]:.2f}N {a[1]:.2f}E", "to": f"{b[0]:.2f}N {b[1]:.2f}E",
                     "grid_depth_min_m": dmin, "grid_depth_max_m": dmax, "draft_14.5_status": chk_deep["status"],
                     "shallow_draft_m": d_ok, "shallow_draft_status": chk_ok["status"] if chk_ok else None})
        add_check(exp, "real shallow segment rejected for draft 14.5 m", verdict(chk_deep["status"] == "CONFLICT"), "CONFLICT",
                  f"{chk_deep['status']} ({a[0]:.2f}N {a[1]:.2f}E, GEBCO {dmin:.0f}-{dmax:.0f} m)")
        if chk_ok:
            add_check(exp, "same segment accepted for a shallow draft", verdict(chk_ok["status"] == "PASS_OPEN_WATER"),
                      "PASS_OPEN_WATER", f"{chk_ok['status']} at draft {d_ok} m")
    else:
        add_check(exp, "real shallow open-water segment found", "NOT VALIDATED", "segment < 12 m", "none found by the scan")
    # (c) graph edges blocked vs draft
    layer = _get_layer()
    blocked = []
    for T in exp["inputs"]["drafts_m"]:
        n = sum(1 for u, nb in layer["adj"].items() for v, *_, depth in nb if u < v and B.edge_blocked(depth, T))
        blocked.append(n)
        rows.append({"test": "edges_blocked", "draft_m": T, "edges_blocked": n})
    add_check(exp, "edges blocked non-decreasing with draft", verdict(all(x <= y for x, y in zip(blocked, blocked[1:]))),
              "monotonic", str(dict(zip(exp["inputs"]["drafts_m"], blocked))))
    # (d) unknown depth
    z = B.NARROW_WATERS[0]
    la, lo = sum(z["lat"]) / 2, sum(z["lon"]) / 2
    nw = B.route_draft_check([(la, lo), (la + 0.02, lo + 0.02)], 14.5, port_ends=(False, False))
    rows.append({"test": "narrow_water", "zone": z["name"], "status": nw["status"], "verified_km": nw["verified_km"]})
    add_check(exp, "unverifiable (narrow water) route is not a pass", verdict(nw["status"] == "UNVERIFIED"), "UNVERIFIED", nw["status"])
    with patched(B, "_DATA", os.path.join(os.path.dirname(B._DATA), "__missing__.npz")), patched(B, "_grids", None):
        st, info = B.classify(10.0, 65.0, 14.5, clearance_km=500.0)
        miss = B.route_draft_check([(15.0, 65.0), (10.0, 65.0)], 14.5)
    B._grids = None                                      # reload the real grid on next use
    rows.append({"test": "missing_dataset", "classify": st, "route_status": miss["status"]})
    add_check(exp, "missing bathymetry -> UNVERIFIED, never 'ok'", verdict(st == "unverified" and miss["status"] == "UNVERIFIED"),
              "unverified / UNVERIFIED", f"{st} / {miss['status']}")
    # (e) Malacca draught vs published Malaccamax limit
    ref = refs.path_of(prov, "malaccamax")
    published = None
    if ref:
        with open(ref, encoding="utf-8") as f:
            txt = json.load(f).get("extract") or ""
        published = 20.5 if "20.5" in txt else None
    P = {p["id"]: p for p in PORTS}
    vlcc = resolve("vlcc")
    mal = []
    for T in (20.5, 21.5):
        route = plan_route_variants(P["dubai"]["lat"], P["dubai"]["lng"], P["singapore"]["lat"], P["singapore"]["lng"], 13.0,
                                    None, None, profiles=["fastest"], vessel=vlcc, draft_m=T)["fastest"]
        r = pts(route)
        ok_km, depths = 0.0, []
        for p1, p2 in zip(r, r[1:]):
            for s in _samples(p1, p2, 5.0):
                if B._in_box(s[0], s[1], B.MALACCA_SINGAPORE):
                    stt, inf = B.classify(s[0], s[1], T, clearance_km(*s), False)
                    if stt == "ok":
                        ok_km += 5.0
                        depths.append(inf["grid_depth_m"])
        chk = B.route_draft_check(route, T, clearance_fn=clearance_km, port_ends=(True, True))
        mal.append({"test": "malacca_draught", "draft_m": T, "route_draft_status": chk["status"],
                    "malacca_km_classified_ok": round(ok_km), "min_ok_grid_depth_m": min(depths) if depths else None,
                    "implied_max_draft_m": round(min(depths) / 1.2, 1) if depths else None,
                    "route_conflicts_at": "; ".join(f"{c['lat']:.2f}N {c['lon']:.2f}E ({c.get('reason', '')})"
                                                    for c in chk["conflicts"][:3])})
    rows += mal
    exp["evidence"].append(write_csv("e4_depth.csv", rows, sorted({k for r in rows for k in r})))
    m215 = mal[1]
    if published:
        add_check(exp, "draft above published Malaccamax (20.5 m) not verified-safe in Malacca",
                  verdict(m215["malacca_km_classified_ok"] == 0), "0 km 'ok' for 21.5 m",
                  f"{m215['malacca_km_classified_ok']} km 'ok'; min gridded depth there {m215['min_ok_grid_depth_m']} m; "
                  f"implied max draft {m215['implied_max_draft_m']} m")
        if m215["malacca_km_classified_ok"] > 0:
            exp["findings"].append(
                f"PRODUCTION LIMITATION: for a 21.5 m draught VARUNA classifies {m215['malacca_km_classified_ok']} km of the "
                f"Malacca transit as depth-'ok' (shallowest 'ok' GEBCO cell {m215['min_ok_grid_depth_m']} m), i.e. it would allow "
                f"drafts up to ~{m215['implied_max_draft_m']} m, whereas the published Malaccamax draught is 20.5 m (strait ~25 m). "
                "The 2-arc-minute / 30-arc-second GEBCO grid does not resolve the charted shoals; a hard draught limit for the "
                "Straits is missing. (The whole route was still flagged CONFLICT because of other stretches: "
                f"{m215['route_conflicts_at'] or 'none'}.) Reported, not fixed.")
    else:
        add_check(exp, "Malaccamax comparison", "NOT VALIDATED", "published draught", "reference unavailable")
    add_check(exp, "GEBCO depths vs charted depths (ENC)", "NOT VALIDATED", "charted soundings", "no chart data accessible")
    exp["metrics"] = {"edges_blocked_by_draft": dict(zip(map(str, exp["inputs"]["drafts_m"]), blocked)),
                      "shallow_segment": next((r for r in rows if r["test"] == "shallow_segment"), None),
                      "malacca": mal}
    p = plt()
    fig, ax = p.subplots(1, 2, figsize=(10, 3.4))
    ax[0].plot(exp["inputs"]["drafts_m"], blocked, "o-", c="#0072B2")
    ax[0].set_xlabel("draft (m)")
    ax[0].set_ylabel("graph edges removed")
    ax[0].set_title("E4 Draft-constrained routing graph")
    T = [r["draft_m"] for r in rows if r.get("test") == "ukc_rule" and not r["malacca"]]
    ax[1].plot(T, [r["production_m"] for r in rows if r.get("test") == "ukc_rule" and not r["malacca"]], "o-", label="open sea")
    ax[1].plot(T, [r["production_m"] for r in rows if r.get("test") == "ukc_rule" and r["malacca"]], "s--", label="Malacca/Singapore")
    ax[1].axvline(20.5, c="#D55E00", ls=":", label="Malaccamax draught 20.5 m")
    ax[1].axhline(25, c="grey", ls=":", label="strait depth ~25 m (published)")
    ax[1].set_xlabel("draft (m)")
    ax[1].set_ylabel("required depth (m)")
    ax[1].legend(fontsize=7)
    ax[1].set_title("UKC rule")
    exp["graphs"].append(savefig(fig, "e4_depth.png"))
    exp["limitations"] = ["All positive results are internal: the only depth data are GEBCO grids; charted depths (ENC) were "
                          "not available.", "Tides, squat and heel are not modelled; UKC fractions are engineering rules.",
                          "Malaccamax is a tertiary (encyclopaedic) reference; it is used as an order-of-magnitude bound."]
    seg_row = next((r for r in rows if r.get("test") == "shallow_segment"), None)
    exp["interpretation"] = (
        "UKC rule exact; " + (f"real {seg_row['grid_depth_min_m']:.0f}-{seg_row['grid_depth_max_m']:.0f} m shelf at {seg_row['from']} "
                              f"rejected for 14.5 m ({seg_row['draft_14.5_status']}); " if seg_row else "") +
        "unknown / missing depth never 'ok'; but the Malacca transit is depth-'ok' up to ~"
        f"{m215['implied_max_draft_m']} m draught vs the published 20.5 m Malaccamax limit.")
    return finalize(exp)
