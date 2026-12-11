"""
API-level integration tests against real backend processes (DEMO_MODE: no external calls).

Server A  DEMO_MODE, admin API enabled with a token  -> authorisation, input validation, CORS,
          frontend serving, Chennai -> Singapore route + voyage monitoring end to end.
Server B  coastline dataset missing, admin API not configured -> fail-safe 503s, admin hidden.
Run:  python tests/test_api_security.py   (from the Backend folder; uses ports 8031 / 8032)
"""
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

import requests

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN = "test-admin-token-0123456789"
ROUTE_BODY = {"start_lat": 13.0833, "start_lon": 80.30, "destination_lat": 1.2644, "destination_lon": 103.84,
              "speed": 18.0, "draft": 14.5, "ship_type": "container"}


def start(port, env_extra):
    tmp = tempfile.mkdtemp(prefix="varuna_api_")
    env = {k: v for k, v in os.environ.items() if not k.startswith("VARUNA_") and k not in ("DEMO_MODE", "DEMO_CYCLONE_MODE")}
    env.update(PORT=str(port), PYTHONIOENCODING="utf-8", VARUNA_CACHE_DIR=tmp, DEMO_MODE="true", **env_extra)
    log = open(os.path.join(tmp, "server.log"), "w")
    p = subprocess.Popen([sys.executable, "main.py"], cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    for _ in range(240):
        try:
            if requests.get(f"{base}/health", timeout=1).status_code == 200:
                return p, base
        except requests.RequestException:
            pass
        if p.poll() is not None:
            break
        time.sleep(0.5)
    p.kill()
    raise RuntimeError(f"backend on port {port} did not start (log: {log.name})")


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print(f"  [PASS] {msg}")


def server_a():
    p, base = start(8031, {"VARUNA_ENABLE_ADMIN_API": "true", "VARUNA_ADMIN_TOKEN": TOKEN})
    try:
        h = requests.get(f"{base}/health", timeout=10).json()
        check(h["routing_available"] and h["demo_mode"], "health: routing available, demo mode reported")
        check(requests.get(f"{base}/docs", timeout=10).status_code == 404, "interactive API docs disabled by default")

        # --- administrative access
        url = f"{base}/api/admin/outage"
        check(requests.post(url, json={"weather": True}, timeout=10).status_code == 401, "admin: no token -> 401")
        check(requests.post(url, json={"weather": True}, headers={"Authorization": "Bearer wrong"},
                            timeout=10).status_code == 401, "admin: wrong token -> 401")
        ok = requests.post(url, json={"weather": False, "cyclone": False},
                           headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10)
        check(ok.status_code == 200, "admin: valid token -> 200")

        # --- CORS: only configured origins
        pre = lambda origin: requests.options(f"{base}/api/route/calculate", timeout=10, headers={
            "Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
        check("access-control-allow-origin" not in pre("https://evil.example").headers, "CORS: foreign origin refused")
        check(pre("http://127.0.0.1:8000").headers.get("access-control-allow-origin") == "http://127.0.0.1:8000",
              "CORS: local UI origin allowed")

        # --- invalid inputs -> 422 with no internals
        post = lambda path, body: requests.post(f"{base}{path}", json=body, timeout=60)
        bad = [post("/api/route/calculate", dict(ROUTE_BODY, start_lat=200)),
               post("/api/route/calculate", dict(ROUTE_BODY, ship_type="x" * 100)),
               post("/api/route/calculate", dict(ROUTE_BODY, vessel_overrides={"hs_limit_m": 1e9})),
               post("/api/route/calculate", dict(ROUTE_BODY, speed=99)),
               post("/api/voyage/monitor", {"route": [{"lat": 13, "lon": 80.3}, {"lat": 12, "lon": 82}], "current_index": 5,
                                            "departure_time": datetime.now(timezone.utc).isoformat(),
                                            "destination_lat": 1.26, "destination_lon": 103.84}),
               post("/api/voyage/monitor", {"route": [{"lat": 95, "lon": 80.3}, {"lat": 12, "lon": 82}], "current_index": 0,
                                            "departure_time": datetime.now(timezone.utc).isoformat(),
                                            "destination_lat": 1.26, "destination_lon": 103.84}),
               post("/api/hazards/cyclones/controlled", {"lat": 10, "lon": 80, "r34_km": 1e9}),
               requests.get(f"{base}/api/weather/point?lat=100&lon=80", timeout=10)]
        check(all(r.status_code == 422 for r in bad), f"invalid inputs rejected with 422 ({[r.status_code for r in bad]})")
        check(all("Traceback" not in r.text and BACKEND not in r.text for r in bad), "error bodies leak no internals")
        prov = requests.get(f"{base}/api/providers", timeout=30).json()
        check(all("/" not in f and "\\" not in f for f in prov.get("env_files_loaded", [])), "providers: no server paths")
        st = requests.get(f"{base}/api/status", timeout=30).json()
        check(st["mode"] == "DEMO" and st["demo_notice"] and "GEBCO" in " ".join(st["core"]["components"]),
              "status: DEMO labelled explicitly, GEBCO dataset named")

        # --- frontend served by the backend (single canonical copy)
        idx = requests.get(f"{base}/", timeout=10)
        check(idx.ok and "voyageOverride" in idx.text and "ETOPO" not in idx.text, "frontend: canonical index.html served")
        check(requests.get(f"{base}/vendor/leaflet.js", timeout=10).ok and requests.get(f"{base}/project/", timeout=10).ok,
              "frontend: vendor assets and legacy /project path served")

        # --- Chennai -> Singapore end to end (demo mode)
        r = post("/api/route/calculate", ROUTE_BODY)
        check(r.status_code == 200, "Chennai -> Singapore computed (demo mode)")
        d = r.json()
        check(d["demo_mode"] and d["data_provenance"]["weather"]["synthetic_points"] > 0
              and d["data_provenance"]["weather"]["live_model_points"] == 0, "route: synthetic data labelled, never live")
        check(d["land_safety_validation"]["all_routes_100_percent_water"] and d["route_validity"]["water_only"],
              f"route: water-only; validity {d['route_validity']['status']} ({d['route_validity']['problems']})")
        check("not a certified navigation system" in d["disclaimer"], "route: decision-support disclaimer present")
        pm = d["priority_metrics"]["recommended"]
        plan = d["route_analyses"]["recommended"]["plan"]["waypoints"]
        i = len(plan) // 3
        mon = post("/api/voyage/monitor", {
            "route": d["recommended_route"], "current_index": i, "departure_time": d["departure_time_utc"],
            "speed": 18.0, "speed_factor": 0.75, "draft": 14.5, "ship_type": "container",
            "destination_lat": 1.2644, "destination_lon": 103.84, "destination_name": "Singapore", "auto_reroute": False,
            "progress": {"elapsed_h": plan[i]["eta_hours"], "sailed_fuel_t": plan[i]["cum_fuel_t"]}})
        check(mon.status_code == 200, "voyage monitor answered")
        m = mon.json()
        check(m["position"]["history_source"] == "client_progress"
              and abs(m["position"]["elapsed_h"] - plan[i]["eta_hours"]) < 0.01, "monitor: sailed history preserved")
        check(m["current"]["entry"]["eta_hours"] > pm["eta_hours"], "monitor: slower speed -> later arrival for the remainder")
        check(requests.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10).ok,
              "controlled-cyclone clear allowed in demo cyclone mode")
    finally:
        p.terminate()
        p.wait(timeout=20)


def server_b():
    p, base = start(8032, {"VARUNA_LAND_MASK_PATH": os.path.join(tempfile.gettempdir(), "no_such_coastline.json")})
    try:
        h = requests.get(f"{base}/health", timeout=10).json()
        check(h["routing_available"] is False and h["status"] == "degraded", "missing coastline: health degraded")
        r = requests.post(f"{base}/api/route/calculate", json=ROUTE_BODY, timeout=60)
        check(r.status_code == 503 and "Routing unavailable" in r.json()["detail"], "missing coastline: route -> 503")
        check(requests.get(f"{base}/api/land", timeout=10).status_code == 503, "missing coastline: /api/land -> 503")
        st = requests.get(f"{base}/api/status", timeout=30).json()
        check(st["core"]["land_mask_available"] is False and not st["core"]["available"], "status reports the missing mask")
        check(requests.post(f"{base}/api/admin/outage", json={"weather": True}, timeout=10).status_code == 404,
              "admin API disabled by default (404)")
    finally:
        p.terminate()
        p.wait(timeout=20)


if __name__ == "__main__":
    for part in (server_a, server_b):
        print(f"== {part.__name__}")
        part()
    print("ALL API SECURITY / INTEGRATION TESTS PASSED")
