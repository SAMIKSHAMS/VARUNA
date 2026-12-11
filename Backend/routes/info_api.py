from fastapi import APIRouter, Query

from services import bathymetry, config
from services.cyclone_service import hazard_status
from services.ports import PORTS
from services.routing_service import overall_data_mode
from services.vessel_profiles import public_profiles
from services.weather_service import get_point_outlook, get_waypoint_weather, get_weather_status
from routing_engine import land_mask
from routing_engine.clearance import clearance_km
from safety_engine.safe_ports import nearest_safe_port_info

router = APIRouter()


@router.get("/ports")
def list_ports():
    """Ports available as voyage origin / destination (depths are indicative registry values)."""
    return {"count": len(PORTS), "ports": PORTS,
            "depth_note": "Port depths are indicative registry values - verify with the port authority."}


@router.get("/vessels")
def list_vessels():
    """Vessel classes with their documented default parameters (model assumptions, overridable)."""
    return public_profiles()


@router.get("/weather/point")
def point_weather(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180)):
    """
    Open-Meteo model values for the current hour at a position, the next-24 h outlook and the
    nearest port of refuge. Fields without data are null; nothing is simulated.
    """
    wx = get_waypoint_weather(lat, lon, eta="now")
    wx["nearest_safe_port"] = nearest_safe_port_info(lat, lon)
    wx["gridded_depth_m"] = bathymetry.depth_m(lat, lon)
    wx["coast_clearance_km"] = round(clearance_km(lat, lon), 1)
    try:
        wx["outlook_24h"] = get_point_outlook(lat, lon, 24)
    except Exception:
        wx["outlook_24h"] = None
    wx["provider_status"] = get_weather_status()["mode"]
    return wx


@router.get("/status")
def system_status():
    """Service status: the local routing core is always available; online data sources degrade gracefully."""
    weather = get_weather_status()
    cyclones = hazard_status()
    land_ok = land_mask.available()
    return {
        "status": "ok" if land_ok else "degraded",
        "mode": "DEMO" if config.DEMO_MODE else overall_data_mode(weather, cyclones),
        "core": {"mode": "LOCAL", "available": land_ok,
                 "components": ["Natural Earth 1:50m land mask", "distance-to-coast grid",
                                "GEBCO 2020 gridded bathymetry (indicative)",
                                "A* route graph", "voyage performance model (speed / ETA / fuel)",
                                "safety model", "voyage simulation", "dynamic rerouting"],
                 "land_mask_available": land_ok,
                 "bathymetry_available": bathymetry.available(),
                 "note": None if land_ok else "Coastline dataset missing: route calculation is disabled (HTTP 503)."},
        "weather": weather,
        "cyclones": cyclones,
        "demo_mode": config.DEMO_MODE,
        "demo_notice": ("DEMO MODE: weather is a deterministic synthetic field and cyclones are scripted "
                        "scenarios - not real data." if config.DEMO_MODE else None),
        "classification": "Maritime decision-support prototype - not a certified navigation system.",
        "demo_cyclone_mode": config.DEMO_CYCLONE_MODE,
        "ports": len(PORTS),
        "config_issues": [i for i in config.validate() if i["level"] != "info"],
        "providers_endpoint": "/api/providers",
    }
