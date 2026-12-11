# Bathymetry data

`gebco2020_indian_ocean.npz` holds subsets of the **GEBCO 2020 Grid** (15 arc-second global
terrain model, elevation in metres, negative = below mean sea level), downloaded once from the
NOAA CoastWatch ERDDAP server (`griddap/GEBCO_2020`) on 2026-10-11:

| key | area | resolution |
|---|---|---|
| `singapore_*` | 0.95–1.5°N, 103.3–104.6°E | 15″ (~460 m) |
| `malacca_*` | 0.9–6.2°N, 94.8–104.6°E | 30″ (~0.9 km) |
| `kutch_*`, `khambhat_*`, `palk_*`, `hormuz_*`, `hooghly_*`, `babelmandeb_*` | gulfs / straits on the routing graph | 30″ |
| `region_*` | 12°S–32°N, 40–122°E | 2′ (~3.7 km) |

`*_alt` = elevation (m), `*_meta` = `[lat0, dlat, nlat, lon0, dlon, nlon]`, `_order` = lookup order
(finest first).

Citation: GEBCO Compilation Group (2020) GEBCO 2020 Grid, doi:10.5285/a29c5465-b138-234d-e053-6c86abc040b9.
The GEBCO grid is free to use and redistribute with attribution. **Licence statement from the
dataset: "should not be used for navigation or any purpose relating to safety at sea."** Varuna
uses it only for indicative open-water draft checks; port approaches and narrow channels are
reported as *unverified* (see `services/bathymetry.py`).

Replaced (2026-10-11): NOAA ETOPO1, which showed 2–13 m in the Malacca/Singapore traffic lanes
(GEBCO: 31–42 m in the Malacca lanes, 33 m in the Singapore Strait TSS).
