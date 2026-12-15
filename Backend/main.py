import os
import sys
import logging
import threading
from contextlib import asynccontextmanager

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from routes.route_api import router as route_router
from services import config
from routes.info_api import router as info_router
from routes.system_api import router as system_router
from routes.voyage_api import router as voyage_router
from routing_engine.land_mask import LandMaskUnavailable

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

FRONTEND_DIR = os.path.join(os.path.dirname(BACKEND_DIR), "Frontend")
INDEX_HTML = os.path.join(FRONTEND_DIR, "index.html")
VERSION = "2.3.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Build the coastline polygons, the distance-to-coast field and the routing
    # graph (corridors + offshore lanes, with clearance / depth samples) once at
    # startup so the first route request is not slowed down by geometry work.
    from routing_engine.land_mask import _get_land_data
    from routing_engine.engine import _get_layer
    try:
        _get_land_data()
        layer = _get_layer()
    except LandMaskUnavailable as e:
        # Fail safe: the server still answers /health and /api/status (which report the problem),
        # but every routing endpoint returns HTTP 503 until the dataset is restored.
        logging.getLogger("varuna").critical("Routing DISABLED - %s", e)
        layer = {"nodes": {}}

    # Forecast warm-up for the routing-graph cells, THROTTLED (50 cells every 12 s, inside the
    # call budget). The previous start-up prefetch requested every node at once (~1,000
    # location-calls in seconds), exceeded Open-Meteo's 600 calls/min free limit and caused
    # HTTP 429 for all requests -> "live data unavailable".
    def _warm_forecast():
        from services.weather_service import cell_key, warm_cells
        if config.DEMO_MODE:
            return
        warm_cells([cell_key(lat, lon) for lat, lon in layer["nodes"].values()])

    def _prefetch_cyclones():
        from services.cyclone_service import refresh_live
        from services.cyclone_crosscheck import refresh as refresh_crosscheck
        try:
            refresh_live(force=True)
        except Exception:
            logging.getLogger("varuna").warning("Cyclone feed prefetch failed; will retry on demand")
        try:
            refresh_crosscheck(force=True)
        except Exception:
            logging.getLogger("varuna").warning("Cyclone cross-check prefetch failed; will retry later")

    log = logging.getLogger("varuna.config")
    for issue in config.validate():
        getattr(log, {"error": "error", "warning": "warning"}.get(issue["level"], "info"))(
            "%s: %s", issue["key"] or "config", issue["message"])
    if config.LOADED_ENV_FILES:
        log.info("Loaded settings from %s", ", ".join(config.LOADED_ENV_FILES))

    threading.Thread(target=_prefetch_cyclones, daemon=True).start()
    threading.Thread(target=_warm_forecast, daemon=True).start()
    logging.getLogger("varuna").info("Modes: DEMO_MODE=%s DEMO_CYCLONE_MODE=%s", config.DEMO_MODE, config.DEMO_CYCLONE_MODE)
    yield


_docs = {} if config.ENABLE_API_DOCS else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Varuna - Maritime Routing Decision-Support Prototype", version=VERSION, lifespan=lifespan, **_docs)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.exception_handler(LandMaskUnavailable)
async def _land_mask_unavailable(request: Request, exc: LandMaskUnavailable):
    return JSONResponse(status_code=503, content={
        "detail": f"Routing unavailable: {exc}. No route is produced without a coastline check."})


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    # Log the details server-side; never return stack traces or internal messages to clients.
    logging.getLogger("varuna").exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error (see server log)."})


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.get("/health")
@app.get("/api/health")
def health():
    """Liveness and version; 'degraded' with routing_available=false when the coastline dataset is missing."""
    from routing_engine import land_mask
    ok = land_mask.available()
    return {"status": "ok" if ok else "degraded", "service": "Varuna Routing Backend", "version": VERSION,
            "routing_available": ok, "demo_mode": config.DEMO_MODE}


app.include_router(route_router, prefix="/api/route", tags=["Route"])
app.include_router(info_router, prefix="/api", tags=["Info"])
app.include_router(voyage_router, prefix="/api", tags=["Voyage & Hazards"])
app.include_router(system_router, prefix="/api", tags=["Providers & Configuration"])

# Serve the single-page frontend (Frontend/index.html). /project is kept for compatibility
# with links to the former Frontend/Project/ location.
if os.path.exists(FRONTEND_DIR):
    app.mount("/project", StaticFiles(directory=FRONTEND_DIR, html=True), name="project")
    # bundled Leaflet / Tailwind used when the CDNs are unreachable (offline operation)
    if os.path.isdir(os.path.join(FRONTEND_DIR, "vendor")):
        app.mount("/vendor", StaticFiles(directory=os.path.join(FRONTEND_DIR, "vendor")), name="vendor")


@app.get("/")
def serve_index():
    """The single-page frontend (Frontend/index.html), or a short JSON notice when the folder is absent."""
    if os.path.exists(INDEX_HTML):
        # always revalidate: browsers must not keep running an outdated copy of the single-page app
        return FileResponse(INDEX_HTML, headers={"Cache-Control": "no-cache"})
    return {"status": "ok", "message": "Varuna Routing API Online"}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host="127.0.0.1", port=port)
