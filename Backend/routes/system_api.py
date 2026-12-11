"""Provider registry, configuration diagnostics, map configuration and the optional tile proxy."""
from collections import OrderedDict
import os
import threading

import requests
from fastapi import APIRouter, HTTPException, Response

from services import config
from services.providers import map_config, registry

router = APIRouter()
_tiles = OrderedDict()
_tiles_lock = threading.Lock()
TILE_CACHE_MAX = 3000


@router.get("/providers")
def providers():
    """Every external source, dataset and reference table, with live status, key needs and licence."""
    # file names only: absolute server paths are not disclosed
    return {"providers": registry(), "config_issues": config.validate(),
            "env_files_loaded": [os.path.basename(p) for p in config.LOADED_ENV_FILES]}


@router.get("/config/map")
def map_settings():
    """Basemap the browser should use. Secret keys are never included (MapTiler goes through /api/tiles)."""
    return map_config()


@router.get("/tiles/maptiler/{z}/{x}/{y}.png")
def maptiler_tile(z: int, x: int, y: int):
    """Server-side proxy so the MapTiler key never reaches the browser."""
    if not config.MAPTILER_API_KEY:
        raise HTTPException(status_code=404, detail="MapTiler is not configured (set MAPTILER_API_KEY)")
    if not (0 <= z <= 20 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise HTTPException(status_code=400, detail="invalid tile coordinates")
    key = (z, x, y)
    with _tiles_lock:
        if key in _tiles:
            _tiles.move_to_end(key)
            body, ctype = _tiles[key]
            return Response(content=body, media_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
    url = f"https://api.maptiler.com/maps/{config.MAPTILER_STYLE}/256/{z}/{x}/{y}.png"
    try:
        r = requests.get(url, params={"key": config.MAPTILER_API_KEY}, timeout=10)
    except requests.RequestException as e:
        # the exception text contains the request URL, i.e. the secret key: never return it
        raise HTTPException(status_code=502, detail=f"tile provider unreachable ({type(e).__name__})")
    if not r.ok:
        raise HTTPException(status_code=502, detail=f"tile provider answered HTTP {r.status_code}")
    ctype = r.headers.get("content-type", "image/png")
    with _tiles_lock:
        _tiles[key] = (r.content, ctype)
        while len(_tiles) > TILE_CACHE_MAX:
            _tiles.popitem(last=False)
    return Response(content=r.content, media_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
