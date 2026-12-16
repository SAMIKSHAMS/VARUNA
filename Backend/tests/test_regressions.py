"""
Regression tests for the production-hardening pass (offline: providers are mocked, routes use DEMO_MODE).

Covers: missing coastline / depth data, land-crossing routes, under-keel clearance, partial cyclone
provider failures, weather provider failures and secret redaction, stale-cache classification,
speed changes during a voyage, dynamic rerouting metrics (cyclone and weather-only hazards),
anti-oscillation, A* heuristic admissibility, vessel-threshold validation and the module renames.
Run:  python tests/test_regressions.py   (from the Backend folder)
"""
import importlib
import importlib.util
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from routes.schemas import RouteRequest
from routing_engine import land_mask
from routing_engine.land_mask import LandMaskUnavailable, validate_route_land_safety
from services import bathymetry, config, net
from services import cyclone_crosscheck as X
from services import cyclone_service as C
from services import weather_service as W
from services.routing_service import NoNavigableRoute, calculate_route, select_routes
from services.vessel_profiles import VesselError, resolve
from services.voyage_monitor import _same_track, monitor_voyage

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(BACKEND)
_TMP = tempfile.mkdtemp(prefix="varuna_regr_")
W.FC_DISK_CACHE = os.path.join(_TMP, "fc.pkl")          # never touch the real caches
C.DISK_CACHE = os.path.join(_TMP, "cy.json")
C._demo_scenario = lambda now: []                       # only the cyclones each test injects
X._cache["checked"] = time.time() + 10 ** 6             # no background cross-check downloads
_REAL_GET = net._session.get


def _no_network(*a, **k):
    raise AssertionError("unexpected network call in an offline test")


class Resp:
    def __init__(self, status, payload=None):
        self.status_code, self._payload, self.headers, self.text = status, payload, {}, str(payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} error", response=self)


# ------------------------------------------------------------------ coastline / land mask

def test_missing_coastline_fails_safely():
    orig = config.LAND_MASK_PATH
    try:
        for name, content in (("missing.json", None), ("empty.json", '{"type": "FeatureCollection", "features": []}'),
                              ("broken.json", "{not json")):
            path = os.path.join(_TMP, name)
            if content is not None:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            config.LAND_MASK_PATH = path
            land_mask.reset_cache()
            assert not land_mask.available(), name
            try:   # a segment straight across India must never be reported as water-only
                validate_route_land_safety([{"lat": 18.93, "lon": 72.85}, {"lat": 13.08, "lon": 80.30}])
                raise AssertionError(f"{name}: route validated without a coastline")
            except LandMaskUnavailable:
                pass
    finally:
        config.LAND_MASK_PATH = orig
        land_mask.reset_cache()
    assert land_mask.available()


def test_land_crossing_route_rejected():
    ok, bad = validate_route_land_safety([{"lat": 18.93, "lon": 72.85}, {"lat": 13.08, "lon": 80.30}])
    assert not ok and bad and bad[0]["segment_index"] == 0

    def cand(cid, eta, land_ok):
        return {"id": cid, "profiles": [cid], "entry": {
            "eta_hours": eta, "cost_usd": 1000.0 * eta, "route_risk_score": 10.0, "hazard_exposure_risk_hours": 0.0,
            "fuel_tons": eta, "draft_status": "PASS_OPEN_WATER", "max_cyclone_risk": 0.0, "land_ok": land_ok}}
    try:
        select_routes([cand("C1", 10, False), cand("C2", 12, False)])
        raise AssertionError("land-crossing candidates were labelled")
    except NoNavigableRoute:
        pass
    # the faster land-crossing candidate is never picked, not even as a fallback
    slots, report = select_routes([cand("C1", 10, False), cand("C2", 20, True)])
    assert all(c["id"] == "C2" for c in slots.values())
    assert "crosses the land mask" in report["candidates"][0]["infeasible_reasons"]


# ------------------------------------------------------------------ depth / under-keel clearance

def test_missing_depth_dataset_is_unknown_not_safe():
    orig_data, orig_grids = bathymetry._DATA, bathymetry._grids
    try:
        bathymetry._DATA, bathymetry._grids = os.path.join(_TMP, "missing.npz"), None
        assert not bathymetry.available()
        status, info = bathymetry.classify(10.0, 65.0, 14.5, clearance_km=500.0)
        assert status == "unverified" and info["reason"] == "no bathymetry data"
        chk = bathymetry.route_draft_check([(15.0, 65.0), (10.0, 65.0)], 14.5)
        assert chk["status"] == "UNVERIFIED" and chk["verified_km"] == 0.0
    finally:
        bathymetry._DATA, bathymetry._grids = orig_data, orig_grids


def test_insufficient_under_keel_clearance():
    orig = bathymetry.depth_m, bathymetry.deepest_neighbour_m
    route = [(15.0, 65.0), (10.0, 65.0)]                 # open Arabian Sea, ~556 km
    try:
        bathymetry.depth_m = bathymetry.deepest_neighbour_m = lambda lat, lon: 15.0
        chk = bathymetry.route_draft_check(route, 14.5, clearance_fn=lambda la, lo: 500.0, port_ends=(False, False))
        assert chk["required_depth_open_sea_m"] == 17.4       # 14.5 + max(2.0, 20 % x 14.5)
        assert chk["status"] == "CONFLICT" and chk["conflicts"]
        bathymetry.depth_m = bathymetry.deepest_neighbour_m = lambda lat, lon: 40.0
        chk = bathymetry.route_draft_check(route, 14.5, clearance_fn=lambda la, lo: 500.0, port_ends=(False, False))
        assert chk["status"] == "PASS_OPEN_WATER" and chk["verified_fraction"] == 1.0
    finally:
        bathymetry.depth_m, bathymetry.deepest_neighbour_m = orig
    # a route that cannot be verified anywhere (narrow water) is UNVERIFIED, never a pass
    z = bathymetry.NARROW_WATERS[0]
    la, lo = sum(z["lat"]) / 2, sum(z["lon"]) / 2
    chk = bathymetry.route_draft_check([(la, lo), (la + 0.01, lo + 0.01)], 14.5, port_ends=(False, False))
    assert chk["status"] == "UNVERIFIED", chk["status"]
    # port registry depth below draft + port UKC is flagged even when draft < depth
    chk = bathymetry.route_draft_check(route, 14.5, port_ends=(False, False), ports=[{"name": "P", "depth_m": 15.0}])
    pc = chk["port_depth_checks"][0]
    assert pc["insufficient_ukc"] and not pc["exceeds"] and pc["required_depth_m"] == 15.95


# ------------------------------------------------------------------ cyclone provider (partial failures)

def _ring(lat, lon, r_deg, n=24):
    import math
    pts = [[lon + r_deg * math.cos(2 * math.pi * k / n), lat + r_deg * math.sin(2 * math.pi * k / n)] for k in range(n)]
    return pts + [pts[0]]


def test_partial_cyclone_provider_failure_keeps_storms():
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    label = now.strftime("%d/%m %H:%M")
    events = {"type": "FeatureCollection", "features": [
        {"geometry": {"type": "Point", "coordinates": [lon, lat]},
         "properties": {"eventid": eid, "episodeid": 1, "iscurrent": "true", "name": name,
                        "todate": now.replace(tzinfo=None).isoformat(), "severitydata": {"severity": 120.0}}}
        for eid, name, lat, lon in ((1, "TC ALPHA", 12.0, 88.0), (2, "TC BRAVO", 8.0, 70.0))]}
    failing = {"eid": 2}

    def handler(url, params=None, timeout=None):
        params = params or {}
        if "getgeometry" not in url:
            return Resp(200, events)
        eid = int(params["eventid"])
        if eid == failing["eid"]:
            return Resp(503, {"error": "busy"})
        lat, lon = (12.0, 88.0) if eid == 1 else (8.0, 70.0)
        return Resp(200, {"features": [{"geometry": {"type": "Polygon", "coordinates": [_ring(lat, lon, 1.5)]},
                                        "properties": {"featuretype": "WindRadii", "polygonlabel": label,
                                                       "Class": "Poly_Green"}}]})
    demo = config.DEMO_MODE
    try:
        config.DEMO_MODE = False
        net._session.get = handler
        net.reset(C.SOURCE)
        C._live.update(checked_at=0.0, fetched_at=0.0, cyclones=[], error=None, failed_events=[], incomplete=False)
        C.refresh_live(force=True)
        by = {c["name"]: c for c in C.get_active_cyclones()}
        assert set(by) == {"TC ALPHA", "TC BRAVO"}, set(by)                 # nothing silently dropped
        assert by["TC ALPHA"]["data_quality"] == "complete"
        assert by["TC BRAVO"]["data_quality"] == "assumed_radius"
        assert by["TC BRAVO"]["track"][0]["r34_km"] == config.CYCLONE_ASSUMED_R34_KM
        assert C.risk_at(by["TC BRAVO"], 8.0, 72.0, time.time())[0] > 0      # still a hazard
        st = C.hazard_status()
        assert st["incomplete"] and st["mode"] == "DEGRADED", st["mode"]
        assert st["failed_events"][0]["event_id"] == "2" and st["failed_events"][0]["fallback"] == "assumed_radius"
        # next refresh: ALPHA's geometry fails -> its previous geometry is reused and labelled cached
        failing["eid"] = 1
        net.reset(C.SOURCE)
        C.refresh_live(force=True)
        by = {c["name"]: c for c in C.get_active_cyclones()}
        assert by["TC ALPHA"]["data_quality"] == "cached_geometry" and by["TC ALPHA"]["source"] == "cached_gdacs"
        assert by["TC BRAVO"]["data_quality"] == "complete"
        assert C.public_view(by["TC ALPHA"])["data_quality"] == "cached_geometry"
    finally:
        config.DEMO_MODE = demo
        net._session.get = _REAL_GET
        net.reset(C.SOURCE)
        C._live.update(checked_at=0.0, fetched_at=0.0, cyclones=[], error=None, failed_events=[], incomplete=False)


# ------------------------------------------------------------------ weather provider

def _series_item(kind, hours=240):
    t0 = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    times = [(t0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(hours)]
    if kind == "marine":
        h = {"time": times, "wave_height": [1.5] * hours, "wave_direction": [200] * hours,
             "ocean_current_velocity": [0.5] * hours, "ocean_current_direction": [90] * hours}
    else:
        h = {"time": times, "wind_speed_10m": [12.0] * hours, "wind_direction_10m": [220] * hours}
    return W._parse_series({"hourly": h})


def test_weather_failure_redacts_secrets():
    def boom(url, params=None, timeout=None):
        raise requests.exceptions.ConnectionError(
            "HTTPSConnectionPool(host='x', port=443): Max retries exceeded with url: /v1/marine?latitude=1&apikey=SECRET123")
    try:
        net._session.get = boom
        net.reset("redaction_test")
        try:
            net.get_json("redaction_test", "https://x/v1/marine", {"apikey": "SECRET123"}, timeout=1, retries=0)
            raise AssertionError("expected SourceUnavailable")
        except net.SourceUnavailable as e:
            assert "SECRET123" not in str(e) and "apikey=***" in str(e)
        assert "SECRET123" not in (net.status("redaction_test")["last_error"] or "")
        assert net.redact("https://api.maptiler.com/x.png?key=abc&z=1") == "https://api.maptiler.com/x.png?key=***&z=1"
    finally:
        net._session.get = _REAL_GET
        net.reset("redaction_test")


def test_stale_cache_classification():
    now = time.time()
    m, w = _series_item("marine"), _series_item("wind")
    eta = now + 3600
    for age, source, data_class in ((3600, "forecast", "live_model"),
                                    (config.FORECAST_TTL_S + 3600, "cached_forecast", "cached_model"),
                                    (config.FORECAST_STALE_MAX_S + 3600, "stale_expired", "stale")):
        rec = W._point(10.0, 85.0, eta, "t", {"marine": m, "wind": w, "fetched": now - age}, now)
        assert rec["source"] == source and rec["data_class"] == data_class, (age, rec["source"])
        if source == "stale_expired":     # values are withheld, the age is still reported
            assert rec["wave_height_m"] is None and rec["wind_speed_kt"] is None and rec["data_age_s"] >= age - 1
        else:
            assert rec["wave_height_m"] == 1.5
    # a mix of current and cached cells is reported as 'mixed', never as 'live'
    demo = config.DEMO_MODE
    try:
        config.DEMO_MODE = False
        net._session.get = _no_network
        for n in (W.MARINE_SOURCE, W.FORECAST_SOURCE):
            net.reset(n)
        W.clear_cache()
        k1, k2 = W.cell_key(10.0, 85.0), W.cell_key(15.0, 65.0)
        W._cache[k1] = {"marine": m, "wind": w, "marine_at": now, "wind_at": now, "fetched": now, "attempted": now}
        old = now - config.FORECAST_TTL_S - 600
        W._cache[k2] = {"marine": m, "wind": w, "marine_at": old, "wind_at": old, "fetched": old, "attempted": now}
        out = W.get_route_forecast_batch([{"lat": 10.0, "lon": 85.0, "eta_epoch": eta},
                                          {"lat": 15.0, "lon": 65.0, "eta_epoch": eta}])
        assert [o["source"] for o in out] == ["forecast", "cached_forecast"]
        assert net.status(W.MARINE_SOURCE)["served_from"] == "mixed"
        assert net.status(W.FORECAST_SOURCE)["served_from"] == "mixed"
    finally:
        config.DEMO_MODE = demo
        net._session.get = _REAL_GET
        W.clear_cache()


# ------------------------------------------------------------------ routing engine / vessel thresholds

def test_astar_heuristic_admissible():
    from routing_engine.engine import ROUTE_PROFILES, _edge_cost, heuristic_factor
    d = 100.0
    for name, p in ROUTE_PROFILES.items():
        h = heuristic_factor(p)
        for speed in (6.0, 8.0, 18.0):
            for cur in (0.0, 3.0, 7.0, 15.0):         # up to an extreme favourable current
                wx = {"current_speed_kt": cur, "current_direction_deg": 90.0, "wave_height_m": 0.0,
                      "wave_direction_deg": 0.0}
                cost = _edge_cost(p, d, [10 ** 6], 0.0, wx, wx, 90.0, speed)
                assert cost / d >= h - 1e-9, (name, speed, cur, cost / d, h)


def test_vessel_weather_thresholds_configurable_and_validated():
    v = resolve("container", {"hs_limit_m": 4.0, "wind_limit_kt": 35})
    assert v["hs_limit_m"] == 4.0 and v["wind_limit_kt"] == 35.0
    for bad in ({"hs_limit_m": float("nan")}, {"hs_limit_m": float("inf")}, {"wind_limit_kt": 1e9},
                {"dwt": -5}, {"me_fuel_tpd_at_ref": "x"}, {"unknown_key": 1}):
        try:
            resolve("container", bad)
            raise AssertionError(f"accepted {bad}")
        except VesselError:
            pass
    # more than 20 override fields is rejected by the request model, with the limit in the message
    try:
        RouteRequest(start_lat=13.08, start_lon=80.30, destination_lat=1.26, destination_lon=103.84,
                     vessel_overrides={f"k{i}": 1 for i in range(21)})
        raise AssertionError("accepted 21 vessel_overrides")
    except ValueError as e:
        assert "at most 20 fields (got 21)" in str(e), e


# ------------------------------------------------------------------ voyage monitoring (DEMO_MODE: offline)

DEP = datetime.now(timezone.utc)
DEST = (1.2644, 103.84)
_BASE = {}


def _demo_voyage():
    if not _BASE:
        config.DEMO_MODE = config.DEMO_CYCLONE_MODE = True
        C.clear_controlled()
        res = calculate_route(RouteRequest(start_lat=13.0833, start_lon=80.30, destination_lat=DEST[0],
                                           destination_lon=DEST[1], speed=18.0, draft=14.5, ship_type="container",
                                           departure_time=DEP))
        assert res["demo_mode"] and res["data_provenance"]["weather"]["synthetic_points"] > 0
        assert res["data_provenance"]["weather"]["live_model_points"] == 0       # synthetic is never "live"
        assert res["route_validity"]["water_only"]
        _BASE.update(route=res["recommended_route"], plan=res["route_analyses"]["recommended"]["plan"]["waypoints"],
                     entry=res["priority_metrics"]["recommended"])
    return _BASE


def _monitor(route, i, speed_factor=1.0, progress=None, overrides=None, auto=True):
    return monitor_voyage(route, i, DEP.timestamp(), 18.0, 14.5, "container", "recommended", DEST, "Singapore",
                          auto_reroute=auto, speed_factor=speed_factor, vessel_overrides=overrides, progress=progress)


def test_speed_change_preserves_sailed_history():
    b = _demo_voyage()
    C.clear_controlled()
    i = len(b["route"]) // 3
    here = b["plan"][i]
    prog = {"elapsed_h": here["eta_hours"], "sailed_fuel_t": here["cum_fuel_t"]}
    same = _monitor(b["route"], i, 1.0, prog, auto=False)
    slow = _monitor(b["route"], i, 0.75, prog, auto=False)
    for r in (same, slow):
        pos = r["position"]
        assert pos["history_source"] == "client_progress"
        assert abs(pos["elapsed_h"] - here["eta_hours"]) < 0.01 and abs(pos["sailed_fuel_t"] - here["cum_fuel_t"]) < 0.1
        assert abs(pos["sailed_km"] - here["cum_km"]) < 0.5                     # geometry, speed-independent
        e = r["current"]["entry"]
        assert abs(e["distance_km"] - b["entry"]["distance_km"]) < 1.0          # totals = sailed + remaining
        assert e["fuel_tons"] >= here["cum_fuel_t"]
        assert abs(r["current"]["remaining_analysis"]["plan"]["waypoints"][0]["eta_hours"] - here["eta_hours"]) < 0.01
    # unchanged speed: same arrival as the original plan; slower: later arrival, sailed part untouched
    assert abs(same["current"]["entry"]["eta_hours"] - b["entry"]["eta_hours"]) < 0.5
    assert slow["current"]["entry"]["eta_hours"] > same["current"]["entry"]["eta_hours"] + 5
    assert slow["current"]["speed_kn"] == 13.5 and slow["current"]["entry"]["fuel_tons"] < same["current"]["entry"]["fuel_tons"]
    # without progress the sailed part is replayed at the new speed (documented fallback): it differs
    legacy = _monitor(b["route"], i, 0.75, None, auto=False)
    assert legacy["position"]["history_source"] == "replayed_at_current_speed"
    assert legacy["position"]["elapsed_h"] > slow["position"]["elapsed_h"] + 1


def test_reroute_recalculates_metrics_and_does_not_oscillate():
    b = _demo_voyage()
    C.clear_controlled()
    i = 2
    plan = b["plan"]
    prog = {"elapsed_h": plan[i]["eta_hours"], "sailed_fuel_t": plan[i]["cum_fuel_t"]}
    C.add_controlled(name="ACROSS", route=plan, fraction=0.5, preset="severe")
    r = _monitor(b["route"], i, 1.0, prog)
    assert r["detection"]["hazard_type"] == "cyclone" and r["detection"]["severity"] == "SEVERE"
    nv = r["new_voyage"]
    m, ra = nv["metrics"], nv["remaining_analysis"]
    # totals = what was sailed + the new remaining part, every metric recomputed
    assert abs(ra["plan"]["waypoints"][0]["eta_hours"] - prog["elapsed_h"]) < 0.01
    rem_km = ra["plan"]["total_km"]
    assert abs(m["distance_km"] - (r["position"]["sailed_km"] + rem_km)) < 1.0
    assert m["eta_hours"] > prog["elapsed_h"] and m["fuel_tons"] > prog["sailed_fuel_t"]
    for k in ("co2_emissions_tons", "attained_cii", "safety_score", "cost_usd", "weather_limit_exceedance_hours"):
        assert k in nv["comparison"], k
    assert nv["comparison"]["max_cyclone_risk"][1] < config.REROUTE_SEVERE_RISK
    # monitoring the NEW voyage again: re-planned tracks equal to it are never a "new" reroute
    new_route = b["route"][:i + 1] + nv["remaining_route"][1:]
    r2 = _monitor(new_route, i, nv["speed_factor"], prog)
    for a in r2["alternatives"]:
        if a["kind"] == "reroute" and a["same_as_current"]:
            assert not a["chosen"]
    if r2["decision"]["action"] == "REROUTE":
        chosen = next(a for a in r2["alternatives"] if a["chosen"])
        assert not _same_track(chosen["route"], new_route[i:])
    C.clear_controlled()


def test_weather_only_hazard_detected_and_evaluated():
    b = _demo_voyage()
    C.clear_controlled()
    i = len(b["route"]) // 4
    prog = {"elapsed_h": b["plan"][i]["eta_hours"], "sailed_fuel_t": b["plan"][i]["cum_fuel_t"]}
    r = _monitor(b["route"], i, 1.0, prog, overrides={"hs_limit_m": 1.0})   # demo seas 1.5-3.3 m > limit
    d = r["detection"]
    assert d["hazard_detected"] and d["severity"] == "NONE" and d["hazard_type"] == "weather_limits"
    assert d["weather_limit_exceedance_hours"] > 0
    assert r["alternatives"], "weather-only hazards must evaluate alternatives"
    assert r["decision"]["reason"].startswith("Weather hazard")
    if r["decision"]["action"] != "ADVISE":
        chosen = next(a for a in r["alternatives"] if a["chosen"])
        assert chosen["weather_cut"] >= config.WEATHER_REROUTE_MIN_CUT


def test_same_track_detection():
    a = [{"lat": 10.0, "lon": 80.0 + k * 0.5} for k in range(10)]
    b = [{"lat": 10.0, "lon": 80.0 + k * 0.25} for k in range(19)]          # same line, other vertices
    c = [{"lat": 11.0, "lon": 80.0 + k * 0.5} for k in range(10)]          # ~111 km north
    assert _same_track(a, b) and not _same_track(a, c)


# ------------------------------------------------------------------ renamed modules / repository layout

def test_renamed_modules_and_layout():
    for old in ("varuna_girl1", "varuna_girl3"):
        assert importlib.util.find_spec(old) is None, old
    for mod in ("routing_engine.engine", "routing_engine.land_mask", "routing_engine.cii_calculator",
                "safety_engine.safety_risk", "safety_engine.safe_ports", "safety_engine.safety_recommendations"):
        assert importlib.import_module(mod)
    for proto in ("routing_engine.astar_router", "routing_engine.nsga_optimizer", "safety_engine.safe_reroute"):
        assert importlib.util.find_spec(proto) is None, f"prototype {proto} should live in legacy/"
    offenders = []
    for root, dirs, files in os.walk(BACKEND):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "data")]
        for f in files:
            if f.endswith(".py") and f != os.path.basename(__file__):
                with open(os.path.join(root, f), encoding="utf-8") as fh:
                    if "varuna_girl" in fh.read():
                        offenders.append(f)
    assert not offenders, offenders
    assert os.path.isfile(os.path.join(REPO, "Frontend", "index.html"))
    assert not os.path.isdir(os.path.join(REPO, "Frontend", "Project"))
    names = os.listdir(REPO)
    assert ".gitignore" in names and ".GITIGNORE" not in names
    assert os.path.isfile(config.LAND_MASK_PATH)


TESTS = [test_missing_coastline_fails_safely, test_land_crossing_route_rejected,
         test_missing_depth_dataset_is_unknown_not_safe, test_insufficient_under_keel_clearance,
         test_partial_cyclone_provider_failure_keeps_storms, test_weather_failure_redacts_secrets,
         test_stale_cache_classification, test_astar_heuristic_admissible,
         test_vessel_weather_thresholds_configurable_and_validated, test_speed_change_preserves_sailed_history,
         test_reroute_recalculates_metrics_and_does_not_oscillate, test_weather_only_hazard_detected_and_evaluated,
         test_same_track_detection, test_renamed_modules_and_layout]

if __name__ == "__main__":
    for t in TESTS:
        t0 = time.time()
        t()
        print(f"[PASS] {t.__name__} ({time.time() - t0:.1f}s)")
    print(f"ALL {len(TESTS)} REGRESSION TESTS PASSED")
