"""
Capture documentation screenshots of the running VARUNA UI (headless Microsoft Edge / Chrome via the DevTools protocol).

  python scripts/capture_screenshots.py [--base http://127.0.0.1:8000] [--browser PATH] [--out ../docs/screenshots]
                                        [--width 1920] [--height 1080]

Needs `websocket-client` (Backend/requirements-dev.txt) and a server started with DEMO_CYCLONE_MODE=true (the
rerouting screenshot injects a controlled test cyclone, labelled CONTROLLED, and removes it afterwards).
Plans Chennai -> Singapore and captures every main view: route planning, CII, weather penalty, weather,
directions, decision & data, voyage simulator, dynamic rerouting, logs and the offline-basemap fallback.
Only the UI is driven; nothing in the application is changed. Writes PNGs and a manifest (capture.json).
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

import requests
import websocket

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(os.path.dirname(BACKEND), "docs", "screenshots")
BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]


def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def find_browser():
    for name in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        path = shutil.which(name)
        if path:
            return path
    return next((p for p in BROWSER_CANDIDATES if os.path.exists(p)), None)


def main():
    base = arg("--base", "http://127.0.0.1:8000")
    out = os.path.abspath(arg("--out", DEFAULT_OUT))
    width, height = int(arg("--width", "1920")), int(arg("--height", "1080"))
    browser = arg("--browser", None) or find_browser()
    if not browser:
        sys.exit("No Edge / Chrome found: pass --browser PATH")
    os.makedirs(out, exist_ok=True)
    health = requests.get(f"{base}/health", timeout=10).json()
    profile = tempfile.mkdtemp(prefix="varuna_screens_")
    proc = subprocess.Popen([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},{height}",
                             "--remote-debugging-port=9336", "--remote-allow-origins=http://127.0.0.1:9336",
                             f"--user-data-dir={profile}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    shots = []
    try:
        page = None
        for _ in range(60):
            try:
                page = next(t for t in requests.get("http://127.0.0.1:9336/json", timeout=1).json() if t["type"] == "page")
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
            t0 = time.time()
            while time.time() - t0 < timeout:
                if js(expr):
                    return True
                time.sleep(1)
            return False

        def tab(name, settle=2.0):
            js(f"document.querySelector('[data-tab={name}]').click()")
            time.sleep(settle)

        def shot(name, title):
            path = os.path.join(out, name)
            with open(path, "wb") as f:
                f.write(base64.b64decode(cmd("Page.captureScreenshot", format="png")["data"]))
            shots.append({"file": name, "title": title, "status_badge": js("document.getElementById('backend-status-badge')?.innerText")})
            print(f"  {name:32s} {title}")

        requests.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10)
        cmd("Page.enable")
        cmd("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        cmd("Page.navigate", url=f"{base}/")
        if not wait("!!(window.__varuna && window.__varuna.state.backendRouteData)"):
            sys.exit("the app did not compute its default voyage")
        js("var s=document.getElementById('select-start-port'); s.value='chennai'; s.dispatchEvent(new Event('change'))")
        if not wait("(window.__varuna.state.backendRouteData||{})._startPortId==='chennai'"):
            sys.exit("Chennai -> Singapore was not computed")
        time.sleep(4)
        tab("routing")
        shot("01_route_planning.png", "Route planning: four labelled candidates, Chennai -> Singapore")
        tab("cii")
        shot("02_cii_rating.png", "Indicative voyage CII and CO2 per candidate")
        tab("penalty")
        shot("03_weather_penalty.png", "Weather penalty: forecast at each segment's ETA")
        tab("weather", 5)
        shot("04_weather_forecast.png", "Weather: model forecast at each waypoint ETA along the route")
        tab("directions")
        shot("05_directions.png", "Turn-by-turn directions from the voyage plan")
        tab("explain")
        wait("document.querySelectorAll('#providers-body tr').length > 10", 30)
        shot("06_decision_and_data.png", "Decision explanation and live data-source status")
        tab("voyage")
        js("document.querySelector('.sim-speed-btn[data-spd=\"5\"]').click()")
        js("document.getElementById('btn-voyage-play').click()")
        time.sleep(1.5)        # 5x playback covers a Chennai -> Singapore voyage in ~6 s: capture it under way
        shot("07_voyage_simulator.png", "Voyage simulator following the planned voyage")
        js("document.getElementById('select-test-cyclone').value='severe'")
        js("document.getElementById('btn-inject-cyclone').click()")
        if wait("document.getElementById('tray-title-text').innerText.includes('REROUTED')", 240):
            js("document.getElementById('btn-voyage-play').click()")
            time.sleep(1)
            tab("directions", 3)
            shot("08_dynamic_rerouting.png", "Dynamic rerouting after a severe (controlled) cyclone ahead of the vessel")
        else:
            print("  (no reroute within 240 s; rerouting screenshot skipped)")
        tab("logs")
        shot("09_event_log.png", "Event log of the voyage")
        requests.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10)
        cmd("Network.enable")
        cmd("Network.setBlockedURLs", urls=["*arcgisonline.com*", "*openstreetmap.org*", "*maptiler.com*"])
        cmd("Network.setCacheDisabled", cacheDisabled=True)
        cmd("Page.navigate", url=f"{base}/")
        wait("!!(window.__varuna && window.__varuna.state.backendRouteData)")
        if wait("(document.getElementById('legend-basemap')||{}).innerText && document.getElementById('legend-basemap').innerText.includes('offline')", 60):
            time.sleep(3)
            shot("10_offline_basemap.png", "Automatic fallback to the bundled offline coastline when tiles are unreachable")
        ws.close()
    finally:
        proc.terminate()
        requests.delete(f"{base}/api/hazards/cyclones/controlled", timeout=10)
        shutil.rmtree(profile, ignore_errors=True)
    manifest = {"captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "base": base,
                "backend_version": health.get("version"), "demo_mode": health.get("demo_mode"),
                "viewport": f"{width}x{height}", "screenshots": shots}
    with open(os.path.join(out, "capture.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    print(f"\n{len(shots)} screenshots -> {out}")
    return 0 if len(shots) >= 9 else 1


if __name__ == "__main__":
    sys.exit(main())
