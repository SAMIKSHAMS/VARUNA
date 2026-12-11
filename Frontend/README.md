# Varuna Frontend

Single-page app (Leaflet + Tailwind CDN, with offline copies in `vendor/`). `index.html` is the one
canonical copy; the backend serves it at <http://127.0.0.1:8000/> (also under `/project/` for old links).

- Vessel classes, speed/draft ranges and data status come from the backend (`/api/vessels`, `/api/status`).
- Map palette is colour-blind-conscious (Okabe-Ito based) and every route also has its own dash
  pattern and on-map label; hazards use red, moderate risk yellow diamonds, missing forecast hollow rings.
- The voyage simulator plays back the backend's voyage plan and calls `/api/voyage/monitor` to reroute.
  It sends the sailed history (`progress`) with every check. After a reroute or an en-route speed change,
  the headline distance / ETA / fuel / safety, the CII and CO2 panel, the advisory and the banner show the
  *current* voyage (sailed part + re-planned remainder); unit toggles re-render those values, never the
  original plan. Changing the speed during a voyage re-plans only the remaining part.
- Data labels: FCST (model forecast), CACHED, STALE (values withheld), DEMO (synthetic), NO DATA.

Tools (`tools/`):
- `check_dom_ids.js` — `node Frontend/tools/check_dom_ids.js` lists element ids used by the script but missing from the page.
- `ui_sync_check.html` — browser regression check of the dashboard/simulator synchronisation; open
  `/project/tools/ui_sync_check.html` on a running backend (uses the opt-in `?testHooks=1` hook).

Opening `index.html` directly from disk is not supported by default: the API only accepts the origins
in `VARUNA_CORS_ORIGINS`. See the root `README.md` for how to run the full system.
