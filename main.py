import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from routes.route_api import router

app = FastAPI(title="OceanNav AI - Optimal Ship Routing System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Frontend", "Project")
INDEX_HTML = os.path.join(FRONTEND_DIR, "index.html")

@app.get("/health")
def health():
    return {"status": "ok", "service": "OceanNav AI Routing Backend", "version": "1.0.0"}

app.include_router(
    router,
    prefix="/api/route",
    tags=["Route"]
)

# Serve Frontend SPA directly
if os.path.exists(FRONTEND_DIR):
    app.mount("/project", StaticFiles(directory=FRONTEND_DIR, html=True), name="project")

@app.get("/")
def serve_index():
    if os.path.exists(INDEX_HTML):
        return FileResponse(INDEX_HTML)
    return {"status": "ok", "message": "OceanNav AI Routing API Online"}