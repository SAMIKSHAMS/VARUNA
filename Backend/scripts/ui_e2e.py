"""
Browser-level end-to-end check of the real UI (headless Microsoft Edge / Chrome via the DevTools protocol).

  python scripts/ui_e2e.py [--base http://127.0.0.1:8000] [--browser "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"]

Needs the `websocket-client` package (pip install websocket-client) and a server started with
DEMO_CYCLONE_MODE=true. Steps: load the app, choose Chennai -> Singapore, verify the map / cards /
directions / provider table are filled from the backend, run the voyage simulation, inject a severe
controlled cyclone ahead of the vessel, wait for the monitor to reroute, verify that the map, tray
metrics and directions are replaced; then block the basemap tile host and verify the automatic
fallback to the offline coastline. Screenshots go to ../docs/evidence/.
"""
import base64
import json
import os
import subprocess
import sys
import time

import requests
import websocket

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVID = os.path.join(os.path.dirname(BACKEND), "docs", "evidence")
RESULTS = []


def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def check(name, ok, evidence=""):
    RESULTS.append({"check": name, "result": "PASS" if ok else "FAIL", "evidence": str(evidence)[:300]})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} :: {str(evidence)[:150]}")


def main():
    base = arg("--base", "http://127.0.0.1:8000")
    browser = arg("--browser", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    os.makedirs(EVID, exist_ok=True)
    prof = os.path.join(os.environ.get("TEMP", "/tmp"), "varuna_ui_e2e_profile")
    proc = subprocess.Popen([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1680,1000",
                             "--remote-debugging-port=9335", "--remote-allow-origins=http://127.0.0.1:9335",
                             f"--user-data-dir={prof}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                page = next(t for t in requests.get("http://127.0.0.1:9335/json", timeout=1).json() if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.3)
        ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=300)
        mid = [0]

        def cmd(method, **params):
            mid[0] += 1
            ws.send(json.dumps({"id": mid[0], "method": method, "params": params}))
            while True:
                m = json.loads(ws.recv())
                if m.get("id") == mid[0]:
                    return m.get("result", {})

        def js(expr):
            return cmd("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True).get("result", {}).get("value")

        def wait(expr, timeout=180):
            t = time.time()
            while time.time() - t < timeout:
                if js(expr):
                    return True
                time.sleep(1)
            return False

        def shot(name):
            open(os.path.join(EVID, name), "wb").write(base64.b64decode(cmd("Page.captureScreenshot", format="png")["data"]))

        requests.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10)
        cmd("Page.enable")
        cmd("Network.enable")
        cmd("Network.setCacheDisabled", cacheDisabled=True)
        cmd("Page.navigate", url=f"{base}/")
        check("app loads and computes the default voyage", wait("!!(window.__varuna && window.__varuna.state.backendRouteData)"),
              js("document.getElementById('backend-status-badge')?.innerText"))
        # Chennai -> Singapore
        js("var s=document.getElementById('select-start-port'); s.value='chennai'; s.dispatchEvent(new Event('change'))")
        ok = wait("(window.__varuna.state.backendRouteData||{})._startPortId==='chennai'")
        d = js("JSON.stringify((function(d){return {dist:d.priority_metrics.recommended.distance_km, eta:d.priority_metrics.recommended.eta_hours, fuel:d.priority_metrics.recommended.fuel_tons, n:d.candidate_routes.length}})(window.__varuna.state.backendRouteData))")
        check("Chennai -> Singapore computed from the backend", ok, d)
        time.sleep(2)
        check("tray shows backend distance / ETA / fuel", js("document.getElementById('stat-distance').innerText.includes('km')"),
              js("[...['stat-distance','stat-time','stat-fuel','stat-safety','stat-cii']].map(i=>document.getElementById(i).innerText).join(' | ')"))
        js("document.querySelector('[data-tab=directions]').click()")
        time.sleep(1)
        n_legs = js("document.querySelectorAll('#directions-body tr').length")
        summary = js("document.getElementById('dir-summary').innerText")
        check("directions tab filled from the plan legs", (n_legs or 0) >= 2, f"{n_legs} legs; {summary}")
        js("document.querySelector('[data-tab=explain]').click()")
        wait("document.querySelectorAll('#providers-body tr').length > 10", 30)
        check("provider status table filled from /api/providers", js("document.querySelectorAll('#providers-body tr').length") >= 15,
              js("[...document.querySelectorAll('#providers-body tr')].slice(0,5).map(r=>r.cells[0].innerText+'='+r.cells[2].innerText).join(', ')"))
        shot("ui_chennai_singapore_plan.png")
        # simulation + severe cyclone
        js("document.querySelector('[data-tab=voyage]').click()")
        js("document.querySelector('.sim-speed-btn[data-spd=\"5\"]').click()")
        js("document.getElementById('btn-voyage-play').click()")
        time.sleep(2)
        sim_eta = js("document.getElementById('sim-rem-eta').innerText")
        check("simulator uses the dashboard plan (same arrival)", sim_eta and js(
            "document.getElementById('sim-rem-eta').innerText.includes(new Date(window.__varuna.state.backendRouteData.priority_metrics[window.__varuna.state.currentRoutePriority].arrival_time_utc).toISOString().slice(0,16).replace('T',' '))"),
            sim_eta)
        js("document.getElementById('select-test-cyclone').value='severe'")
        js("document.getElementById('btn-inject-cyclone').click()")
        before = js("document.getElementById('stat-time').innerText + ' / ' + document.getElementById('stat-fuel').innerText")
        rer = wait("document.getElementById('tray-title-text').innerText.includes('REROUTED')", 240)
        check("severe cyclone -> monitor reroutes in the UI", rer, js("document.getElementById('tray-description').innerText"))
        after = js("document.getElementById('stat-time').innerText + ' / ' + document.getElementById('stat-fuel').innerText")
        check("tray ETA / fuel refreshed after the reroute", rer and after != before, f"{before} -> {after}")
        js("document.getElementById('btn-voyage-play').click()")
        time.sleep(1)
        js("document.querySelector('[data-tab=directions]').click()")
        time.sleep(1)
        check("directions replaced by the rerouted legs", js("document.getElementById('dir-route-name').innerText.includes('Voyage after')")
              and js("document.getElementById('dir-summary').innerText.includes('already sailed')")
              and js("[...document.querySelectorAll('#directions-body tr')].some(r=>r.cells[0].innerText.includes('new'))"),
              js("document.getElementById('dir-summary').innerText"))
        check("cyclone drawn as red cyclone symbol with wind radii", js("document.querySelectorAll('.cyclone-icon svg').length") >= 1,
              js("[...document.querySelectorAll('.cy-tooltip')].map(e=>e.innerText).join('; ')"))
        shot("ui_chennai_singapore_reroute.png")
        requests.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10)
        # basemap failure -> offline coastline
        cmd("Network.setBlockedURLs", urls=["*arcgisonline.com*", "*openstreetmap.org*", "*maptiler.com*"])
        cmd("Network.setCacheDisabled", cacheDisabled=True)
        cmd("Page.navigate", url=f"{base}/")
        wait("!!(window.__varuna && window.__varuna.state.backendRouteData)")
        fell_back = wait("(document.getElementById('legend-basemap')||{}).innerText && document.getElementById('legend-basemap').innerText.includes('offline')", 60)
        check("tile host blocked -> automatic offline coastline basemap", fell_back, js("document.getElementById('legend-basemap').innerText"))
        time.sleep(2)
        shot("ui_offline_basemap.png")
        ws.close()
    finally:
        proc.terminate()
        requests.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10)
    with open(os.path.join(EVID, "ui_e2e_results.json"), "w", encoding="utf-8") as f:
        json.dump(RESULTS, f, indent=1)
    bad = sum(1 for r in RESULTS if r["result"] == "FAIL")
    print(f"\n{len(RESULTS) - bad} PASS, {bad} FAIL (screenshots in docs/evidence/)")
    return bad


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
