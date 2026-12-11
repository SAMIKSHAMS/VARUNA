"""
Independent reference datasets: downloaded once, reduced to what the experiments need, frozen in
docs/reference_data/ with provenance (URL, retrieval time, SHA-256 of the raw download, version,
licence, transformation). Later runs reuse the frozen copies (fixed inputs) unless --refresh-references.
Nothing here is synthetic; datasets that cannot be retrieved are recorded as unavailable.
"""
import csv
import hashlib
import io
import json
import os
from datetime import datetime, timedelta, timezone

import requests

from .common import RAW_CACHE, REF_DIR, REPO, rel, write_json

UA = {"User-Agent": "VARUNA-validation/2.3 (academic prototype validation)"}
PROV_PATH = os.path.join(REF_DIR, "PROVENANCE.json")

IBTRACS_URL = ("https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/"
               "v04r01/access/csv/ibtracs.NI.list.v04r01.csv")
NE10_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_land.geojson"
NE_VERSION_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/VERSION"
MARNET_URL = "https://raw.githubusercontent.com/genthalili/searoute-py/main/searoute/data/marnet_searoute.geojson"
MARNET_COMMITS = "https://api.github.com/repos/genthalili/searoute-py/commits?path=searoute/data/marnet_searoute.geojson&per_page=1"
MARNET_REPO = "https://api.github.com/repos/genthalili/searoute-py"
MALACCAMAX_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/Malaccamax"
METAR_URL = "https://aviationweather.gov/api/data/metar"
OM_PREV_URL = "https://previous-runs-api.open-meteo.com/v1/forecast"

STORMS = {("AMPHAN", "2020"), ("TAUKTAE", "2021"), ("BIPARJOY", "2023"), ("MICHAUNG", "2023")}
IBTRACS_COLS = ["SID", "SEASON", "BASIN", "NAME", "ISO_TIME", "NATURE", "LAT", "LON", "WMO_WIND", "WMO_PRES",
                "TRACK_TYPE", "DIST2LAND", "USA_WIND", "USA_PRES", "USA_SSHS", "USA_R34_NE", "USA_R34_SE",
                "USA_R34_SW", "USA_R34_NW", "USA_R50_NE", "USA_R50_SE", "USA_R50_SW", "USA_R50_NW", "USA_R64_NE",
                "USA_R64_SE", "USA_R64_SW", "USA_R64_NW", "USA_RMW", "NEWDELHI_WIND", "NEWDELHI_PRES", "STORM_SPEED",
                "STORM_DIR"]
CLIP_BOX = (20.0, -30.0, 125.0, 35.0)       # lon_min, lat_min, lon_max, lat_max (VARUNA region + margin)
# Small oceanic islands / coastal airports in the Indian Ocean: METAR = independent surface observations
METAR_STATIONS = ["FJDG", "VRMM", "VRMG", "VRMH", "VOCX", "VOPB", "FSIA", "FIMP", "FMEE", "YPCC", "YPXM", "VCBI"]

# IMO CO2 conversion factors Cf (t CO2 / t fuel), transcribed from the IMO guidelines (see provenance).
IMO_CF = {"diesel_gas_oil": 3.206, "lfo": 3.151, "hfo": 3.114, "lpg_propane": 3.000, "lpg_butane": 3.030,
          "ethane": 2.927, "lng": 2.750, "methanol": 1.375, "ethanol": 1.913}


def _load_prov():
    try:
        with open(PROV_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"note": "Independent reference datasets used by Backend/scripts/validate_scenarios.py", "datasets": {}}


def _sha256(b):
    return hashlib.sha256(b).hexdigest()


def _get(url, params=None, timeout=120):
    r = requests.get(url, params=params, timeout=timeout, headers=UA)
    r.raise_for_status()
    return r


def _raw(name, url):
    """Raw download cached under Backend/data/cache/validation_raw (git-ignored)."""
    path = os.path.join(RAW_CACHE, name)
    if not os.path.isfile(path):
        b = _get(url, timeout=300).content
        with open(path, "wb") as f:
            f.write(b)
    with open(path, "rb") as f:
        return f.read()


# ------------------------------------------------------------------ individual datasets

def _ibtracs(prov):
    out = os.path.join(REF_DIR, "ibtracs_v04r01_NI_amphan_tauktae_biparjoy_michaung.csv")
    raw = _raw("ibtracs.NI.list.v04r01.csv", IBTRACS_URL)
    text = raw.decode("utf-8", errors="replace")
    rdr = csv.DictReader(io.StringIO(text))
    rows = [r for r in rdr if (r.get("NAME", "").strip(), r.get("SEASON", "").strip()) in STORMS and r.get("SID", "").strip()]
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=IBTRACS_COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "").strip() for k in IBTRACS_COLS})
    prov["ibtracs"] = {
        "file": rel(out), "source_url": IBTRACS_URL, "dataset": "IBTrACS v04r01, North Indian basin list (NI)",
        "version": "v04r01", "retrieved_utc": datetime.now(timezone.utc).isoformat(),
        "raw_sha256": _sha256(raw), "raw_bytes": len(raw),
        "citation": ("Knapp, K. R., Kruk, M. C., Levinson, D. H., Diamond, H. J., Neumann, C. J. (2010). The International "
                     "Best Track Archive for Climate Stewardship (IBTrACS). Bull. Amer. Meteor. Soc., 91, 363-376. "
                     "doi:10.1175/2009BAMS2755.1"),
        "licence": "NOAA NCEI public data (cite IBTrACS)",
        "transformation": f"rows with (NAME, SEASON) in {sorted(STORMS)}; {len(IBTRACS_COLS)} columns kept; values unchanged",
        "rows": len(rows), "nature": "OBSERVED best-track analyses (post-season reanalysed), not forecasts",
        "independence": "Independent of VARUNA (VARUNA uses GDACS live advisories, never IBTrACS best tracks for routing)."}


def _ne10(prov):
    from shapely.geometry import box, mapping, shape
    out = os.path.join(REF_DIR, "ne_10m_land_indian_ocean.geojson")
    raw = _raw("ne_10m_land.geojson", NE10_URL)
    try:
        version = _get(NE_VERSION_URL, timeout=30).text.strip()
    except requests.RequestException:
        version = "unknown (VERSION file not reachable)"
    gj = json.loads(raw)
    clip = box(*CLIP_BOX)
    feats = []
    for ft in gj["features"]:
        g = shape(ft["geometry"])
        if not g.intersects(clip):
            continue
        g = g.intersection(clip)
        if not g.is_empty:
            feats.append({"type": "Feature", "properties": {"source": "Natural Earth 1:10m land"}, "geometry": mapping(g)})
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": feats}, f)
    prov["ne_10m_land"] = {
        "file": rel(out), "source_url": NE10_URL, "dataset": "Natural Earth 1:10m physical land polygons",
        "version": version, "retrieved_utc": datetime.now(timezone.utc).isoformat(), "raw_sha256": _sha256(raw),
        "raw_bytes": len(raw), "licence": "Public domain (naturalearthdata.com/about/terms-of-use)",
        "transformation": f"clipped to lon/lat box {CLIP_BOX}; coordinates unchanged", "features": len(feats),
        "independence": ("Higher-resolution (1:10m, ~5x more detailed) coastline than VARUNA's bundled 1:50m mask. "
                         "Same producer (Natural Earth), so it is an independent resolution check, not an independent survey.")}


def _marnet(prov):
    out = os.path.join(REF_DIR, "marnet_searoute.geojson")
    raw = _raw("marnet_searoute.geojson", MARNET_URL)
    with open(out, "wb") as f:
        f.write(raw)
    commit, lic = {}, None
    try:
        c = _get(MARNET_COMMITS, timeout=30).json()[0]
        commit = {"sha": c["sha"], "date": c["commit"]["committer"]["date"]}
        lic = (_get(MARNET_REPO, timeout=30).json().get("license") or {}).get("spdx_id")
    except (requests.RequestException, ValueError, IndexError, KeyError):
        pass
    prov["marnet"] = {
        "file": rel(out), "source_url": MARNET_URL, "dataset": "MARNET maritime network (Eurostat SeaRoute) as packaged by searoute-py",
        "version": commit or "unknown", "retrieved_utc": datetime.now(timezone.utc).isoformat(),
        "raw_sha256": _sha256(raw), "raw_bytes": len(raw), "licence": f"searoute-py repository licence: {lic}",
        "origin": "Eurostat SeaRoute / MARNET (https://github.com/eurostat/searoute), derived from shipping-lane data",
        "transformation": "none (byte copy)",
        "independence": ("Independently produced maritime network. Shortest paths on it are a MODEL reference "
                         "(network distance), not official published port-to-port distances.")}


def _malaccamax(prov):
    out = os.path.join(REF_DIR, "malaccamax_wikipedia_summary.json")
    r = _get(MALACCAMAX_URL, timeout=30)
    j = r.json()
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"title": j.get("title"), "extract": j.get("extract"), "revision": j.get("revision"),
                   "timestamp": j.get("timestamp"), "page_url": (j.get("content_urls") or {}).get("desktop", {}).get("page")},
                  f, indent=1)
    prov["malaccamax"] = {
        "file": rel(out), "source_url": MALACCAMAX_URL, "dataset": "Wikipedia page summary 'Malaccamax'",
        "version": f"revision {j.get('revision')} ({j.get('timestamp')})", "retrieved_utc": datetime.now(timezone.utc).isoformat(),
        "raw_sha256": _sha256(r.content), "licence": "CC BY-SA 4.0",
        "independence": "Secondary encyclopaedic source for the Malacca Strait draught limit (tertiary reference; not a chart)."}


def _metar_and_forecasts(prov):
    """Observed METARs (AviationWeather.gov) + archived Open-Meteo forecasts at the same places and hours."""
    obs_path = os.path.join(REF_DIR, "metar_observations_indian_ocean.csv")
    fc_path = os.path.join(REF_DIR, "openmeteo_previous_runs_at_metar_stations.csv")
    # one request per station: the API caps a response at ~400 reports
    data, hashes, hours_used = [], [], 168
    for st in METAR_STATIONS:
        try:
            r = _get(METAR_URL, {"ids": st, "hours": hours_used, "format": "json"}, timeout=90)
            j = r.json()
        except (requests.RequestException, ValueError):
            continue
        if isinstance(j, list) and j:
            data += j
            hashes.append(_sha256(r.content))
    if not data:
        raise RuntimeError("AviationWeather.gov METAR API returned no data")
    raw_obs = json.dumps(data, sort_keys=True).encode()
    rows, stations = [], {}
    for m in data:
        t = m.get("obsTime")
        if t is None:
            continue
        stations[m["icaoId"]] = (m.get("lat"), m.get("lon"), m.get("name"))
        wspd = m.get("wspd")
        slp, alt = m.get("slp"), m.get("altim")
        rows.append({"station": m["icaoId"], "obs_time_utc": datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M"),
                     "lat": m.get("lat"), "lon": m.get("lon"),
                     "wind_speed_kt": wspd if isinstance(wspd, (int, float)) else "",
                     "wind_dir_deg": m.get("wdir") if isinstance(m.get("wdir"), (int, float)) else "",
                     "slp_hpa": slp if isinstance(slp, (int, float)) else "",
                     "altim_hpa": alt if isinstance(alt, (int, float)) else "",
                     "raw": (m.get("rawOb") or "")[:120]})
    rows.sort(key=lambda r: (r["station"], r["obs_time_utc"]))
    with open(obs_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    t_min = min(r["obs_time_utc"] for r in rows)[:10]
    t_max = max(r["obs_time_utc"] for r in rows)[:10]
    leads = (1, 2, 3, 5)
    hourly = ["wind_speed_10m", "wind_direction_10m", "pressure_msl"] + \
             [f"wind_speed_10m_previous_day{d}" for d in leads] + [f"pressure_msl_previous_day{d}" for d in leads]
    fc_rows, fc_hashes, fc_req = [], [], None
    for st, (lat, lon, name) in sorted(stations.items()):
        params = {"latitude": lat, "longitude": lon, "start_date": t_min, "end_date": t_max, "hourly": ",".join(hourly),
                  "wind_speed_unit": "kn", "timezone": "GMT"}
        r = _get(OM_PREV_URL, params, timeout=90)
        fc_req = r.url.split("?")[0]
        fc_hashes.append(_sha256(r.content))
        j = r.json()
        h = j.get("hourly") or {}
        for i, t in enumerate(h.get("time", [])):
            row = {"station": st, "time_utc": t, "grid_lat": j.get("latitude"), "grid_lon": j.get("longitude")}
            for v in hourly:
                vals = h.get(v) or []
                row[v] = vals[i] if i < len(vals) and vals[i] is not None else ""
            fc_rows.append(row)
    with open(fc_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["station", "time_utc", "grid_lat", "grid_lon"] + hourly)
        w.writeheader()
        w.writerows(fc_rows)
    now = datetime.now(timezone.utc).isoformat()
    prov["metar"] = {
        "file": rel(obs_path), "source_url": METAR_URL, "dataset": "METAR surface observations (NOAA AviationWeather.gov Data API)",
        "version": f"hours={hours_used} per station, window ending at retrieval", "retrieved_utc": now,
        "raw_sha256": _sha256(raw_obs), "raw_sha256_per_station": hashes,
        "stations": {k: {"lat": v[0], "lon": v[1], "name": v[2]} for k, v in stations.items()},
        "window_utc": [t_min, t_max], "licence": "US Government public data", "rows": len(rows),
        "nature": "OBSERVED (airport surface observations on islands / coasts; 10 m wind, QNH / SLP)",
        "independence": "Independent of Open-Meteo / VARUNA (in-situ instruments, not model output)."}
    prov["openmeteo_previous_runs"] = {
        "file": rel(fc_path), "source_url": fc_req or OM_PREV_URL,
        "dataset": "Open-Meteo Previous Runs API (archived forecasts at fixed lead days; same provider VARUNA uses)",
        "version": "best_match (default) model blend", "retrieved_utc": now, "raw_sha256_per_station": fc_hashes,
        "variables": hourly, "licence": "CC BY 4.0 (Open-Meteo)", "rows": len(fc_rows),
        "nature": "MODEL FORECASTS issued before the valid time (lead 0 / 1 / 2 / 3 / 5 days)",
        "independence": "This is the system under test (VARUNA's weather source), compared with the METAR observations."}


def _imo_cf(prov):
    out = os.path.join(REF_DIR, "imo_co2_conversion_factors.json")
    write_json(out, {"unit": "t CO2 / t fuel", "factors": IMO_CF})
    prov["imo_cf"] = {
        "file": rel(out), "source_url": "https://www.imo.org/ (IMO resolution MEPC.364(79), Annex: 2022 Guidelines on "
                                        "the method of calculation of the attained EEDI, para 2.2.1, table of Cf values)",
        "dataset": "IMO CO2 conversion factors Cf", "version": "MEPC.364(79) (same values as MEPC.308(73))",
        "retrieved_utc": datetime.now(timezone.utc).isoformat(),
        "provenance": "TRANSCRIBED by the validation author from the IMO guideline table (IMO documents need an IMODOCS login; "
                      "not downloaded). Treat as a manually entered reference.",
        "licence": "IMO publication (factual constants)"}


DATASETS = [("ibtracs", _ibtracs), ("ne_10m_land", _ne10), ("marnet", _marnet), ("malaccamax", _malaccamax),
            ("metar", _metar_and_forecasts), ("imo_cf", _imo_cf)]


def fetch_all(refresh=False):
    """Make sure every reference dataset is frozen locally. Returns (provenance, {name: status})."""
    prov = _load_prov()
    ds = prov.setdefault("datasets", {})
    status = {}
    for name, fn in DATASETS:
        entry = ds.get(name)
        if entry and not refresh and os.path.isfile(os.path.join(REPO, entry["file"])):
            status[name] = f"frozen copy from {entry['retrieved_utc'][:16]} UTC"
            continue
        try:
            fn(ds)
            status[name] = "retrieved now"
        except Exception as e:           # recorded; the dependent experiment becomes NOT VALIDATED
            status[name] = f"UNAVAILABLE: {type(e).__name__}: {str(e)[:160]}"
            if name == "metar":
                ds.pop("openmeteo_previous_runs", None)
    prov["last_checked_utc"] = datetime.now(timezone.utc).isoformat()
    write_json(PROV_PATH, prov)
    return prov, status


def path_of(prov, name):
    e = (prov.get("datasets") or {}).get(name)
    return os.path.join(REPO, e["file"]) if e and os.path.isfile(os.path.join(REPO, e["file"])) else None


# ------------------------------------------------------------------ provider / bundled-dataset verification (API audit)

def verify_providers():
    import time
    from services import config
    from services import cyclone_crosscheck as X
    today = datetime.now(timezone.utc)
    probes = [
        ("Open-Meteo Marine API", config.MARINE_API_URL, {"latitude": 15, "longitude": 88, "hourly": "wave_height", "forecast_days": 1}, "json_hourly"),
        ("Open-Meteo Forecast API", config.WEATHER_API_URL, {"latitude": 15, "longitude": 88, "hourly": "wind_speed_10m", "forecast_days": 1}, "json_hourly"),
        ("Open-Meteo Previous Runs API", OM_PREV_URL, {"latitude": 15, "longitude": 88, "hourly": "wind_speed_10m_previous_day1",
                                                     "past_days": 1, "forecast_days": 1}, "json_hourly"),
        ("GDACS tropical-cyclone events", config.CYCLONE_LIST_URL, {"eventlist": "TC", "fromDate": (today - timedelta(days=10)).strftime("%Y-%m-%d"),
                                                                     "toDate": today.strftime("%Y-%m-%d"), "alertlevel": "Green;Orange;Red"}, "json_features"),
        ("JTWC RSS (cross-check)", X.JTWC_URL, None, "text"),
        ("NOAA IBTrACS ACTIVE (cross-check)", X.IBTRACS_URL, None, "head"),
        ("NOAA AviationWeather METAR (validation reference)", METAR_URL, {"ids": "FJDG", "hours": 3, "format": "json"}, "json_list"),
        ("IBTrACS v04r01 NI (validation reference)", IBTRACS_URL, None, "head"),
        ("Natural Earth 1:10m (validation reference)", NE10_URL, None, "head"),
        ("MARNET / searoute-py (validation reference)", MARNET_URL, None, "head"),
    ]
    out = []
    for name, url, params, kind in probes:
        t = time.time()
        try:
            r = (requests.head(url, timeout=30, headers=UA, allow_redirects=True) if kind == "head"
                 else requests.get(url, params=params, timeout=45, headers=UA))
            ok, note = r.ok, ""
            if r.ok and kind.startswith("json"):
                j = r.json()
                ok = (kind == "json_hourly" and bool((j.get("hourly") or {}).get("time"))) or \
                     (kind == "json_features" and isinstance(j.get("features"), list)) or (kind == "json_list" and isinstance(j, list))
                note = "valid payload" if ok else "unexpected payload"
            elif r.ok:
                note = f"{r.headers.get('content-length', '?')} bytes" if kind == "head" else f"{len(r.text)} chars"
            out.append({"name": name, "url": url, "http": r.status_code, "latency_s": round(time.time() - t, 2),
                        "result": "REACHABLE" if ok else "FAILED", "note": note})
        except Exception as e:
            out.append({"name": name, "url": url, "http": "-", "latency_s": round(time.time() - t, 2), "result": "UNREACHABLE",
                        "note": type(e).__name__})
    return out


def verify_bundled():
    import numpy as np
    from services import bathymetry, config
    out = []
    with open(config.LAND_MASK_PATH, "rb") as f:
        b = f.read()
    feats = len(json.loads(b).get("features", []))
    out.append({"name": "Natural Earth 1:50m land (routing mask)", "file": rel(config.LAND_MASK_PATH), "sha256": _sha256(b),
                "check": f"{feats} features, parsed", "result": "OK" if feats else "FAILED"})
    with open(bathymetry._DATA, "rb") as f:
        b = f.read()
    z = np.load(bathymetry._DATA)
    keys = [str(k) for k in z["_order"]]
    out.append({"name": "GEBCO 2020 subsets (bathymetry)", "file": rel(bathymetry._DATA), "sha256": _sha256(b),
                "check": f"{len(keys)} grids ({', '.join(keys)})", "result": "OK" if bathymetry.available() else "FAILED"})
    vp = os.path.join(os.path.dirname(bathymetry._DATA), "..", "vessel_profiles.json")
    with open(vp, "rb") as f:
        b = f.read()
    out.append({"name": "Vessel profiles", "file": rel(os.path.normpath(vp)), "sha256": _sha256(b),
                "check": f"{len(json.loads(b)['profiles'])} classes", "result": "OK"})
    return out
