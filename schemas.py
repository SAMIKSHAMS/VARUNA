from pydantic import BaseModel


class RouteRequest(BaseModel):
    start_lat: float
    start_lon: float

    destination_lat: float
    destination_lon: float

    ship_type: str
    speed: float
    draft: float

    priority: str


class RouteResponse(BaseModel):
    recommended_route: list
    safest_route: list
    fastest_route: list

    fuel: float
    eta: float
    safety: float
    cii: str
    risk: str