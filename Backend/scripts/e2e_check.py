"""
End-to-end checks through the real HTTP API.

  python scripts/e2e_check.py [--base http://127.0.0.1:8000]      (from the Backend folder)

A  LIVE      the running server (needs DEMO_CYCLONE_MODE=true for the controlled-cyclone part):
             every endpoint, live weather / cyclone data, 4 reference voyages, parameter changes,
             forecast-at-ETA matching, a severe cyclone across Chennai -> Singapore (detection, affected
             segments, alternatives, reroute, refreshed metrics / directions), invalid inputs, a
             simulated provider outage and recovery.
B  FAILURES  a second server whose weather / cyclone URLs point to a local mock provider that returns
             malformed JSON, HTTP 429 and HTTP 500 - then recovers.
C  OFFLINE   a third server with unreachable providers and an empty cache: local routing must still work.
D  CONFIG    a fourth server configured for MapTiler without a key: actionable error, safe fallback.

Writes ../docs/E2E_REPORT.md and ../docs/e2e_results.json. Only executed checks are reported.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(os.path.dirname(BACKEND), "docs")
RESULTS = []


def check(section, name, ok, evidence=""):
    RESULTS.append({"section": section, "check": name, "result": "PASS" if ok else "FAIL", "evidence": str(evidence)[:400]})
    print(f"  [{'PASS' if ok else 'FAIL'}] {section}: {name} :: {str(evidence)[:160]}")
    return ok


def J(r):
    try:
        return r.json()
    except ValueError:
        return {}


# ------------------------------------------------------------------ A: live server
def part_a(base):
    S = requests.Session()
    print(f"\n=== A. LIVE server {base}")
    h = S.get(f"{base}/health", timeout=10)
    check("A", "health", h.ok, h.text)
    st = J(S.get(f"{base}/api/status", timeout=30))
    check("A", "status endpoint", "weather" in st and "cyclones" in st, f"mode={st.get('mode')} weather={st.get('weather', {}).get('mode')} "
          f"cyclones={st.get('cyclones', {}).get('mode')} demo_cyclone_mode={st.get('demo_cyclone_mode')}")
    pv = J(S.get(f"{base}/api/providers", timeout=60))
    stat = {p["id"]: p["status"] for p in pv.get("providers", [])}
    check("A", "provider registry lists all sources", len(stat) >= 15, stat)
    check("A", "GEBCO + Natural Earth datasets loaded", stat.get("gebco") == "LOCAL" and stat.get("natural_earth") == "LOCAL", stat)
    ports = {p["id"]: p for p in J(S.get(f"{base}/api/ports", timeout=10)).get("ports", [])}
    check("A", "port registry", len(ports) == 26, f"{len(ports)} ports")
    ves = J(S.get(f"{base}/api/vessels", timeout=10)).get("profiles", {})
    check("A", "vessel registry", len(ves) == 7, list(ves))
    mc = J(S.get(f"{base}/api/config/map", timeout=10))
    check("A", "map config (no secrets)", mc.get("provider") in ("esri", "osm", "maptiler", "offline") and "key=" not in json.dumps(mc), mc.get("provider"))
    ix = S.get(f"{base}/", timeout=10)
    check("A", "frontend served", ix.ok and "Varuna" in ix.text and "vendor/leaflet.js" in ix.text, f"{len(ix.text)} bytes")
    v = S.get(f"{base}/vendor/leaflet.js", timeout=10)
    check("A", "bundled Leaflet (offline fallback) served", v.ok and "Leaflet 1.9.4" in v.text[:200], v.status_code)
    land = S.get(f"{base}/api/land", timeout=60)
    check("A", "offline coastline GeoJSON", land.ok and J(land).get("geometry", {}).get("type") in ("MultiPolygon", "Polygon"), f"{len(land.content)} bytes")

    wx = J(S.get(f"{base}/api/weather/point", params={"lat": 12.0, "lon": 85.0}, timeout=90))
    check("A", "weather point: live model values with provenance", wx.get("source") in ("forecast", "cached_forecast")
          and wx.get("wave_height_m") is not None and wx.get("wind_gusts_kt") is not None and wx.get("retrieved_at_utc"),
          {k: wx.get(k) for k in ("source", "wave_height_m", "swell_wave_height_m", "wind_speed_kt", "wind_gusts_kt",
                                  "visibility_m", "forecast_valid_time_utc", "retrieved_at_utc")})

    def route(a, b, **kw):
        body = {"start_lat": ports[a]["lat"], "start_lon": ports[a]["lng"], "destination_lat": ports[b]["lat"],
                "destination_lon": ports[b]["lng"], "ship_type": "container", "speed": 18.0, "draft": 14.5}
        body.update(kw)
        t = time.time()
        r = S.post(f"{base}/api/route/calculate", json=body, timeout=240)
        return r, J(r), time.time() - t

    base_runs = {}
    for a, b in (("chennai", "singapore"), ("mumbai", "singapore"), ("mumbai", "colombo"), ("singapore", "colombo")):
        r, d, dt = route(a, b)
        name = f"{a} -> {b}"
        if not check("A", f"{name}: route computed", r.ok, f"HTTP {r.status_code} in {dt:.1f}s"):
            continue
        base_runs[name] = d
        pm = d["priority_metrics"]["recommended"]
        an = d["route_analyses"]["recommended"]
        plan = an["plan"]
        seg_km = sum(s["distance_km"] for s in plan["segments"])
        leg_nm = sum(l["distance_nm"] for l in plan["legs"])
        check("A", f"{name}: distance = sum of segments = sum of directions legs",
              abs(seg_km - pm["distance_km"]) < 0.2 and abs(leg_nm * 1.852 - pm["distance_km"]) < 2.0,
              f"{pm['distance_km']} km, segments {seg_km:.1f} km, legs {leg_nm * 1.852:.1f} km")
        check("A", f"{name}: ETA = plan arrival (simulator uses the same plan)",
              abs(plan["waypoints"][-1]["eta_hours"] - pm["eta_hours"]) < 0.06, f"{pm['eta_hours']} h")
        check("A", f"{name}: no land-mask crossings", d["land_safety_validation"]["all_routes_100_percent_water"], "")
        wps = an["safety"]["waypoints"]
        gaps = [abs(datetime.fromisoformat(w["forecast_valid_time_utc"]).timestamp() - w["eta_epoch"]) / 3600
                for w in wps if w.get("forecast_valid_time_utc")]
        cov = d["data_status"]["route_weather_coverage"]
        check("A", f"{name}: forecast read at each waypoint ETA", gaps and max(gaps) <= 0.5 + pm["eta_forecast_mismatch_h"],
              f"{len(gaps)}/{len(wps)} waypoints with forecast; max |valid time - ETA| {max(gaps) if gaps else None:.2f} h; "
              f"coverage {cov['coverage_fraction']}; sources {cov['by_source']}")
        check("A", f"{name}: fuel / cost / CO2 / CII present", pm["fuel_tons"] > 0 and pm["cost_usd"] > 0 and pm["co2_emissions_tons"] > 0
              and d["cii_details"]["is_official_annual_rating"] is False,
              f"fuel {pm['fuel_tons']} t, cost {pm['cost_usd']} USD, CO2 {pm['co2_emissions_tons']} t, CII {pm['attained_cii']} ({pm['cii_grade']})")
        check("A", f"{name}: alternatives are distinct candidates", len(d["candidate_routes"]) >= 2, f"{len(d['candidate_routes'])} candidates")

    # --- parameter changes (Chennai -> Singapore)
    b0 = base_runs.get("chennai -> singapore")
    if b0:
        p0 = b0["priority_metrics"]["recommended"]
        _, bulk, _ = route("chennai", "singapore", ship_type="bulk", speed=13.0, draft=14.45)
        _, s12, _ = route("chennai", "singapore", speed=12.0)
        _, s24, _ = route("chennai", "singapore", speed=24.0)
        _, d10, _ = route("chennai", "singapore", draft=10.0)
        dep = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
        _, t3, _ = route("chennai", "singapore", departure_time=dep)
        pb = bulk["priority_metrics"]["recommended"]
        check("A", "ship type change: fuel, ETA, CII reference all change", pb["fuel_tons"] != p0["fuel_tons"] and pb["eta_hours"] != p0["eta_hours"]
              and bulk["cii_details"]["required_cii"] != b0["cii_details"]["required_cii"],
              f"container {p0['eta_hours']} h / {p0['fuel_tons']} t / req {b0['cii_details']['required_cii']} vs bulk {pb['eta_hours']} h / {pb['fuel_tons']} t / req {bulk['cii_details']['required_cii']}")
        e12, e24 = s12["priority_metrics"]["recommended"], s24["priority_metrics"]["recommended"]
        check("A", "speed change: slower = later and less fuel", e12["eta_hours"] > p0["eta_hours"] > e24["eta_hours"] and e12["fuel_tons"] < p0["fuel_tons"] < e24["fuel_tons"],
              f"12/18/24 kn: {e12['eta_hours']}/{p0['eta_hours']}/{e24['eta_hours']} h, {e12['fuel_tons']}/{p0['fuel_tons']}/{e24['fuel_tons']} t")
        e10 = d10["priority_metrics"]["recommended"]
        check("A", "draft change: required depth and fuel follow the draft", e10["fuel_tons"] < p0["fuel_tons"]
              and d10["vessel"]["required_depth_open_sea_m"] < b0["vessel"]["required_depth_open_sea_m"],
              f"10 m: {e10['fuel_tons']} t, needs {d10['vessel']['required_depth_open_sea_m']} m; 14.5 m: {p0['fuel_tons']} t, needs {b0['vessel']['required_depth_open_sea_m']} m")
        w0 = b0["route_analyses"]["recommended"]["safety"]["waypoints"][5]
        w3 = t3["route_analyses"]["recommended"]["safety"]["waypoints"][5]
        shift = (datetime.fromisoformat(w3["forecast_valid_time_utc"]) - datetime.fromisoformat(w0["forecast_valid_time_utc"])).total_seconds() / 3600 \
            if w0.get("forecast_valid_time_utc") and w3.get("forecast_valid_time_utc") else None
        check("A", "departure +3 d: forecast re-read 72 h later along the voyage", shift is not None and abs(shift - 72) <= 2,
              f"waypoint 6 forecast valid {w0.get('forecast_valid_time_utc')} -> {w3.get('forecast_valid_time_utc')} ({shift} h)")

    # --- cyclone data
    hz = J(S.get(f"{base}/api/hazards", timeout=60))
    cc = hz.get("status", {}).get("crosscheck", {})
    check("A", "cyclone feed retrieved + cross-checked", hz.get("status", {}).get("mode") in ("LIVE", "DEGRADED", "CACHED")
          and cc.get("status") in ("CONSISTENT", "MISMATCH", "PARTIAL", "PENDING"),
          f"GDACS {hz.get('status', {}).get('mode')}, live IO cyclones {hz.get('status', {}).get('live_cyclones_in_region')}, "
          f"cross-check {cc.get('status')} (JTWC IO {cc.get('jtwc_indian_ocean')}, IBTrACS IO {cc.get('ibtracs_indian_ocean_recent')})")

    # --- severe cyclone across Chennai -> Singapore
    if b0 and st.get("demo_cyclone_mode"):
        S.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10)
        plan = b0["route_analyses"]["recommended"]["plan"]["waypoints"]
        rte = [{"lat": w["lat"], "lon": w["lon"]} for w in plan]
        add = S.post(f"{base}/api/hazards/cyclones/controlled", timeout=30, json={
            "preset": "severe", "name": "E2E severe cyclone", "route": rte, "departure_time": b0["departure_time_utc"],
            "speed": 18.0, "current_index": 0, "eta_hours": [w["eta_hours"] for w in plan], "ahead_fraction": 0.5})
        check("A", "controlled severe cyclone injected (labelled controlled)", add.ok and J(add)["added"]["source"] == "controlled",
              J(add).get("added", {}).get("current"))
        t = time.time()
        mon = S.post(f"{base}/api/voyage/monitor", timeout=300, json={
            "route": rte, "current_index": 2, "departure_time": b0["departure_time_utc"], "speed": 18.0, "draft": 14.5,
            "ship_type": "container", "priority": "recommended", "destination_lat": ports["singapore"]["lat"],
            "destination_lon": ports["singapore"]["lng"], "destination_name": "Singapore"})
        m = J(mon)
        det = m.get("detection", {})
        check("A", "severe cyclone detected on future segments", det.get("severity") == "SEVERE" and det.get("affected_segments"),
              f"max risk {det.get('max_cyclone_risk')}, {len(det.get('affected_segments', []))} affected segments, "
              f"{det.get('gale_exposure_hours')} h in gale field; first affected {det.get('affected_segments', [{}])[0].get('eta_start_utc')}")
        check("A", "alternatives evaluated", len(m.get("alternatives", [])) >= 3, [a["name"] for a in m.get("alternatives", [])])
        nv = m.get("new_voyage") or {}
        cmp_ = nv.get("comparison", {})
        check("A", "reroute decided and justified", m.get("decision", {}).get("action") in ("REROUTE", "SLOW_STEAM", "DIVERT_TO_PORT"),
              f"{m.get('decision', {}).get('action')}: {m.get('decision', {}).get('reason')} ({time.time() - t:.1f} s)")
        ra = nv.get("remaining_analysis", {})
        check("A", "new voyage: geometry, directions and every metric refreshed",
              nv.get("remaining_route") and ra.get("plan", {}).get("legs") and all(k in cmp_ for k in
              ("distance_km", "eta_hours", "fuel_tons", "cost_usd", "safety_score", "max_cyclone_risk"))
              and cmp_["max_cyclone_risk"][1] < cmp_["max_cyclone_risk"][0],
              {k: cmp_.get(k) for k in ("distance_km", "eta_hours", "fuel_tons", "cost_usd", "safety_score", "max_cyclone_risk", "gale_exposure_hours")})
        check("A", "new voyage continues the sailed plan (same clock)",
              ra.get("plan") and abs(ra["plan"]["waypoints"][0]["eta_hours"] - m["position"]["elapsed_h"]) < 0.01,
              f"position elapsed {m.get('position', {}).get('elapsed_h')} h")
        r2, d2, _ = route("chennai", "singapore", departure_time=b0["departure_time_utc"])
        p2 = d2.get("priority_metrics", {}).get("recommended", {})
        check("A", "re-planning with the cyclone avoids it", r2.ok and p2.get("max_cyclone_risk", 100) < 60
              and d2["recommended_route"] != b0["recommended_route"],
              f"recommended max cyclone risk {p2.get('max_cyclone_risk')}, distance {b0['priority_metrics']['recommended']['distance_km']} -> {p2.get('distance_km')} km")
        S.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10)
        r3, d3, _ = route("chennai", "singapore", departure_time=b0["departure_time_utc"])
        check("A", "cyclone cleared: route returns to the cyclone-free plan", r3.ok and d3["recommended_route"] == b0["recommended_route"],
              f"{d3.get('priority_metrics', {}).get('recommended', {}).get('distance_km')} km")
    else:
        check("A", "controlled cyclone scenario", False, "server not started with DEMO_CYCLONE_MODE=true: not executed")

    # --- invalid inputs
    bad = [route("chennai", "singapore", ship_type="bulk", speed=18.0, draft=14.0)[0],
           route("chennai", "singapore", draft=16.0)[0],
           route("chennai", "singapore", departure_time="2020-01-01T00:00:00Z")[0],
           route("chennai", "singapore", ship_type="submarine")[0]]
    check("A", "invalid speed / draft / departure / ship type rejected (422)", all(r.status_code == 422 for r in bad),
          [J(r).get("detail") if isinstance(J(r).get("detail"), str) else "validation error" for r in bad])

    # --- simulated provider outage and recovery (uses the server's own outage switch, which is
    #     disabled by default: start the server with VARUNA_ENABLE_ADMIN_API=true and VARUNA_ADMIN_TOKEN,
    #     and export the same VARUNA_ADMIN_TOKEN for this script)
    admin = {"Authorization": f"Bearer {os.environ.get('VARUNA_ADMIN_TOKEN', '')}"}
    unauth = S.post(f"{base}/api/admin/outage", json={"weather": True}, timeout=10)
    check("A", "admin endpoint refuses unauthenticated calls", unauth.status_code in (401, 404), unauth.status_code)
    if not os.environ.get("VARUNA_ADMIN_TOKEN"):
        print("  (outage/recovery checks skipped: VARUNA_ADMIN_TOKEN not set)")
        return
    S.post(f"{base}/api/admin/outage", json={"weather": True, "cyclone": True}, headers=admin, timeout=10)
    st2 = J(S.get(f"{base}/api/status", timeout=30))
    r4, d4, _ = route("chennai", "singapore")
    srcs = d4.get("data_status", {}).get("route_weather_coverage", {}).get("by_source", {})
    check("A", "outage: routing still works, cached data labelled CACHED", r4.ok and "forecast" not in srcs and "forecast_partial" not in srcs,
          f"weather status {st2.get('weather', {}).get('mode')}, GDACS {st2.get('cyclones', {}).get('mode')}, point sources {srcs}")
    S.post(f"{base}/api/admin/outage", json={"weather": False, "cyclone": False}, headers=admin, timeout=10)
    r5, d5, _ = route("chennai", "singapore")
    srcs5 = d5.get("data_status", {}).get("route_weather_coverage", {}).get("by_source", {})
    st3 = J(S.get(f"{base}/api/status", timeout=30))
    check("A", "recovery: provider back, data labelled live forecast again", r5.ok and "cached_forecast" not in srcs5,
          f"weather status {st3.get('weather', {}).get('mode')}, sources {srcs5}")


# ------------------------------------------------------------------ mock provider for B
class Mock:
    healthy = False
    hits = {"marine": 0, "forecast": 0, "gdacs": 0}


class MockHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        kind = u.path.strip("/")
        Mock.hits[kind] = Mock.hits.get(kind, 0) + 1
        if kind == "gdacs":
            return self._send(200, {"type": "FeatureCollection", "features": []}) if Mock.healthy else self._send(500, {"error": "boom"})
        if not Mock.healthy:
            if kind == "forecast":
                return self._send(429, {"error": True, "reason": "Minutely API request limit exceeded"}, {"Retry-After": "20"})
            return self._send(200, {"unexpected": "shape"})          # malformed marine response
        n = len(q.get("latitude", ["0"])[0].split(","))
        hourly_vars = q.get("hourly", [""])[0].split(",")
        t0 = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        times = [(t0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(240)]
        units = {v: ("kn" if v in ("wind_speed_10m", "wind_gusts_10m", "ocean_current_velocity") else "m" if "height" in v
                     else "s" if "period" in v else "mm" if v == "precipitation" else "m" if v == "visibility"
                     else "hPa" if v == "pressure_msl" else "°") for v in hourly_vars}
        vals = {"visibility": 20000.0, "pressure_msl": 1010.0}
        item = {"hourly": dict({"time": times}, **{v: [vals.get(v, 1.0)] * 240 for v in hourly_vars}), "hourly_units": units}
        self._send(200, item if n == 1 else [item] * n)


def start_backend(port, env_extra):
    env = dict(os.environ, PORT=str(port), PYTHONIOENCODING="utf-8", **env_extra)
    log = open(os.path.join(tempfile.gettempdir(), f"varuna_e2e_{port}.log"), "w")
    p = subprocess.Popen([sys.executable, "main.py"], cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            if requests.get(f"http://127.0.0.1:{port}/health", timeout=1).ok:
                return p
        except requests.RequestException:
            pass
        time.sleep(1)
    p.terminate()
    raise RuntimeError(f"backend on {port} did not start")


def route_req(base, **kw):
    body = {"start_lat": 13.0833, "start_lon": 80.30, "destination_lat": 1.2644, "destination_lon": 103.84,
            "ship_type": "container", "speed": 18.0, "draft": 14.5}
    body.update(kw)
    r = requests.post(f"{base}/api/route/calculate", json=body, timeout=300)
    return r, J(r)


def part_b():
    print("\n=== B. Provider failures through a mock provider (malformed JSON, HTTP 429, HTTP 500) and recovery")
    srv = ThreadingHTTPServer(("127.0.0.1", 8099), MockHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    cache = tempfile.mkdtemp(prefix="varuna_e2e_cache_")
    p = start_backend(8013, {"VARUNA_WEATHER_MARINE_URL": "http://127.0.0.1:8099/marine",
                             "VARUNA_WEATHER_FORECAST_URL": "http://127.0.0.1:8099/forecast",
                             "VARUNA_CYCLONE_URL": "http://127.0.0.1:8099/gdacs", "VARUNA_CACHE_DIR": cache})
    base = "http://127.0.0.1:8013"
    try:
        r, d = route_req(base)
        cov = d.get("data_status", {}).get("route_weather_coverage", {})
        check("B", "route still computed while every provider fails", r.ok and d.get("distance_km", 0) > 2000,
              f"HTTP {r.status_code}, {d.get('distance_km')} km, weather coverage {cov.get('coverage_fraction')}, sources {cov.get('by_source')}")
        check("B", "no invented weather: every waypoint 'unavailable'", cov.get("by_source") == {"unavailable": cov.get("points")}, cov.get("by_source"))
        pv = {x["id"]: x for x in J(requests.get(f"{base}/api/providers", timeout=60))["providers"]}
        wx = J(requests.get(f"{base}/api/status", timeout=30))["weather"]
        check("B", "HTTP 429 reported as RATE_LIMITED", pv["open_meteo_forecast"]["status"] == "RATE_LIMITED",
              f"{pv['open_meteo_forecast']['status']}: {pv['open_meteo_forecast']['last_error']}")
        check("B", "malformed JSON counted as schema issues, not used", wx["schema"]["issues"] > 0 and pv["open_meteo_marine"]["status"] != "LIVE",
              f"schema issues {wx['schema']['issues']}, recent {wx['schema']['recent'][:2]}, marine status {pv['open_meteo_marine']['status']}")
        check("B", "cyclone feed HTTP 500 reported as UNAVAILABLE", pv["gdacs"]["status"] == "UNAVAILABLE", f"{pv['gdacs']['status']}: {pv['gdacs']['last_error']}")
        Mock.healthy = True
        print("  ... provider healthy again; waiting 65 s for Retry-After / circuit / per-cell retry windows")
        time.sleep(65)
        requests.get(f"{base}/api/hazards", timeout=30)
        r, d = route_req(base)
        cov = d.get("data_status", {}).get("route_weather_coverage", {})
        pv = {x["id"]: x for x in J(requests.get(f"{base}/api/providers", timeout=60))["providers"]}
        check("B", "recovery: forecasts flow again (validated mock data)", r.ok and cov.get("coverage_fraction") == 1.0,
              f"coverage {cov.get('coverage_fraction')}, sources {cov.get('by_source')}")
        check("B", "recovery: provider statuses back to LIVE", pv["open_meteo_marine"]["status"] == "LIVE" and pv["open_meteo_forecast"]["status"] == "LIVE"
              and pv["gdacs"]["status"] == "LIVE",
              {k: pv[k]["status"] for k in ("open_meteo_marine", "open_meteo_forecast", "gdacs")})
    finally:
        p.terminate()
        srv.shutdown()


def part_c():
    print("\n=== C. Offline operation (unreachable providers, empty cache)")
    cache = tempfile.mkdtemp(prefix="varuna_e2e_cache_")
    p = start_backend(8014, {"VARUNA_WEATHER_MARINE_URL": "http://127.0.0.1:9/marine",
                             "VARUNA_WEATHER_FORECAST_URL": "http://127.0.0.1:9/forecast",
                             "VARUNA_CYCLONE_URL": "http://127.0.0.1:9/gdacs", "VARUNA_CACHE_DIR": cache})
    base = "http://127.0.0.1:8014"
    try:
        r, d = route_req(base)
        pm = d.get("priority_metrics", {}).get("recommended", {})
        check("C", "local routing, distance, ETA, fuel, depth check work offline", r.ok and pm.get("distance_km") and pm.get("eta_hours")
              and pm.get("draft_status") in ("PASS_OPEN_WATER", "CONFLICT"),
              f"{pm.get('distance_km')} km, {pm.get('eta_hours')} h, {pm.get('fuel_tons')} t, depth {pm.get('draft_status')}, "
              f"data mode {d.get('data_status', {}).get('mode')}")
        st = J(requests.get(f"{base}/api/status", timeout=30))
        check("C", "offline status reported, nothing claimed live", st["weather"]["mode"] in ("OFFLINE", "DEGRADED")
              and st["cyclones"]["mode"] in ("OFFLINE", "DEGRADED") and st["mode"] != "LIVE",
              f"overall {st['mode']}, weather {st['weather']['mode']}, cyclones {st['cyclones']['mode']}")
        wx = J(requests.get(f"{base}/api/weather/point", params={"lat": 12, "lon": 85}, timeout=60))
        check("C", "map-click weather offline: null values, 'unavailable'", wx.get("source") == "unavailable" and wx.get("wave_height_m") is None, wx.get("source"))
    finally:
        p.terminate()


def part_d():
    print("\n=== D. Missing credential: MapTiler selected without a key")
    p = start_backend(8015, {"VARUNA_MAP_TILE_PROVIDER": "maptiler", "MAPTILER_API_KEY": "",
                             "VARUNA_CACHE_DIR": tempfile.mkdtemp(prefix="varuna_e2e_cache_")})
    base = "http://127.0.0.1:8015"
    try:
        pv = J(requests.get(f"{base}/api/providers", timeout=60))
        err = [i for i in pv.get("config_issues", []) if i["key"] == "MAPTILER_API_KEY"]
        check("D", "actionable missing-key error at start-up / in /api/providers", err and "cloud.maptiler.com" in err[0]["message"], err)
        mc = J(requests.get(f"{base}/api/config/map", timeout=10))
        check("D", "safe fallback to the keyless basemap", mc.get("provider") == "esri", mc.get("provider"))
        t = requests.get(f"{base}/api/tiles/maptiler/4/11/7.png", timeout=10)
        check("D", "tile proxy refuses without a key", t.status_code == 404, J(t).get("detail"))
    finally:
        p.terminate()


def write_report():
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, "e2e_results.json"), "w", encoding="utf-8") as f:
        json.dump({"generated_at_utc": datetime.now(timezone.utc).isoformat(), "checks": RESULTS}, f, indent=1)
    ok = sum(1 for r in RESULTS if r["result"] == "PASS")
    bad = sum(1 for r in RESULTS if r["result"] == "FAIL")
    L = ["# Varuna end-to-end report", "",
         f"Generated {datetime.now(timezone.utc).isoformat()} by `Backend/scripts/e2e_check.py` through the HTTP API "
         "(A: live server, B: mock failing provider, C: offline instance, D: missing-key configuration).", "",
         f"**{ok} PASS, {bad} FAIL** (only executed checks are listed).", "",
         "| Part | Check | Result | Evidence |", "|---|---|---|---|"]
    L += [f"| {r['section']} | {r['check']} | {r['result']} | {r['evidence'].replace('|', '/')} |" for r in RESULTS]
    with open(os.path.join(DOCS, "E2E_REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print(f"\n{ok} PASS, {bad} FAIL -> docs/E2E_REPORT.md")
    return bad


if __name__ == "__main__":
    base = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else "http://127.0.0.1:8000"
    for part in (lambda: part_a(base), part_b, part_c, part_d):
        try:
            part()
        except Exception as e:
            import traceback
            traceback.print_exc()
            RESULTS.append({"section": "?", "check": "part crashed", "result": "FAIL", "evidence": repr(e)[:300]})
    sys.exit(1 if write_report() else 0)
