import logging

from fastapi import APIRouter, HTTPException

from routes.schemas import RouteRequest, RouteResponse
from routing_engine.land_mask import LandMaskUnavailable
from services.routing_service import InputError, NoNavigableRoute, calculate_route

logger = logging.getLogger("varuna.route")

router = APIRouter()


@router.post("/calculate", response_model=RouteResponse)
def calculate_route_api(request: RouteRequest):
    try:
        return calculate_route(request)
    except InputError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except NoNavigableRoute as e:
        raise HTTPException(status_code=422, detail=str(e))
    except LandMaskUnavailable:
        raise                                   # -> HTTP 503 (handler in main.py)
    except Exception:
        logger.exception("Route calculation failed")
        raise HTTPException(status_code=500, detail="Route calculation failed (see server log).")
