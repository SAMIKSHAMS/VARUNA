"""E6 weather validation: archived Open-Meteo forecasts vs independent METAR observations (time / place matched)."""
import csv
import math
from collections import defaultdict
from datetime import datetime, timezone

from .common import add_check, experiment, finalize, plt, savefig, stats, verdict, write_csv

LEADS = [(0, ""), (1, "_previous_day1"), (2, "_previous_day2"), (3, "_previous_day3"), (5, "_previous_day5")]
MAX_MATCH_MIN = 30


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def e6_weather(prov, refs):
    exp = experiment(
        "E6", "Weather validation: archived forecasts vs observations", "real_world",
        objective="Measure the error of the weather data VARUNA consumes (Open-Meteo forecasts) against independent, "
                  "time- and location-matched surface observations.",
        hypothesis="Day-0 10 m wind speed MAE <= 5 kt with |bias| <= 3 kt, and day-0 MSL pressure MAE <= 2 hPa, at Indian "
                   "Ocean island / coastal stations; errors grow with lead time.",
        functions=["services.weather_service (consumes the same Open-Meteo forecast API; 'best_match' model blend)"],
        formulas=["error e = forecast - observation; MAE = mean|e|; RMSE = sqrt(mean e^2); bias = mean e",
                  "wind direction error = ((f - o + 180) mod 360) - 180 (only when observed speed >= 5 kt)",
                  "coverage = matched station-hours / station-hours with an observed value"],
        references=[{"name": "METAR via NOAA AviationWeather.gov Data API", "url": (prov["datasets"].get("metar") or {}).get("source_url"),
                     "version": (prov["datasets"].get("metar") or {}).get("version"),
                     "provenance": "docs/reference_data/metar_observations_indian_ocean.csv (frozen)"},
                    {"name": "Open-Meteo Previous Runs API (archived forecasts by lead day)",
                     "url": (prov["datasets"].get("openmeteo_previous_runs") or {}).get("source_url"), "version": "best_match",
                     "provenance": "docs/reference_data/openmeteo_previous_runs_at_metar_stations.csv (frozen)"}],
        inputs={"stations": sorted((prov["datasets"].get("metar") or {}).get("stations", {}).keys()),
                "window_utc": (prov["datasets"].get("metar") or {}).get("window_utc"), "leads_days": [l for l, _ in LEADS],
                "match_tolerance_min": MAX_MATCH_MIN},
        controls=["forecasts were issued BEFORE the valid time (lead >= 0 days)", "each observation matched to the nearest "
                  "forecast hour (|dt| <= 30 min), one observation per station-hour (closest to the hour)",
                  "pressure: METAR SLP when reported, else QNH (altimeter setting)"],
        methodology="Pair every METAR with the forecast for the same hour at the station coordinates; compute MAE / RMSE / "
                    "bias per variable and lead; report coverage. Waves and currents have no independent observations here.",
        acceptance=["day-0 wind speed: MAE <= 5 kt and |bias| <= 3 kt (typical global-NWP 10 m wind errors are ~2-3 m/s; "
                    "island airports add representativeness error)", "day-0 MSL pressure: MAE <= 2 hPa",
                    "waves / currents: NOT VALIDATED without independent observations"])
    op, fp = refs.path_of(prov, "metar"), refs.path_of(prov, "openmeteo_previous_runs")
    if not (op and fp):
        add_check(exp, "observations and archived forecasts available", "NOT VALIDATED", "datasets", "unavailable")
        return finalize(exp)
    fc = {}
    with open(fp, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            fc[(r["station"], r["time_utc"])] = r
    best = {}
    n_obs = defaultdict(int)
    with open(op, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t = datetime.strptime(r["obs_time_utc"], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
            hour = datetime.fromtimestamp(round(t.timestamp() / 3600) * 3600, timezone.utc)
            dt = abs((t - hour).total_seconds()) / 60
            if dt > MAX_MATCH_MIN:
                continue
            key = (r["station"], hour.strftime("%Y-%m-%dT%H:%M"))
            if key not in best or dt < best[key][0]:
                best[key] = (dt, r)
            for v in ("wind_speed_kt", "slp_hpa", "altim_hpa"):
                if _num(r[v]) is not None:
                    n_obs[v] += 1
    # coverage denominator = station-hours that have an observed value (half-hourly METARs collapse to one per hour)
    n_obs = defaultdict(int)
    for dt, o in best.values():
        if _num(o["wind_speed_kt"]) is not None:
            n_obs["wind"] += 1
        if _num(o["slp_hpa"]) is not None or _num(o["altim_hpa"]) is not None:
            n_obs["pressure"] += 1
    pairs = defaultdict(list)          # (variable, lead) -> errors
    rows, scatter = [], []
    for (st, hour), (dt, o) in sorted(best.items()):
        f = fc.get((st, hour))
        if not f:
            continue
        ow, od = _num(o["wind_speed_kt"]), _num(o["wind_dir_deg"])
        opr = _num(o["slp_hpa"]) if _num(o["slp_hpa"]) is not None else _num(o["altim_hpa"])
        row = {"station": st, "hour_utc": hour, "obs_wind_kt": ow, "obs_dir_deg": od, "obs_pressure_hpa": opr,
               "pressure_kind": "SLP" if _num(o["slp_hpa"]) is not None else "QNH"}
        for lead, suf in LEADS:
            fw, fpres = _num(f.get("wind_speed_10m" + suf)), _num(f.get("pressure_msl" + suf))
            row[f"fc_wind_kt_d{lead}"], row[f"fc_pressure_hpa_d{lead}"] = fw, fpres
            if ow is not None and fw is not None:
                pairs[("wind_speed_kt", lead)].append(fw - ow)
                if lead == 0:
                    scatter.append((ow, fw))
            if opr is not None and fpres is not None:
                pairs[("pressure_hpa", lead)].append(fpres - opr)
        fd = _num(f.get("wind_direction_10m"))
        if od is not None and fd is not None and ow is not None and ow >= 5:
            pairs[("wind_dir_deg", 0)].append(((fd - od + 180) % 360) - 180)
        rows.append(row)
    exp["evidence"].append(write_csv("e6_weather_pairs.csv", rows))
    srows = []
    for (var, lead), errs in sorted(pairs.items()):
        s = stats(errs)
        denom = n_obs["wind"] if var.startswith("wind") else n_obs["pressure"]
        srows.append({"variable": var, "lead_day": lead, "n": s["n"], "mae": s["mae"], "rmse": s["rmse"], "bias": s["bias"],
                      "coverage_of_observations": s["n"] / denom if denom else None})
    exp["evidence"].append(write_csv("e6_weather_scores.csv", srows))
    exp["metrics"] = {f"{r['variable']}_d{r['lead_day']}": {k: (round(v, 3) if isinstance(v, float) else v)
                                                            for k, v in r.items() if k in ("n", "mae", "rmse", "bias", "coverage_of_observations")}
                      for r in srows}
    exp["metrics"]["stations_matched"] = len({r["station"] for r in rows})
    w0, p0 = exp["metrics"].get("wind_speed_kt_d0"), exp["metrics"].get("pressure_hpa_d0")
    if w0 and w0["n"] >= 100:
        add_check(exp, "day-0 wind speed MAE <= 5 kt and |bias| <= 3 kt", verdict(w0["mae"] <= 5 and abs(w0["bias"]) <= 3),
                  "MAE <= 5, |bias| <= 3", f"MAE {w0['mae']:.2f} kt, RMSE {w0['rmse']:.2f} kt, bias {w0['bias']:+.2f} kt, n={w0['n']}")
    else:
        add_check(exp, "day-0 wind speed", "NOT VALIDATED", ">= 100 pairs", w0)
    if p0 and p0["n"] >= 100:
        add_check(exp, "day-0 MSL pressure MAE <= 2 hPa", verdict(p0["mae"] <= 2), "MAE <= 2",
                  f"MAE {p0['mae']:.2f} hPa, bias {p0['bias']:+.2f} hPa, n={p0['n']}")
    else:
        add_check(exp, "day-0 MSL pressure", "NOT VALIDATED", ">= 100 pairs", p0)
    wl = [exp["metrics"].get(f"wind_speed_kt_d{l}") for l, _ in LEADS]
    if all(wl):
        add_check(exp, "wind error does not decrease with lead (day 0 -> day 5 RMSE)",
                  verdict(wl[-1]["rmse"] >= wl[0]["rmse"] - 0.1), "RMSE(d5) >= RMSE(d0)",
                  " / ".join(f"d{l}: {w['rmse']:.2f}" for (l, _), w in zip(LEADS, wl)))
    add_check(exp, "significant wave height vs observations", "NOT VALIDATED", "buoy / altimeter Hs",
              "no reachable independent wave observations (NDBC realtime Indian Ocean buoys offline; ERDDAP hosts unreachable)")
    add_check(exp, "ocean currents vs observations", "NOT VALIDATED", "drifter / ADCP currents", "no independent observations retrieved")
    p = plt()
    fig, ax = p.subplots(1, 2, figsize=(10, 3.8))
    if scatter:
        ax[0].scatter([o for o, _ in scatter], [f for _, f in scatter], s=5, alpha=0.4, c="#0072B2")
        mx = max(max(o for o, _ in scatter), max(f for _, f in scatter))
        ax[0].plot([0, mx], [0, mx], "k--", lw=0.8)
    ax[0].set_xlabel("observed wind (kt, METAR)")
    ax[0].set_ylabel("forecast wind (kt, day 0)")
    ax[0].set_title("E6 10 m wind: forecast vs observation")
    leads = [l for l, _ in LEADS if exp["metrics"].get(f"wind_speed_kt_d{l}")]
    ax[1].plot(leads, [exp["metrics"][f"wind_speed_kt_d{l}"]["mae"] for l in leads], "o-", label="wind MAE (kt)")
    ax[1].plot(leads, [exp["metrics"][f"wind_speed_kt_d{l}"]["bias"] for l in leads], "s--", label="wind bias (kt)")
    pl = [l for l, _ in LEADS if exp["metrics"].get(f"pressure_hpa_d{l}")]
    ax[1].plot(pl, [exp["metrics"][f"pressure_hpa_d{l}"]["mae"] for l in pl], "^-", label="pressure MAE (hPa)")
    ax[1].set_xlabel("forecast lead (days)")
    ax[1].legend(fontsize=7)
    ax[1].set_title("Error vs lead time")
    exp["graphs"].append(savefig(fig, "e6_weather.png"))
    exp["limitations"] = ["Seven-day window and 11 island / coastal stations: a small sample from one season.",
                          "Airport anemometers on islands are affected by land and siting; model cells are 0.1-0.25 deg; "
                          "part of the error is representativeness, not forecast error.",
                          "Archived forecasts come from Open-Meteo's best_match blend, which VARUNA also uses; the archive may not "
                          "reproduce byte-for-byte what VARUNA received at run time.",
                          "Waves and currents - the variables that drive VARUNA's speed-loss model - are NOT VALIDATED."]
    exp["interpretation"] = (f"Day-0 wind MAE {w0['mae']:.2f} kt (bias {w0['bias']:+.2f}) over {w0['n']} matched hours"
                             if w0 else "insufficient wind pairs")
    return finalize(exp)
