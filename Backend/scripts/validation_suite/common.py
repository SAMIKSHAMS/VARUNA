"""Shared paths, experiment records, independent geodesy, CSV/figure helpers and validation fixtures."""
import csv
import json
import math
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone

BACKEND = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPO = os.path.dirname(BACKEND)
DOCS = os.path.join(REPO, "docs")
EVID_VAL = os.path.join(DOCS, "evidence", "validation")
EVID_GRAPHS = os.path.join(DOCS, "evidence", "graphs")
REF_DIR = os.path.join(DOCS, "reference_data")
ARCHIVE_DIR = os.path.join(DOCS, "archive")
RAW_CACHE = os.path.join(BACKEND, "data", "cache", "validation_raw")      # git-ignored raw downloads
for _d in (EVID_VAL, EVID_GRAPHS, REF_DIR, RAW_CACHE):
    os.makedirs(_d, exist_ok=True)
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

SEED = 20261207
# Fixed departure for every DEMO / offline experiment (determinism; DEMO weather is time-independent)
FIXED_DEPARTURE = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
FIXED_EPOCH = FIXED_DEPARTURE.timestamp()
STATUSES = ("PASS", "FAIL", "NOT VALIDATED")
CATEGORIES = {
    "algorithm": "Algorithm correctness",
    "internal": "Internal model consistency",
    "simulation": "Simulation-based validation",
    "external": "Independent external benchmarking",
    "real_world": "Real-world validation (observations)",
}


def rel(path):
    return os.path.relpath(path, REPO).replace("\\", "/")


# ------------------------------------------------------------------ experiment records

def experiment(eid, title, category, *, objective, hypothesis, functions, formulas, references, inputs, controls,
               methodology, acceptance):
    """Create an experiment record. Acceptance criteria are fixed HERE, before any evaluation runs."""
    return {"id": eid, "title": title, "category": category, "category_label": CATEGORIES[category],
            "objective": objective, "hypothesis": hypothesis, "functions": functions, "formulas": formulas,
            "references": references, "inputs": inputs, "controlled_variables": controls,
            "methodology": methodology, "acceptance_criteria": acceptance,
            "acceptance_defined_at_utc": datetime.now(timezone.utc).isoformat(),
            "checks": [], "metrics": {}, "evidence": [], "graphs": [], "limitations": [], "findings": [],
            "interpretation": "", "status": None, "runtime_s": None}


def add_check(exp, name, status, expected, actual, detail=""):
    assert status in STATUSES, status
    exp["checks"].append({"check": name, "status": status, "expected": str(expected), "actual": str(actual),
                          "detail": str(detail)})
    print(f"    [{status}] {name}: {actual}")
    return status


def verdict(ok):
    return "PASS" if ok else "FAIL"


def finalize(exp):
    s = [c["status"] for c in exp["checks"]]
    exp["status"] = "FAIL" if "FAIL" in s else ("PASS" if "PASS" in s else "NOT VALIDATED")
    exp["validated_scope"] = sorted({c["check"] for c in exp["checks"] if c["status"] == "PASS"})
    exp["not_validated_scope"] = sorted({c["check"] for c in exp["checks"] if c["status"] == "NOT VALIDATED"})
    return exp


# ------------------------------------------------------------------ independent geodesy (not production code)

R_EARTH_KM = 6371.0088          # IUGG mean Earth radius


def gc_km(lat1, lon1, lat2, lon2):
    """Great-circle distance, spherical law of haversines (independent implementation)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH_KM * math.asin(min(1.0, math.sqrt(a)))


def vincenty_km(lat1, lon1, lat2, lon2, max_iter=200):
    """WGS84 ellipsoidal distance (Vincenty 1975 inverse). Returns (km, initial azimuth deg) or (None, None)."""
    a, f = 6378137.0, 1 / 298.257223563
    b = (1 - f) * a
    L = math.radians(lon2 - lon1)
    U1, U2 = math.atan((1 - f) * math.tan(math.radians(lat1))), math.atan((1 - f) * math.tan(math.radians(lat2)))
    sU1, cU1, sU2, cU2 = math.sin(U1), math.cos(U1), math.sin(U2), math.cos(U2)
    lam = L
    for _ in range(max_iter):
        sl, cl = math.sin(lam), math.cos(lam)
        ss = math.sqrt((cU2 * sl) ** 2 + (cU1 * sU2 - sU1 * cU2 * cl) ** 2)
        if ss == 0:
            return 0.0, 0.0
        cs = sU1 * sU2 + cU1 * cU2 * cl
        sig = math.atan2(ss, cs)
        sa = cU1 * cU2 * sl / ss
        c2a = 1 - sa ** 2
        c2sm = cs - 2 * sU1 * sU2 / c2a if c2a else 0.0
        C = f / 16 * c2a * (4 + f * (4 - 3 * c2a))
        lp = lam
        lam = L + (1 - C) * f * sa * (sig + C * ss * (c2sm + C * cs * (-1 + 2 * c2sm ** 2)))
        if abs(lam - lp) < 1e-12:
            break
    else:
        return None, None
    u2 = c2a * (a * a - b * b) / (b * b)
    A = 1 + u2 / 16384 * (4096 + u2 * (-768 + u2 * (320 - 175 * u2)))
    B = u2 / 1024 * (256 + u2 * (-128 + u2 * (74 - 47 * u2)))
    ds = B * ss * (c2sm + B / 4 * (cs * (-1 + 2 * c2sm ** 2) - B / 6 * c2sm * (-3 + 4 * ss ** 2) * (-3 + 4 * c2sm ** 2)))
    s = b * A * (sig - ds)
    az = math.degrees(math.atan2(cU2 * math.sin(lam), cU1 * sU2 - sU1 * cU2 * math.cos(lam))) % 360
    return s / 1000.0, az


def path_km(points):
    return sum(gc_km(a[0], a[1], b[0], b[1]) for a, b in zip(points, points[1:]))


def pts(route):
    return [(p["lat"], p["lon"]) if isinstance(p, dict) else (p[0], p[1]) for p in route]


# ------------------------------------------------------------------ output helpers

def write_csv(name, rows, fields=None):
    path = os.path.join(EVID_VAL, name)
    fields = fields or (list(rows[0].keys()) if rows else ["empty"])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()})
    return rel(path)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, default=str)


def plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as p
    p.rcParams.update({"figure.dpi": 110, "font.size": 9, "axes.grid": True, "grid.alpha": 0.3,
                       "axes.spines.top": False, "axes.spines.right": False, "savefig.bbox": "tight"})
    return p


def savefig(fig, name):
    path = os.path.join(EVID_GRAPHS, name)
    fig.savefig(path, dpi=130)
    import matplotlib.pyplot as p
    p.close(fig)
    return rel(path)


def stats(errors):
    """MAE, RMSE, bias for a list of (forecast - observation) errors."""
    n = len(errors)
    if not n:
        return {"n": 0, "mae": None, "rmse": None, "bias": None}
    return {"n": n, "mae": sum(abs(e) for e in errors) / n, "rmse": math.sqrt(sum(e * e for e in errors) / n),
            "bias": sum(errors) / n}


def percentile(vals, q):
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return v[lo] if lo == hi else v[lo] + (v[hi] - v[lo]) * (k - lo)


# ------------------------------------------------------------------ validation fixtures (restored afterwards)

@contextmanager
def demo_mode(on=True):
    """Toggle DEMO_MODE (synthetic, deterministic weather) for this process only."""
    from services import config
    old = config.DEMO_MODE, config.DEMO_CYCLONE_MODE
    config.DEMO_MODE = on
    config.DEMO_CYCLONE_MODE = on or old[1]
    try:
        yield
    finally:
        config.DEMO_MODE, config.DEMO_CYCLONE_MODE = old


@contextmanager
def patched(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)


class Timer:
    def __enter__(self):
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *a):
        self.s = time.perf_counter() - self.t0
