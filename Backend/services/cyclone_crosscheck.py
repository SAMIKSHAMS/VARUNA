"""
Independent cross-check of the cyclone feed (GDACS) against two other public sources.

  JTWC RSS        https://www.metoc.navy.mil/jtwc/rss/jtwc.rss - the US Joint Typhoon Warning Center
                  issues the warnings GDACS uses for the Indian Ocean. Storm ids ending in A (Arabian
                  Sea) or B (Bay of Bengal) are North Indian Ocean, S is the South Indian Ocean.
  IBTrACS ACTIVE  https://www.ncei.noaa.gov/products/international-best-track-archive - NOAA NCEI
                  provisional best tracks of recent storms (updated about daily). Research data, NOT a
                  warning service; used only to confirm which storms exist in the basin.

Neither source changes the routing risk: GDACS is the operational input because it provides
machine-readable forecast tracks with 34/50/64-kt wind radii. The cross-check reports whether the
three sources agree on the active Indian Ocean systems (CONSISTENT / MISMATCH / PARTIAL).

IMD RSMC New Delhi (the WMO Regional Specialised Meteorological Centre for the North Indian Ocean,
https://rsmcnewdelhi.imd.gov.in/) publishes bulletins as HTML/PDF only; no machine-readable feed was
found (checked 2026-10-11), so it is linked for official warnings but not ingested.
"""
import csv
import io
import re
import threading
import time
from datetime import datetime, timedelta, timezone

from services import net

JTWC_URL = "https://www.metoc.navy.mil/jtwc/rss/jtwc.rss"
IBTRACS_URL = ("https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/"
               "v04r01/access/csv/ibtracs.ACTIVE.list.v04r01.csv")
JTWC_SOURCE, IBTRACS_SOURCE = "jtwc_rss", "ibtracs_active"
TTL_S = 3600
IO_SUFFIX = {"A": "North Indian Ocean (Arabian Sea)", "B": "North Indian Ocean (Bay of Bengal)", "S": "South Indian Ocean"}
IO_BASINS = {"NI": "North Indian Ocean", "SI": "South Indian Ocean"}
RECENT_H = 72

_lock = threading.Lock()
_cache = {"checked": 0.0, "jtwc": None, "ibtracs": None, "jtwc_error": None, "ibtracs_error": None}
_WARN = re.compile(r"<b>\s*(Tropical Depression|Tropical Storm|Tropical Cyclone|Typhoon|Super Typhoon|Hurricane|Cyclone)"
                   r"\s+(\d{2}[A-Z])\s*\(([^)]*)\)\s*Warning\s*#\s*(\d+)", re.I)
_ISSUED = re.compile(r"Issued at\s*(\d{2})/(\d{4})Z", re.I)


def parse_jtwc_rss(text):
    """All current JTWC warnings in the feed: [{id, name, type, warning, basin, indian_ocean, issued}]."""
    if "<rss" not in text[:500].lower():
        raise ValueError("not an RSS document")
    out = []
    for item in re.findall(r"<item>(.*?)</item>", text, re.S | re.I):
        desc = re.search(r"<description>(.*?)</description>", item, re.S | re.I)
        body = desc.group(1) if desc else ""
        for m in _WARN.finditer(body):
            sid = m.group(2).upper()
            tail = body[m.end():m.end() + 300]
            iss = _ISSUED.search(tail)
            out.append({"id": sid, "name": m.group(3).strip().upper(), "type": m.group(1), "warning": int(m.group(4)),
                        "basin": IO_SUFFIX.get(sid[-1], "other"), "indian_ocean": sid[-1] in IO_SUFFIX,
                        "issued": f"{iss.group(1)}/{iss.group(2)}Z" if iss else None})
    return out


def parse_ibtracs_active(text, now=None):
    """Indian Ocean storms with a fix in the last RECENT_H hours: [{sid, name, basin, last_time, lat, lon, wind_kt}]."""
    now = now or datetime.now(timezone.utc)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or not {"SID", "BASIN", "ISO_TIME", "LAT", "LON"} <= set(reader.fieldnames):
        raise ValueError("unexpected IBTrACS columns")
    latest = {}
    for r in reader:
        if r.get("SEASON", "").strip().upper() == "YEAR" or r.get("BASIN") not in IO_BASINS:
            continue                                   # skip the units row and other basins
        try:
            t = datetime.strptime(r["ISO_TIME"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if now - t > timedelta(hours=RECENT_H):
            continue
        if r["SID"] not in latest or t > latest[r["SID"]]["t"]:
            wind = r.get("USA_WIND") or r.get("WMO_WIND") or ""
            latest[r["SID"]] = {"t": t, "sid": r["SID"], "name": (r.get("NAME") or "").upper(),
                                "basin": IO_BASINS[r["BASIN"]], "lat": float(r["LAT"]), "lon": float(r["LON"]),
                                "wind_kt": float(wind) if wind.strip() else None}
    return [dict(v, last_time=v.pop("t").isoformat()) for v in latest.values()]


def _norm(name):
    n = re.sub(r"^(tropical cyclone|tropical storm|cyclone)\s+", "", (name or "").strip(), flags=re.I)
    return re.sub(r"-\d{2}$", "", n).upper()


def refresh(force=False):
    now = time.time()
    with _lock:
        if not force and now - _cache["checked"] < TTL_S:
            return
        _cache["checked"] = now
    for key, source, url, parser in (("jtwc", JTWC_SOURCE, JTWC_URL, parse_jtwc_rss),
                                     ("ibtracs", IBTRACS_SOURCE, IBTRACS_URL, parse_ibtracs_active)):
        try:
            data = parser(net.get_text(source, url, timeout=20.0))
            with _lock:
                _cache[key], _cache[key + "_error"], _cache[key + "_at"] = data, None, now
        except (net.SourceUnavailable, ValueError) as e:
            with _lock:
                _cache[key + "_error"] = str(e)[:200]


def compare(gdacs_cyclones):
    """Agreement of GDACS (live, in region) with JTWC and IBTrACS on the active Indian Ocean systems."""
    with _lock:
        jt, ib = _cache["jtwc"], _cache["ibtracs"]
        errs = {"jtwc": _cache["jtwc_error"], "ibtracs": _cache["ibtracs_error"]}
        at = {"jtwc": _cache.get("jtwc_at"), "ibtracs": _cache.get("ibtracs_at")}
    g_names = sorted({_norm(c["name"]) for c in gdacs_cyclones if c.get("source") in ("live_gdacs", "cached_gdacs")})
    j_names = sorted({s["name"] for s in (jt or []) if s["indian_ocean"]}) if jt is not None else None
    i_names = sorted({s["name"] for s in (ib or [])}) if ib is not None else None
    if j_names is None and i_names is None:
        status = "PENDING" if not (errs["jtwc"] or errs["ibtracs"]) else "UNAVAILABLE"
    elif j_names is None or i_names is None:
        status = "PARTIAL"
    elif len(g_names) == len(j_names) and set(g_names) == set(j_names):
        status = "CONSISTENT"
    else:
        status = "MISMATCH"
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat() if t else None
    return {
        "status": status,
        "gdacs_indian_ocean": g_names,
        "jtwc_indian_ocean": j_names, "jtwc_all_active": [f"{s['id']} {s['name']}" for s in (jt or [])],
        "ibtracs_indian_ocean_recent": i_names,
        "checked_utc": {k: iso(v) for k, v in at.items()},
        "errors": {k: v for k, v in errs.items() if v},
        "note": ("Cross-check only: GDACS drives the routing risk. IBTrACS is provisional research data (not a "
                 "warning service). Official North Indian Ocean warnings: IMD RSMC New Delhi "
                 "(https://rsmcnewdelhi.imd.gov.in/)."),
    }
