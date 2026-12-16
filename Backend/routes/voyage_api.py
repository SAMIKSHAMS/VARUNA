import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

from routes.schemas import RoutePoint
from routes.security import require_admin
from routing_engine.land_mask import LandMaskUnavailable
from services import config, net
from services import cyclone_service as C
from services.route_plan import build_plan
from services.routing_service import ENGINE_PROFILE, PRIORITY_ALIASES
from services.vessel_profiles import VesselError
from services.voyage_monitor import monitor_voyage
from services.weather_service import get_weather_status, MARINE_SOURCE, FORECAST_SOURCE

logger = logging.getLogger("varuna.voyage")
router = APIRouter()


def _priority(p):
    p = PRIORITY_ALIASES.get((p or "recommended").lower(), (p or "recommended").lower())
    return p if p in ENGINE_PROFILE else "recommended"


def _epoch(dt: datetime):
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()


class VoyageProgress(BaseModel):
    """What has ACTUALLY been sailed up to current_index (from the plan in force at the time)."""
    elapsed_h: float = Field(..., ge=0, le=24 * 120, description="Hours since departure at current_index")
    sailed_fuel_t: float = Field(..., ge=0, le=1e5, description="Fuel burnt since departure, t")
    sailed_km: Optional[float] = Field(None, ge=0, le=1e5, description="Informational; recomputed from the route")


class MonitorRequest(BaseModel):
    route: List[RoutePoint] = Field(..., min_length=2, max_length=config.MAX_ROUTE_POINTS)
    current_index: int = Field(..., ge=0)
    departure_time: datetime
    speed: float = Field(18.0, gt=0, le=40, description="Ordered speed through water (kn) of the voyage")
    speed_factor: float = Field(1.0, gt=0.2, le=1.0, description="Speed multiplier in force (slow steaming)")
    draft: float = Field(14.5, gt=0, le=30, description="Draft (m)")
    ship_type: str = Field("container", max_length=40)
    vessel_overrides: Optional[Dict[str, Any]] = None
    priority: str = Field("recommended", max_length=40)
    destination_lat: float = Field(..., ge=-90, le=90)
    destination_lon: float = Field(..., ge=-180, le=180)
    destination_name: Optional[str] = Field(None, max_length=120)
    auto_reroute: bool = True
    progress: Optional[VoyageProgress] = Field(None, description=(
        "Sailed history at current_index. Send it after any speed change or reroute: without it the sailed "
        "part is re-estimated at the CURRENT speed, which is only correct for a constant-speed voyage."))

    @model_validator(mode="after")
    def _check(self):
        if self.current_index > len(self.route) - 1:
            raise ValueError("current_index is beyond the end of the route")
        if self.vessel_overrides is not None and len(self.vessel_overrides) > 20:
            raise ValueError("vessel_overrides accepts at most 20 fields "
                             f"(got {len(self.vessel_overrides)})")
        return self


@router.post("/voyage/monitor")
def voyage_monitor(req: MonitorRequest):
    """Inspect the future segments of the active route against the latest hazards and reroute if needed."""
    try:
        return monitor_voyage(
            route=[{"lat": p.lat, "lon": p.lon} for p in req.route], current_index=req.current_index,
            departure_epoch=_epoch(req.departure_time), service_speed_kn=req.speed, draft=req.draft,
            ship_type=req.ship_type, priority=_priority(req.priority),
            destination=(req.destination_lat, req.destination_lon), destination_name=req.destination_name,
            auto_reroute=req.auto_reroute, speed_factor=req.speed_factor, vessel_overrides=req.vessel_overrides,
            progress=req.progress.model_dump() if req.progress else None)
    except VesselError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except LandMaskUnavailable:
        raise
    except Exception:
        logger.exception("Voyage monitoring failed")
        raise HTTPException(status_code=500, detail="Voyage monitoring failed (see server log).")


@router.get("/hazards")
def hazards():
    """Active cyclones (live GDACS, DEMO scenario or controlled) with the cyclone feed status."""
    cyclones = C.get_active_cyclones()
    return {"cyclones": [C.public_view(c) for c in cyclones], "status": C.hazard_status()}


class ControlledCyclone(BaseModel):
    preset: Optional[str] = Field(None, description="severe | segment | mild", max_length=20)
    name: Optional[str] = Field(None, max_length=80)
    # Placement on the active route, ahead of the vessel ...
    route: Optional[List[RoutePoint]] = Field(None, min_length=2, max_length=config.MAX_ROUTE_POINTS)
    departure_time: Optional[datetime] = None
    speed: float = Field(18.0, gt=0, le=40)
    speed_factor: float = Field(1.0, gt=0.2, le=1.0)
    priority: str = Field("recommended", max_length=40)
    current_index: int = Field(0, ge=0)
    eta_hours: Optional[List[float]] = Field(None, max_length=config.MAX_ROUTE_POINTS,
                                             description="Hours from departure at each route waypoint "
                                             "(from the route plan); default: ordered speed in calm water")
    ahead_fraction: float = Field(0.35, gt=0.0, lt=1.0, description="Position along the REMAINING route")
    # ... or explicit parameters
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lon: Optional[float] = Field(None, ge=-180, le=180)
    max_wind_kt: float = Field(90.0, gt=0, le=200)
    r34_km: float = Field(250.0, ge=0, le=1500)
    r50_km: float = Field(150.0, ge=0, le=1000)
    r64_km: float = Field(70.0, ge=0, le=600)
    heading_deg: float = Field(315.0, ge=0, lt=360)
    speed_kn: float = Field(8.0, ge=0, le=40)


@router.post("/hazards/cyclones/controlled")
def add_controlled_cyclone(req: ControlledCyclone):
    """Inject a controlled cyclone scenario (requires DEMO_CYCLONE_MODE=true). It is labelled 'controlled'."""
    if not config.DEMO_CYCLONE_MODE:
        raise HTTPException(status_code=403, detail="Controlled cyclone scenarios are disabled (set DEMO_CYCLONE_MODE=true)")
    if req.preset and req.preset not in C.SCENARIO_PRESETS:
        raise HTTPException(status_code=422, detail=f"Unknown preset; use one of {sorted(C.SCENARIO_PRESETS)}")
    name = req.name or f"Controlled Cyclone ({req.preset or 'custom'})"
    if req.route:
        if not req.departure_time:
            raise HTTPException(status_code=422, detail="departure_time is required with a route")
        dep = _epoch(req.departure_time)
        plan = build_plan([{"lat": p.lat, "lon": p.lon} for p in req.route], req.speed * req.speed_factor, dep)
        if req.eta_hours and len(req.eta_hours) == len(plan["waypoints"]):
            for w, h in zip(plan["waypoints"], req.eta_hours):      # same ETAs as the dashboard plan
                w["eta_hours"], w["eta_epoch"] = h, dep + h * 3600.0
        n = len(plan["waypoints"])
        i = min(max(0, req.current_index), n - 2)
        frac = (i + req.ahead_fraction * (n - 1 - i)) / (n - 1)
        cyc = C.add_controlled(name=name, route=plan["waypoints"], fraction=frac, preset=req.preset or "severe")
    elif req.lat is not None and req.lon is not None:
        cyc = C.add_controlled(name=name, lat=req.lat, lon=req.lon, max_wind_kt=req.max_wind_kt, r34_km=req.r34_km,
                               r50_km=req.r50_km, r64_km=req.r64_km, heading_deg=req.heading_deg,
                               speed_kn=req.speed_kn, preset=None)
    else:
        raise HTTPException(status_code=422, detail="Give either a route (+departure_time) or lat/lon")
    return {"added": C.public_view(cyc), "status": C.hazard_status()}


@router.delete("/hazards/cyclones/controlled")
def clear_controlled_cyclones():
    """Remove every controlled cyclone scenario (requires DEMO_CYCLONE_MODE=true); returns how many."""
    if not config.DEMO_CYCLONE_MODE:
        raise HTTPException(status_code=403, detail="Controlled cyclone scenarios are disabled (set DEMO_CYCLONE_MODE=true)")
    return {"cleared": C.clear_controlled()}


class OutageRequest(BaseModel):
    weather: Optional[bool] = None
    cyclone: Optional[bool] = None


@router.post("/admin/outage", dependencies=[Depends(require_admin)])
def simulate_outage(req: OutageRequest):
    """
    Simulate an outage of the external weather and/or cyclone APIs (resilience testing).
    Disabled by default; requires VARUNA_ENABLE_ADMIN_API=true, VARUNA_ADMIN_TOKEN and a Bearer token.
    """
    if req.weather is not None:
        net.force_offline(MARINE_SOURCE, req.weather)
        net.force_offline(FORECAST_SOURCE, req.weather)
    if req.cyclone is not None:
        net.force_offline(C.SOURCE, req.cyclone)
    return {"weather": get_weather_status(), "cyclones": C.hazard_status()}


_LAND_CACHE = {}


@router.get("/land")
def land_geojson():
    """Simplified 50m coastline polygons for the routing area: offline basemap fallback."""
    if "body" not in _LAND_CACHE:
        from shapely.geometry import box, mapping
        from routing_engine.land_mask import _get_land_data
        _, land = _get_land_data()          # LandMaskUnavailable -> HTTP 503 (main.py)
        clipped = land.intersection(box(20.0, -25.0, 125.0, 35.0)).simplify(0.03, preserve_topology=True)
        _LAND_CACHE["body"] = json.dumps({"type": "Feature", "properties": {"source": "Natural Earth 1:50m land"},
                                          "geometry": mapping(clipped)})
    return Response(content=_LAND_CACHE["body"], media_type="application/json",
                    headers={"Cache-Control": "public, max-age=86400"})
