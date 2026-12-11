"""
Integration-layer tests (no network): provider response validation, recovery after an outage,
extended weather fields in the safety model, GDACS cone + malformed data, the JTWC / IBTrACS
cross-check parsers, configuration loading / validation, map configuration secrecy, GEBCO
bathymetry sanity and port-registry sanity.
Run:  python tests/test_integrations.py   (from the Backend folder)
"""
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from services import bathymetry, config, net
from services import cyclone_crosscheck as X
from services import cyclone_service as C
from services import weather_service as W

_TMP = tempfile.mkdtemp(prefix="varuna_test_")
W.FC_DISK_CACHE = os.path.join(_TMP, "fc.pkl")          # mocked data must never reach the real caches
C.DISK_CACHE = os.path.join(_TMP, "cy.json")
T0 = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


class Resp:
    def __init__(self, status, payload=None, text=None):
        self.status_code, self._payload, self.headers = status, payload, {}
        self.text = text if text is not None else str(payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code}", response=self)


def series(kind, n=1, hours=240, unit_override=None, bad_len=None, junk=None):
    times = [(T0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(hours)]
    if kind == "marine":
        vars_ = {"wave_height": 2.0, "wave_direction": 270, "wave_period": 9.0, "swell_wave_height": 1.5,
                 "swell_wave_direction": 250, "swell_wave_period": 11.0, "wind_wave_height": 0.8,
                 "ocean_current_velocity": 0.6, "ocean_current_direction": 90}
        units = {"wave_height": "m", "ocean_current_velocity": "kn", "wave_period": "s", "swell_wave_height": "m",
                 "swell_wave_period": "s", "wind_wave_height": "m"}
    else:
        vars_ = {"wind_speed_10m": 20.0, "wind_direction_10m": 200, "wind_gusts_10m": 30.0, "precipitation": 1.2,
                 "visibility": 1500.0, "pressure_msl": 1004.0}
        units = {"wind_speed_10m": "kn", "wind_gusts_10m": "kn", "precipitation": "mm", "visibility": "m",
                 "pressure_msl": "hPa"}
    units.update(unit_override or {})
    hourly = {"time": times}
    for k, v in vars_.items():
        hourly[k] = [v] * hours
    if bad_len:
        hourly[bad_len] = hourly[bad_len][:-5]
    if junk:
        hourly[junk] = ["n/a"] * hours
    item = {"hourly": hourly, "hourly_units": units}
    return item if n == 1 else [item] * n


CALLS = []


def install(handler):
    def fake_get(url, params=None, timeout=None, headers=None):
        CALLS.append(url)
        return handler(url, params or {})
    net._session.get = fake_get


def reset():
    CALLS.clear()
    W.clear_cache()
    for name in (W.MARINE_SOURCE, W.FORECAST_SOURCE, C.SOURCE, X.JTWC_SOURCE, X.IBTRACS_SOURCE):
        net.reset(name)
    W.BUDGET._events.clear()
    W._schema.update(issues=0, dropped_variables=0, recent=[])


PT = [{"lat": 10.0, "lon": 85.0, "eta_epoch": time.time() + 3 * 3600}]


def test_extended_fields_parsed_and_used():
    reset()
    install(lambda url, p: Resp(200, series("marine" if "marine" in url else "wind")))
    o = W.get_route_forecast_batch(PT)[0]
    assert o["source"] == "forecast"
    assert o["wind_gusts_kt"] == 30.0 and o["visibility_m"] == 1500.0 and o["swell_wave_height_m"] == 1.5
    assert set(W.EXTRA_NAMES) <= set(o["extra_fields_available"])
    from services.vessel_profiles import resolve
    from safety_engine.safety_risk import assess_point
    v = resolve("container")                      # wind limit 40 kt -> gust limit 52 kt
    base = dict(o, cyclone_risk=0, coast_clearance_km=200, depth_status="ok", depth_m=3000, required_depth_m=17.4)
    with_gust = assess_point(dict(base, wind_gusts_kt=60.0), v)
    calm_gust = assess_point(dict(base, wind_gusts_kt=10.0), v)
    assert with_gust["risk_components"]["wind"] > calm_gust["risk_components"]["wind"]
    assert assess_point(base, v)["risk_components"]["visibility"] == 60.0            # 1.5 km < 1 NM
    assert assess_point(dict(base, visibility_m=20000), v)["risk_components"]["visibility"] == 10.0


def test_unit_conversion_and_unknown_unit():
    reset()
    install(lambda url, p: Resp(200, series("marine") if "marine" in url else
                                series("wind", unit_override={"wind_speed_10m": "km/h", "pressure_msl": "bar"})))
    o = W.get_route_forecast_batch(PT)[0]
    assert abs(o["wind_speed_kt"] - 20.0 / 1.852) < 0.01           # converted, not misread
    assert o["pressure_hpa"] is None                                # unknown unit dropped
    assert W._schema["dropped_variables"] >= 1


def test_malformed_responses_rejected():
    for bad in ({"error": True}, {"hourly": {"time": []}}, [series("marine")] * 3, "not json"):
        reset()
        install(lambda url, p, bad=bad: Resp(200, bad))
        o = W.get_route_forecast_batch(PT)[0]
        assert o["source"] == "unavailable" and o["wave_height_m"] is None, bad
        assert W._schema["issues"] >= 1
        assert W.get_weather_status()["sources"]["marine"]["mode"] != "LIVE", bad   # unusable payload = failure
    reset()
    install(lambda url, p: Resp(200, series("marine", bad_len="wave_height", junk="wave_period") if "marine" in url
                                else series("wind")))
    o = W.get_route_forecast_batch(PT)[0]
    assert o["wave_height_m"] is None and o["wave_period_s"] is None and o["current_speed_kt"] == 0.6
    assert o["source"] == "forecast_partial"


def test_recovery_after_outage():
    reset()
    state = {"down": True}
    install(lambda url, p: Resp(503, {"error": True}) if state["down"] else
            Resp(200, series("marine" if "marine" in url else "wind")))
    assert W.get_route_forecast_batch(PT)[0]["source"] == "unavailable"
    W.get_route_forecast_batch(PT)
    for e in W._cache.values():
        e["attempted"] = 0
    W.get_route_forecast_batch(PT)                    # 2nd failure opens the circuit
    assert W.get_weather_status()["mode"] in ("OFFLINE", "DEGRADED")
    state["down"] = False
    for name in (W.MARINE_SOURCE, W.FORECAST_SOURCE):  # cool-down elapses
        net._src(name)["blocked_until"] = 0.0
    for e in W._cache.values():
        e["attempted"] = 0
    o = W.get_route_forecast_batch(PT)[0]
    assert o["source"] == "forecast" and W.get_weather_status()["mode"] == "LIVE"


def _ring(lat, lon, r):
    import math
    return [[lon + r * math.cos(math.radians(a)), lat + r * math.sin(math.radians(a))] for a in range(0, 361, 10)]


def test_gdacs_cone_and_malformed():
    props = {"eventid": 9, "episodeid": 1, "name": "Tropical Cyclone TEST-26", "todate": "2026-10-11T12:00:00",
             "severitydata": {"severity": 150.0, "severitytext": "Tropical Storm"}}
    feats = [{"geometry": {"type": "Polygon", "coordinates": [_ring(12.0, 88.0, 1.0)]},
              "properties": {"featuretype": "WindRadii", "polygonlabel": "11/10 12:00", "Class": "Poly_Green"}},
             {"geometry": {"type": "Polygon", "coordinates": [_ring(14.0, 87.0, 3.0)]},
              "properties": {"polygonlabel": "Uncertainty Cones", "Class": "Poly_Cones"}},
             "garbage", {"geometry": None, "properties": None}]
    c = C.parse_gdacs_geometry({"features": feats}, props)
    assert len(c["uncertainty_cone"]) == 1 and len(c["track"]) == 1
    from services.hazard_engine import annotate_weather
    w = [{"lat": 14.0, "lon": 87.0, "eta_epoch": time.time()}, {"lat": 0.0, "lon": 60.0, "eta_epoch": time.time()}]
    annotate_weather(w, [c], time.time())
    assert w[0]["in_uncertainty_cone"] and not w[1]["in_uncertainty_cone"]
    for bad in ({"type": "x"}, None, {"features": "no"}):
        try:
            C.parse_gdacs_geometry(bad, props)
            assert False, bad
        except ValueError:
            pass
    reset()
    install(lambda url, p: Resp(200, {"unexpected": True}))
    try:
        C._fetch_live()
        assert False
    except net.SourceUnavailable:
        pass


JTWC_SAMPLE = """<?xml version="1.0"?><rss version="2.0"><channel><title>JTWC</title>
<item><title>Current Northwest Pacific/North Indian Ocean* Tropical Systems</title><description><![CDATA[
<p><b>Tropical Cyclone 03B (Example) Warning #05 </b><br> <b>Issued at 11/1500Z<b><ul><li>x</li></ul>
<p><b>Typhoon 27W (Koguma) Warning #27 </b><br> <b>Issued at 11/1500Z<b>]]></description></item>
<item><title>Current Southern Hemisphere Tropical Systems</title><description><![CDATA[<ul><li>No Current Tropical Cyclone Warnings.</li></ul>]]></description></item>
</channel></rss>"""


def test_crosscheck_parsers_and_compare():
    s = X.parse_jtwc_rss(JTWC_SAMPLE)
    assert [(x["id"], x["name"], x["indian_ocean"]) for x in s] == [("03B", "EXAMPLE", True), ("27W", "KOGUMA", False)]
    now = datetime(2026, 10, 11, 12, tzinfo=timezone.utc)
    csv_text = ("SID,SEASON,NUMBER,BASIN,SUBBASIN,NAME,ISO_TIME,NATURE,LAT,LON,WMO_WIND,USA_WIND\n"
                " ,Year, , , , , , ,degrees_north,degrees_east,kts,kts\n"
                "2026A,2026,1,NI,BB,EXAMPLE,2026-10-11 06:00:00,TS,14.0,88.0,,45\n"
                "2026B,2026,2,WP,MM,KOGUMA,2026-10-11 06:00:00,TS,26.0,147.0,,100\n"
                "2025C,2025,3,SI,MM,OLDSTORM,2026-09-01 06:00:00,TS,-14.0,70.0,,50\n")
    ib = X.parse_ibtracs_active(csv_text, now)
    assert [(x["name"], x["wind_kt"]) for x in ib] == [("EXAMPLE", 45.0)]
    try:
        X.parse_jtwc_rss("<html>nope</html>")
        assert False
    except ValueError:
        pass
    X._cache.update(jtwc=s, ibtracs=ib, jtwc_error=None, ibtracs_error=None)
    assert X.compare([{"name": "Tropical Cyclone EXAMPLE-26", "source": "live_gdacs"}])["status"] == "CONSISTENT"
    assert X.compare([])["status"] == "MISMATCH"
    X._cache.update(ibtracs=None, ibtracs_error="timeout")
    assert X.compare([])["status"] == "PARTIAL"


def test_env_loading_and_validation():
    path = os.path.join(_TMP, ".env")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# comment\nVARUNA_TEST_A=from_file\nVARUNA_TEST_B='quoted'  # trailing comment\nnot a pair\n")
    os.environ["VARUNA_TEST_B"] = "from_env"          # the real environment wins
    n_issues = len(config.ISSUES)
    config._load_env_files([path])
    assert os.environ["VARUNA_TEST_A"] == "from_file" and os.environ["VARUNA_TEST_B"] == "from_env"
    assert len(config.ISSUES) == n_issues + 1          # 'not a pair' reported
    os.environ["VARUNA_TEST_NUM"] = "abc"
    assert config._float("VARUNA_TEST_NUM", 5.0) == 5.0 and any(i["key"] == "VARUNA_TEST_NUM" for i in config.ISSUES)
    old = (config.MAP_TILE_PROVIDER, config.MAPTILER_API_KEY)
    try:
        config.MAP_TILE_PROVIDER, config.MAPTILER_API_KEY = "maptiler", None
        assert any(i["key"] == "MAPTILER_API_KEY" and i["level"] == "error" for i in config.validate())
        from services.providers import map_config
        assert map_config()["provider"] == "esri"                       # safe fallback without the key
        config.MAPTILER_API_KEY = "secret-key-123"
        mc = map_config()
        assert mc["provider"] == "maptiler" and mc["tile_url"].startswith("/api/tiles/")
        assert "secret-key-123" not in str(mc)                          # never sent to the browser
    finally:
        config.MAP_TILE_PROVIDER, config.MAPTILER_API_KEY = old


def test_gebco_bathymetry_sanity():
    assert bathymetry.available() and "GEBCO" in bathymetry.SOURCE
    assert bathymetry.depth_m(15.0, 65.0) > 3000                       # Arabian Sea abyssal plain
    assert bathymetry.depth_m(2.76, 101.28) >= 25                      # Malacca traffic lane
    assert bathymetry.classify(1.17, 103.85, 14.5)[0] == "unverified"  # Singapore Strait stays unverified
    assert bathymetry.depth_m(20.0, 80.0) == 0                         # land (central India)
    chk = bathymetry.route_draft_check([{"lat": 20.5, "lon": 90.0}, {"lat": 21.6, "lon": 91.3}], 14.5,
                                       port_ends=(False, False))
    assert chk["status"] == "CONFLICT"                                 # shallow shelf off Chittagong


def test_port_registry_sanity():
    from services.ports import PORTS
    from routing_engine.clearance import clearance_km
    from routing_engine.engine import snap_to_water, haversine_km
    from services.routing_service import port_access
    river_ports = []
    for p in PORTS:
        s = snap_to_water(p["lat"], p["lng"])
        assert clearance_km(*s) < 60, p["id"]                            # route end is next to a coast
        if haversine_km(p["lat"], p["lng"], *s) > 10:
            river_ports.append(p["id"])
            # such a port must be disclosed in every response that uses it
            pa = port_access((p["lat"], p["lng"]), (1.2644, 103.84))
            assert pa and pa[0]["role"] == "origin" and "NOT included" in pa[0]["note"], p["id"]
    assert river_ports == ["kolkata"], river_ports                         # Hooghly river port (~71 km inland)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"[PASS] {t.__name__}")
    print(f"ALL {len(tests)} INTEGRATION TESTS PASSED")
