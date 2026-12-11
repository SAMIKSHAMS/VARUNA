"""
Weather / cyclone data resilience with a mocked HTTP layer (no network):
success, HTTP 429, HTTP 500, timeout, stale cache, beyond-horizon, partial coverage,
missing / present API key, call budget, and the GDACS parser on a fixture that copies the
real getgeometry structure. Run:  python tests/test_data_resilience.py
"""
import importlib
import os
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from services import config, net
from services import weather_service as W
from services import cyclone_service as C
import tempfile

# Never let mocked series reach the real on-disk caches
_TMP = tempfile.mkdtemp(prefix="varuna_test_")
W.FC_DISK_CACHE = os.path.join(_TMP, "forecast_cache.pkl")
C.DISK_CACHE = os.path.join(_TMP, "cyclones.json")

T0 = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


class Resp:
    def __init__(self, status, payload=None, headers=None):
        self.status_code, self._payload, self.headers = status, payload, headers or {}
        self.text = str(payload)

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} error", response=self)


def series(n_locs, hours=240, marine=True, nulls=False):
    times = [(T0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(hours)]
    if marine:
        h = {"time": times, "wave_height": [None if nulls else 1.5] * hours, "wave_direction": [None if nulls else 200] * hours,
             "ocean_current_velocity": [None if nulls else 0.5] * hours, "ocean_current_direction": [None if nulls else 90] * hours}
    else:
        h = {"time": times, "wind_speed_10m": [12.0] * hours, "wind_direction_10m": [220] * hours}
    return [{"hourly": h} for _ in range(n_locs)]


CALLS = []


def install(handler):
    def fake_get(url, params=None, timeout=None):
        CALLS.append((url, dict(params or {})))
        return handler(url, params or {})
    net._session.get = fake_get


def reset():
    CALLS.clear()
    W.clear_cache()
    for name in (W.MARINE_SOURCE, W.FORECAST_SOURCE, C.SOURCE):
        net.reset(name)
    W.BUDGET._events.clear()


def nloc(params):
    return len(str(params["latitude"]).split(","))


def ok_handler(url, params, marine_nulls=False):
    return Resp(200, series(nloc(params), marine="marine" in url, nulls=marine_nulls and "marine" in url))


PTS = [{"lat": 10.0 + i * 0.5, "lon": 85.0, "eta_epoch": time.time() + 6 * 3600} for i in range(3)]


def test_success_live_forecast():
    reset()
    install(ok_handler)
    out = W.get_route_forecast_batch(PTS)
    assert all(o["source"] == "forecast" and len(o["fields_available"]) == 6 for o in out)
    assert all(o["retrieved_at_utc"] and o["forecast_valid_time_utc"] for o in out)
    assert W.get_weather_status()["mode"] == "LIVE"
    assert "apikey" not in CALLS[0][1]                          # free tier: no key sent


def test_http_429_is_rate_limited_not_simulated():
    reset()
    install(lambda url, p: Resp(429, {"error": True, "reason": "Minutely API request limit exceeded"}, {"Retry-After": "60"}))
    out = W.get_route_forecast_batch(PTS)
    assert all(o["source"] == "unavailable" and o["wave_height_m"] is None and o["wind_speed_kt"] is None for o in out)
    st = W.get_weather_status()
    assert st["mode"] == "RATE_LIMITED" and st["sources"]["marine"]["rate_limited_s"] > 50
    n = len(CALLS)
    try:                                                      # blocked locally: no further request is sent
        net.get_json(W.MARINE_SOURCE, config.MARINE_API_URL, {"latitude": "1", "longitude": "1"})
        assert False
    except net.SourceUnavailable:
        pass
    assert len(CALLS) == n


def test_http_500_and_timeout_retry_then_unavailable():
    for exc in (lambda url, p: Resp(500, {"error": True}), "timeout"):
        reset()
        def handler(url, p, exc=exc):
            if exc == "timeout":
                raise requests.exceptions.ReadTimeout("read timed out")
            return exc(url, p)
        install(handler)
        out = W.get_route_forecast_batch(PTS)
        assert all(o["source"] == "unavailable" for o in out)
        assert len(CALLS) == 4                                   # marine + wind, each retried once
        assert W.get_weather_status()["mode"] in ("OFFLINE", "DEGRADED")


def test_stale_cache_served_and_labelled():
    reset()
    install(ok_handler)
    W.get_route_forecast_batch(PTS)
    old = time.time() - config.FORECAST_TTL_S - 600              # make the cached series 3 h 10 min old
    for e in W._cache.values():
        e["marine_at"] = e["wind_at"] = e["fetched"] = old
        e["attempted"] = 0
    install(lambda url, p: Resp(503, {"error": True}))          # provider now failing
    out = W.get_route_forecast_batch(PTS)
    assert all(o["source"] == "cached_forecast" and o["wave_height_m"] == 1.5 for o in out)
    assert all(o["data_age_s"] >= config.FORECAST_TTL_S for o in out)


def test_beyond_horizon_is_flagged_not_filled():
    reset()
    install(ok_handler)
    far = [{"lat": 10.0, "lon": 85.0, "eta_epoch": (T0 + timedelta(hours=300)).timestamp()}]
    o = W.get_route_forecast_batch(far)[0]
    assert o["source"] == "beyond_horizon" and o.get("beyond_horizon") and o["wave_height_m"] is None


def test_partial_coverage_no_invented_marine_values():
    reset()
    install(lambda url, p: ok_handler(url, p, marine_nulls=True))   # near-shore cell: marine model has no data
    o = W.get_route_forecast_batch(PTS[:1])[0]
    assert o["source"] == "forecast_partial"
    assert o["wave_height_m"] is None and o["current_speed_kt"] is None and o["wind_speed_kt"] == 12.0


def test_api_key_switches_endpoint():
    os.environ["OPEN_METEO_API_KEY"] = "test-key"
    try:
        importlib.reload(config)
        assert config.MARINE_API_URL.startswith("https://customer-marine-api.open-meteo.com")
        assert config.OPEN_METEO_API_KEY == "test-key"
    finally:
        del os.environ["OPEN_METEO_API_KEY"]
        importlib.reload(config)
    assert config.OPEN_METEO_API_KEY is None and "customer" not in config.MARINE_API_URL


def test_budget_defers_instead_of_bursting():
    b = net.RateBudget("t", per_min=100, per_hour=1000, per_day=2000)
    b.acquire(80)
    t = time.time()
    try:
        b.acquire(50, max_wait_s=1.5)
        assert False
    except net.BudgetExceeded:
        pass
    assert time.time() - t >= 1.0 and b.usage()["last_minute"] == 80


def test_demo_mode_labelled():
    config.DEMO_MODE = True
    try:
        o = W.get_route_forecast_batch(PTS[:1])[0]
        assert o["source"] == "demo"
    finally:
        config.DEMO_MODE = False


def _ring(lat, lon, r_deg):
    import math
    return [[lon + r_deg * math.cos(math.radians(a)), lat + r_deg * math.sin(math.radians(a))] for a in range(0, 361, 10)]


def test_gdacs_parser_uses_per_fix_radii():
    # Structure copied from a real getgeometry response (2026-10-11): WindRadii polygons labelled
    # 'DD/MM HH:MM' with Poly_Green/Orange/Red, PointRadii history labelled 'DD/MM HH:MM UTC'
    props = {"eventid": 1, "episodeid": 2, "name": "Tropical Cyclone TEST-26", "todate": "2026-10-11T12:00:00",
             "severitydata": {"severity": 222.2, "severitytext": "Tropical Storm (maximum wind speed of 222 km/h)"},
             "episodealertlevel": "Orange", "source": "JTWC"}
    feats = []
    for label, lat, lon, radii in (("11/10 12:00", 12.0, 88.0, (1.4, 0.8, 0.4)), ("12/10 00:00", 13.0, 87.0, (1.5, 0.7, 0.0)),
                                   ("12/10 12:00", 14.0, 86.0, (1.2, 0.0, 0.0))):
        for cls, r in zip(("Poly_Green", "Poly_Orange", "Poly_Red"), radii):
            feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [_ring(lat, lon, r) if r else [[lon, lat]] * 37]},
                          "properties": {"featuretype": "WindRadii", "polygonlabel": label, "Class": cls}})
    for label, lat in (("10/10 12:00 UTC", 10.0), ("11/10 00:00 UTC", 11.0)):
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [_ring(lat, 89.0, 0.03)]},
                      "properties": {"featuretype": "PointRadii", "polygonlabel": label, "Class": "Point_Polygon_Point_0"}})
    c = C.parse_gdacs_geometry({"features": feats}, props)
    tr = c["track"]
    assert len(tr) == 3 and len(c["history"]) == 2
    assert tr[0]["intensity_class"] == ">=64 kt" and tr[1]["intensity_class"] == "50-63 kt" and tr[2]["intensity_class"] == "34-49 kt"
    assert tr[2]["max_wind_kt"] == 42.0                       # NOT the 120-kt lifetime peak
    assert 140 < tr[0]["r34_km"] < 170                         # 1.4 deg ring ~ 153 km
    assert c["lifetime_peak_wind_kt"] == round(222.2 / 1.852, 1) and c["current_category"] == "Tropical Storm"
    assert datetime.fromtimestamp(c["observed_epoch"], timezone.utc).hour == 12


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"[PASS] {t.__name__}")
    print(f"ALL {len(tests)} DATA RESILIENCE TESTS PASSED")
