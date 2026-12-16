from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field, model_validator
from typing import List, Dict, Any, Optional

# Marine forecast data run ~240 h from 00:00 UTC today, i.e. ~9-10 days ahead. Departures are
# limited to 9 days ahead; segments of a voyage that end past the horizon are flagged
# 'beyond_horizon' (no forecast) rather than filled with other data.
MAX_DEPARTURE_AHEAD = timedelta(days=9)
MAX_DEPARTURE_PAST = timedelta(hours=1)


# =========================
# REQUEST MODEL
# =========================

class RouteRequest(BaseModel):
    start_lat: float = Field(..., ge=-90, le=90)
    start_lon: float = Field(..., ge=-180, le=180)
    destination_lat: float = Field(..., ge=-90, le=90)
    destination_lon: float = Field(..., ge=-180, le=180)
    speed: float = Field(18.0, gt=0, le=40, description=(
        "Ordered operating speed THROUGH THE WATER, knots. Must lie inside the vessel class range "
        "(GET /api/vessels); otherwise HTTP 422."))
    draft: float = Field(14.5, gt=0, le=30, description=(
        "Draft in metres: vertical distance from the waterline to the lowest point of the hull (keel). "
        "Must lie between the class ballast draft and summer draft; otherwise HTTP 422."))
    ship_type: str = Field("container", max_length=40, description="Vessel class id from GET /api/vessels")
    vessel_overrides: Optional[Dict[str, Any]] = Field(None, description=(
        "Optional vessel particulars replacing the class defaults, e.g. {\"dwt\": 95000, "
        "\"me_fuel_tpd_at_ref\": 80, \"ref_speed_kn\": 18, \"hs_limit_m\": 4.5, \"wind_limit_kt\": 35}"))
    priority: str = Field("recommended", max_length=40)
    departure_time: Optional[datetime] = Field(None, description=(
        "Departure (ISO 8601). A value without an offset is taken as UTC. Default: now. "
        "Allowed: now - 1 h to now + 9 days (forecast window)."))

    @model_validator(mode="after")
    def _check(self):
        if abs(self.start_lat - self.destination_lat) < 1e-4 and abs(self.start_lon - self.destination_lon) < 1e-4:
            raise ValueError("Start and destination must be different locations")
        if self.vessel_overrides is not None and len(self.vessel_overrides) > 20:
            raise ValueError("vessel_overrides accepts at most 20 fields "
                             f"(got {len(self.vessel_overrides)})")
        if self.departure_time is not None:
            dep = self.departure_time
            if dep.tzinfo is None:
                dep = dep.replace(tzinfo=timezone.utc)
            dep = dep.astimezone(timezone.utc)
            now = datetime.now(timezone.utc)
            if dep < now - MAX_DEPARTURE_PAST:
                raise ValueError("Departure time is in the past: plan from now or later (forecast data start today)")
            if dep > now + MAX_DEPARTURE_AHEAD:
                raise ValueError("Departure time must be within 9 days from now (marine forecast window)")
            self.departure_time = dep
        return self


# =========================
# ROUTE POINT
# =========================

class RoutePoint(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)


# =========================
# RESPONSE MODEL
# =========================

class RouteResponse(BaseModel):
    computation_status: str = "COMPUTED"
    computation_time_ms: Optional[int] = None
    timings_ms: Optional[Dict[str, Any]] = {}

    recommended_route: List[RoutePoint]
    safest_route: List[RoutePoint]
    fastest_route: List[RoutePoint]
    fuel_efficient_route: Optional[List[RoutePoint]] = []

    distance_km: float
    fuel: float
    eta: float
    safety: float
    cii: str
    risk: str
    priority: str = "recommended"

    priority_metrics: Optional[Dict[str, Any]] = {}
    cii_details: Optional[Dict[str, Any]] = {}
    cii_comparison: Optional[Dict[str, Any]] = {}
    weather_penalty_analysis: Optional[Dict[str, Any]] = {}
    land_safety_validation: Optional[Dict[str, Any]] = {}
    recommended_safety: Dict[str, Any]
    safest_safety: Dict[str, Any]
    fastest_safety: Dict[str, Any]
    efficient_safety: Optional[Dict[str, Any]] = {}
    captain_advisory: Optional[Dict[str, Any]] = {}
    route_analyses: Optional[Dict[str, Any]] = {}
    selection: Optional[Dict[str, Any]] = {}
    candidate_routes: Optional[List[Dict[str, Any]]] = []
    port_access: Optional[List[Dict[str, Any]]] = []
    search_meta: Optional[Dict[str, Any]] = {}
    explanations: Optional[List[str]] = []
    weather_status: Optional[Dict[str, Any]] = {}
    weather_mode: Optional[str] = None
    data_status: Optional[Dict[str, Any]] = {}
    departure_time_utc: Optional[str] = None
    vessel: Optional[Dict[str, Any]] = {}
    cyclones: Optional[List[Dict[str, Any]]] = []
    hazard_status: Optional[Dict[str, Any]] = {}
    route_validity: Optional[Dict[str, Any]] = {}
    data_provenance: Optional[Dict[str, Any]] = {}
    demo_mode: bool = False
    disclaimer: Optional[str] = None
