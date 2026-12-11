# Varuna validation report

Generated 2026-10-11T17:51:36.477461+00:00 by `Backend/scripts/validate_scenarios.py` with live data (weather status at the end of the run: **LIVE**, cyclone feed: **LIVE**, live Indian Ocean cyclones: 0). Numbers are model outputs for this run; they are not accuracy measurements against real voyages.

**Checks: 43 PASS, 0 FAIL.**

## Checks

| Check | Result | Detail |
|---|---|---|
| Chennai -> Singapore: zero land crossings (all labels, all runs) | PASS |  |
| Chennai -> Singapore: speed change re-planned the track (ETA still ordered) | PASS |  |
| Chennai -> Singapore: draft 10 -> 14.5 m raises fuel (same track) | PASS | (282.8 / 358.0 t) |
| Chennai -> Singapore: ship type changes fuel and CO2 | PASS |  |
| Chennai -> Singapore: CII uses each type's own reference line | PASS |  |
| Chennai -> Singapore: departure shift changes forecast-at-ETA conditions | PASS | (weather fuel effect now/+3d/+7d: 12.8 / 8.1 / 8.9 t; beyond-horizon points: 0 / 0 / 15) |
| Chennai -> Singapore: >= 2 distinct candidate tracks | PASS | (4) |
| Chennai -> Singapore: ship types whose recommended track differs from the container's | INFO | tanker, vlcc |
| Chennai -> Singapore: impossible speed / draft rejected (HTTP 422) | PASS |  |
| Mumbai -> Singapore: zero land crossings (all labels, all runs) | PASS |  |
| Mumbai -> Singapore: speed 12->18->24 kn lowers ETA | PASS | (214.5 / 142.6 / 106.3 h) |
| Mumbai -> Singapore: speed 12->18->24 kn raises voyage fuel | PASS | (274.1 / 558.5 / 962.6 t) |
| Mumbai -> Singapore: draft 10 -> 14.5 m raises fuel (same track) | PASS | (441.2 / 558.5 t) |
| Mumbai -> Singapore: ship type changes fuel and CO2 | PASS |  |
| Mumbai -> Singapore: CII uses each type's own reference line | PASS |  |
| Mumbai -> Singapore: departure shift changes forecast-at-ETA conditions | PASS | (weather fuel effect now/+3d/+7d: 22.7 / 17.2 / 4.0 t; beyond-horizon points: 0 / 0 / 33) |
| Mumbai -> Singapore: >= 2 distinct candidate tracks | PASS | (4) |
| Mumbai -> Singapore: ship types whose recommended track differs from the container's | INFO | vlcc |
| Mumbai -> Singapore: impossible speed / draft rejected (HTTP 422) | PASS |  |
| Mumbai -> Colombo: zero land crossings (all labels, all runs) | PASS |  |
| Mumbai -> Colombo: speed 12->18->24 kn lowers ETA | PASS | (77.5 / 51.9 / 39.0 h) |
| Mumbai -> Colombo: speed 12->18->24 kn raises voyage fuel | PASS | (99.0 / 203.2 / 353.0 t) |
| Mumbai -> Colombo: draft 10 -> 14.5 m raises fuel (same track) | PASS | (160.5 / 203.2 t) |
| Mumbai -> Colombo: ship type changes fuel and CO2 | PASS |  |
| Mumbai -> Colombo: CII uses each type's own reference line | PASS |  |
| Mumbai -> Colombo: departure shift changes forecast-at-ETA conditions | PASS | (weather fuel effect now/+3d/+7d: 5.9 / 3.3 / 3.4 t; beyond-horizon points: 0 / 0 / 0) |
| Mumbai -> Colombo: >= 2 distinct candidate tracks | PASS | (4) |
| Mumbai -> Colombo: ship types whose recommended track differs from the container's | INFO | vlcc |
| Mumbai -> Colombo: impossible speed / draft rejected (HTTP 422) | PASS |  |
| Singapore -> Colombo: zero land crossings (all labels, all runs) | PASS |  |
| Singapore -> Colombo: speed 12->18->24 kn lowers ETA | PASS | (132.9 / 90.2 / 67.6 h) |
| Singapore -> Colombo: speed 12->18->24 kn raises voyage fuel | PASS | (169.8 / 353.2 / 611.9 t) |
| Singapore -> Colombo: draft 10 -> 14.5 m raises fuel (same track) | PASS | (279.0 / 353.2 t) |
| Singapore -> Colombo: ship type changes fuel and CO2 | PASS |  |
| Singapore -> Colombo: CII uses each type's own reference line | PASS |  |
| Singapore -> Colombo: departure shift changes forecast-at-ETA conditions | PASS | (weather fuel effect now/+3d/+7d: 4.0 / -7.7 / -2.4 t; beyond-horizon points: 0 / 0 / 14) |
| Singapore -> Colombo: >= 2 distinct candidate tracks | PASS | (4) |
| Singapore -> Colombo: ship types whose recommended track differs from the container's | INFO | tanker |
| Singapore -> Colombo: impossible speed / draft rejected (HTTP 422) | PASS |  |
| Chennai -> Singapore: no cyclone - no unnecessary detour (<= 5% longer than static) | PASS | (2937.9 vs 2937.9 km) |
| Chennai -> Singapore: severe cyclone - Varuna max risk below severe threshold, static at/above it | PASS | (static 100.0, varuna 39.3) |
| Mumbai -> Singapore: no cyclone - no unnecessary detour (<= 5% longer than static) | PASS | (4560.3 vs 4560.3 km) |
| Mumbai -> Singapore: severe cyclone - Varuna max risk below severe threshold, static at/above it | PASS | (static 100.0, varuna 0.0) |
| Mumbai -> Colombo: no cyclone - no unnecessary detour (<= 5% longer than static) | PASS | (1679.4 vs 1679.4 km) |
| Mumbai -> Colombo: severe cyclone - Varuna max risk below severe threshold, static at/above it | PASS | (static 100.0, varuna 17.9) |
| Singapore -> Colombo: no cyclone - no unnecessary detour (<= 5% longer than static) | PASS | (2972.5 vs 2972.5 km) |
| Singapore -> Colombo: severe cyclone - Varuna max risk below severe threshold, static at/above it | PASS | (static 100.0, varuna 15.8) |

## Scenario matrix (recommended route)

| Route | Case | km | ETA h | Fuel t | Cost USD | CO2 t | Risk | Draft check | CII (band) | Weather | Coverage | Candidates | s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Chennai -> Singapore | container @ service speed, design draft | 2938 | 91.4 | 358.0 | 336,194 | 1114.7 | 13.4 | PASS_OPEN_WATER (96% verified) | 7.027 (D) | CACHED | 100% | 4 | 2.0 |
| Chennai -> Singapore | bulk @ service speed, design draft | 2938 | 127.9 | 159.9 | 179,077 | 497.9 | 13.4 | PASS_OPEN_WATER (96% verified) | 3.828 (C) | CACHED | 100% | 3 | 0.1 |
| Chennai -> Singapore | tanker @ service speed, design draft | 2980 | 124.0 | 211.8 | 312,097 | 659.5 | 12.7 | PASS_OPEN_WATER (96% verified) | 3.564 (C) | CACHED | 100% | 3 | 0.1 |
| Chennai -> Singapore | vlcc @ service speed, design draft | 2980 | 128.3 | 342.1 | 452,640 | 1065.3 | 14.0 | PASS_OPEN_WATER (94% verified) - port depth exceeded: Chennai Port, Port of Singapore | 2.207 (C) | CACHED | 100% | 3 | 0.1 |
| Chennai -> Singapore | general_cargo @ service speed, design draft | 2938 | 127.9 | 93.3 | 111,124 | 290.4 | 13.3 | PASS_OPEN_WATER (96% verified) | 15.257 (D) | CACHED | 100% | 3 | 0.1 |
| Chennai -> Singapore | lng_carrier @ service speed, design draft | 2938 | 97.1 | 303.6 | 399,719 | 834.9 | 13.4 | PASS_OPEN_WATER (96% verified) | 6.191 (A) | CACHED | 100% | 3 | 0.3 |
| Chennai -> Singapore | lpg_carrier @ service speed, design draft | 2938 | 110.1 | 174.4 | 291,638 | 542.9 | 13.4 | PASS_OPEN_WATER (96% verified) | 6.223 (B) | CACHED | 100% | 3 | 0.5 |
| Chennai -> Singapore | container 12 kn | 2983 | 138.6 | 177.1 | 283,079 | 551.5 | 13.3 | PASS_OPEN_WATER (95% verified) | 3.424 (A) | CACHED | 100% | 3 | 0.5 |
| Chennai -> Singapore | container 24 kn | 2938 | 68.7 | 621.8 | 471,343 | 1936.3 | 13.5 | PASS_OPEN_WATER (96% verified) | 12.206 (E) | CACHED | 100% | 3 | 0.5 |
| Chennai -> Singapore | container draft 10 m | 2938 | 91.4 | 282.8 | 289,568 | 880.6 | 13.4 | PASS_OPEN_WATER (96% verified) | 5.551 (B) | CACHED | 100% | 4 | 0.5 |
| Chennai -> Singapore | vlcc draft 12 m (ballast) | 2938 | 127.9 | 234.8 | 385,411 | 731.2 | 13.4 | PASS_OPEN_WATER (96% verified) | 1.536 (A) | CACHED | 100% | 3 | 0.5 |
| Chennai -> Singapore | container depart +3 d | 2980 | 91.5 | 358.3 | 336,484 | 1115.7 | 12.8 | PASS_OPEN_WATER (96% verified) | 6.933 (D) | CACHED | 100% | 4 | 0.5 |
| Chennai -> Singapore | container depart +7 d | 2938 | 90.4 | 354.0 | 332,497 | 1102.5 | 19.0 | PASS_OPEN_WATER (96% verified) | 6.95 (D) | CACHED | 58% (15 beyond horizon) | 3 | 0.5 |
| Chennai -> Singapore | INVALID bulk @ 18 kn | rejected: Operating speed 18 kn is outside the Bulk carrier (Kamsarmax ~82,000 DWT) range 7-15 kn |||||||||||||
| Chennai -> Singapore | INVALID container draft 16 m | rejected: Draft 16 m is outside the Container ship (~8,500 TEU) range 9 m (ballast) - 14.5 m (summer draft) |||||||||||||
| Mumbai -> Singapore | container @ service speed, design draft | 4560 | 142.6 | 558.5 | 524,509 | 1739.1 | 13.1 | PASS_OPEN_WATER (97% verified) | 7.063 (D) | CACHED | 100% | 4 | 0.8 |
| Mumbai -> Singapore | bulk @ service speed, design draft | 4560 | 197.9 | 247.4 | 277,097 | 770.4 | 12.9 | PASS_OPEN_WATER (97% verified) | 3.816 (C) | LIVE | 100% | 4 | 2.1 |
| Mumbai -> Singapore | tanker @ service speed, design draft | 4560 | 190.4 | 325.3 | 479,388 | 1013.0 | 12.9 | PASS_OPEN_WATER (97% verified) - port depth exceeded: Mumbai Port | 3.577 (C) | LIVE | 100% | 4 | 0.9 |
| Mumbai -> Singapore | vlcc @ service speed, design draft | 4603 | 199.2 | 531.3 | 702,939 | 1654.4 | 16.2 | PASS_OPEN_WATER (97% verified) - port depth exceeded: Mumbai Port, Port of Singapore | 2.219 (C) | LIVE | 100% | 4 | 1.2 |
| Mumbai -> Singapore | general_cargo @ service speed, design draft | 4560 | 197.9 | 144.3 | 171,949 | 449.4 | 12.9 | PASS_OPEN_WATER (98% verified) | 15.21 (D) | LIVE | 100% | 4 | 0.7 |
| Mumbai -> Singapore | lng_carrier @ service speed, design draft | 4560 | 150.6 | 470.7 | 619,745 | 1294.4 | 13.0 | PASS_OPEN_WATER (98% verified) | 6.185 (A) | LIVE | 100% | 4 | 0.8 |
| Mumbai -> Singapore | lpg_carrier @ service speed, design draft | 4560 | 171.4 | 271.4 | 453,877 | 845.0 | 13.0 | PASS_OPEN_WATER (98% verified) | 6.239 (B) | LIVE | 100% | 4 | 0.8 |
| Mumbai -> Singapore | container 12 kn | 4560 | 214.5 | 274.1 | 438,090 | 853.6 | 12.9 | PASS_OPEN_WATER (97% verified) | 3.466 (A) | LIVE | 100% | 4 | 0.7 |
| Mumbai -> Singapore | container 24 kn | 4560 | 106.3 | 962.6 | 729,695 | 2997.6 | 12.9 | PASS_OPEN_WATER (97% verified) | 12.174 (E) | LIVE | 100% | 4 | 0.8 |
| Mumbai -> Singapore | container draft 10 m | 4560 | 142.6 | 441.2 | 451,767 | 1373.8 | 13.1 | PASS_OPEN_WATER (98% verified) | 5.579 (B) | LIVE | 100% | 4 | 0.8 |
| Mumbai -> Singapore | vlcc draft 12 m (ballast) | 4560 | 197.9 | 363.3 | 596,370 | 1131.4 | 12.9 | PASS_OPEN_WATER (98% verified) | 1.532 (A) | LIVE | 100% | 4 | 0.8 |
| Mumbai -> Singapore | container depart +3 d | 4560 | 141.2 | 553.0 | 519,307 | 1721.9 | 12.9 | PASS_OPEN_WATER (97% verified) | 6.993 (D) | LIVE | 100% | 4 | 0.8 |
| Mumbai -> Singapore | container depart +7 d | 4560 | 137.8 | 539.8 | 506,958 | 1681.0 | 24.4 | PASS_OPEN_WATER (97% verified) | 6.827 (D) | LIVE | 35% (33 beyond horizon) | 4 | 0.9 |
| Mumbai -> Singapore | INVALID bulk @ 18 kn | rejected: Operating speed 18 kn is outside the Bulk carrier (Kamsarmax ~82,000 DWT) range 7-15 kn |||||||||||||
| Mumbai -> Singapore | INVALID container draft 16 m | rejected: Draft 16 m is outside the Container ship (~8,500 TEU) range 9 m (ballast) - 14.5 m (summer draft) |||||||||||||
| Mumbai -> Colombo | container @ service speed, design draft | 1679 | 51.9 | 203.2 | 190,849 | 632.8 | 13.5 | PASS_OPEN_WATER (95% verified) | 6.978 (D) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | bulk @ service speed, design draft | 1679 | 71.6 | 89.5 | 100,198 | 278.6 | 13.4 | PASS_OPEN_WATER (95% verified) | 3.746 (C) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | tanker @ service speed, design draft | 1679 | 69.0 | 117.9 | 173,727 | 367.1 | 13.4 | PASS_OPEN_WATER (95% verified) - port depth exceeded: Mumbai Port | 3.52 (B) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | vlcc @ service speed, design draft | 1722 | 73.0 | 194.6 | 257,486 | 606.0 | 18.6 | PASS_OPEN_WATER (95% verified) - port depth exceeded: Mumbai Port, Port of Colombo | 2.172 (C) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | general_cargo @ service speed, design draft | 1679 | 71.6 | 52.2 | 62,177 | 162.5 | 13.4 | PASS_OPEN_WATER (95% verified) | 14.934 (D) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | lng_carrier @ service speed, design draft | 1679 | 54.8 | 171.4 | 225,611 | 471.2 | 13.4 | PASS_OPEN_WATER (95% verified) | 6.113 (A) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | lpg_carrier @ service speed, design draft | 1679 | 62.1 | 98.3 | 164,457 | 306.2 | 13.5 | PASS_OPEN_WATER (95% verified) | 6.139 (B) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | container 12 kn | 1679 | 77.5 | 99.0 | 158,204 | 308.2 | 13.4 | PASS_OPEN_WATER (95% verified) | 3.399 (A) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | container 24 kn | 1679 | 39.0 | 353.0 | 267,568 | 1099.2 | 13.4 | PASS_OPEN_WATER (95% verified) | 12.121 (E) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | container draft 10 m | 1679 | 51.9 | 160.5 | 164,380 | 499.9 | 13.5 | PASS_OPEN_WATER (95% verified) | 5.512 (B) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | vlcc draft 12 m (ballast) | 1679 | 71.6 | 131.4 | 215,649 | 409.1 | 13.4 | PASS_OPEN_WATER (95% verified) | 1.504 (A) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | container depart +3 d | 1679 | 51.2 | 200.6 | 188,392 | 624.7 | 13.5 | PASS_OPEN_WATER (95% verified) | 6.889 (D) | LIVE | 100% | 4 | 0.2 |
| Mumbai -> Colombo | container depart +7 d | 1679 | 51.2 | 200.7 | 188,463 | 624.9 | 13.4 | PASS_OPEN_WATER (95% verified) | 6.891 (D) | LIVE | 100% | 4 | 0.3 |
| Mumbai -> Colombo | INVALID bulk @ 18 kn | rejected: Operating speed 18 kn is outside the Bulk carrier (Kamsarmax ~82,000 DWT) range 7-15 kn |||||||||||||
| Mumbai -> Colombo | INVALID container draft 16 m | rejected: Draft 16 m is outside the Container ship (~8,500 TEU) range 9 m (ballast) - 14.5 m (summer draft) |||||||||||||
| Singapore -> Colombo | container @ service speed, design draft | 2972 | 90.2 | 353.2 | 331,745 | 1100.0 | 13.4 | PASS_OPEN_WATER (96% verified) | 6.853 (D) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | bulk @ service speed, design draft | 2972 | 124.0 | 155.0 | 173,565 | 482.6 | 13.3 | PASS_OPEN_WATER (96% verified) | 3.667 (C) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | tanker @ service speed, design draft | 2981 | 119.4 | 203.9 | 300,470 | 634.9 | 13.2 | PASS_OPEN_WATER (96% verified) | 3.43 (B) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | vlcc @ service speed, design draft | 2972 | 124.0 | 330.6 | 437,423 | 1029.5 | 14.8 | PASS_OPEN_WATER (95% verified) - port depth exceeded: Port of Singapore, Port of Colombo | 2.138 (C) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | general_cargo @ service speed, design draft | 2972 | 124.0 | 90.4 | 107,703 | 281.5 | 13.3 | PASS_OPEN_WATER (96% verified) | 14.616 (D) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | lng_carrier @ service speed, design draft | 2972 | 95.8 | 299.4 | 394,208 | 823.3 | 13.3 | PASS_OPEN_WATER (96% verified) | 6.035 (A) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | lpg_carrier @ service speed, design draft | 2972 | 107.8 | 170.6 | 285,374 | 531.3 | 13.3 | PASS_OPEN_WATER (96% verified) | 6.018 (B) | LIVE | 100% | 4 | 0.5 |
| Singapore -> Colombo | container 12 kn | 2972 | 132.9 | 169.8 | 271,385 | 528.8 | 13.3 | PASS_OPEN_WATER (96% verified) | 3.294 (A) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | container 24 kn | 2972 | 67.6 | 611.9 | 463,863 | 1905.5 | 13.3 | PASS_OPEN_WATER (96% verified) | 11.872 (E) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | container draft 10 m | 2972 | 90.2 | 279.0 | 285,737 | 868.9 | 13.4 | PASS_OPEN_WATER (96% verified) | 5.414 (B) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | vlcc draft 12 m (ballast) | 2972 | 124.0 | 227.6 | 373,547 | 708.7 | 13.3 | PASS_OPEN_WATER (96% verified) | 1.472 (A) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | container depart +3 d | 2972 | 87.2 | 341.5 | 320,752 | 1063.5 | 13.3 | PASS_OPEN_WATER (96% verified) | 6.626 (C) | LIVE | 100% | 4 | 0.4 |
| Singapore -> Colombo | container depart +7 d | 2972 | 88.6 | 346.8 | 325,729 | 1080.0 | 21.1 | PASS_OPEN_WATER (96% verified) | 6.729 (C) | LIVE | 60% (14 beyond horizon) | 4 | 0.4 |
| Singapore -> Colombo | INVALID bulk @ 18 kn | rejected: Operating speed 18 kn is outside the Bulk carrier (Kamsarmax ~82,000 DWT) range 7-15 kn |||||||||||||
| Singapore -> Colombo | INVALID container draft 16 m | rejected: Draft 16 m is outside the Container ship (~8,500 TEU) range 9 m (ballast) - 14.5 m (summer draft) |||||||||||||

## Static baseline vs Varuna (container, 18 kn, controlled cyclone on the static track's mid-point)

Static baseline = shortest corridor track planned without weather or cyclones, analysed with the same model under the same scenario.

| Route | Scenario | Static max risk | Varuna max risk | Static gale h | Varuna gale h | Static risk-h | Varuna risk-h | Extra km | Extra h | Extra fuel t | Plan s | Reroute on static track |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Chennai -> Singapore | none | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | +0 | +0.0 | +0 | 0.5 | - |
| Chennai -> Singapore | mild | 43.9 | 22.6 | 0.0 | 0.0 | 8.53 | 4.01 | +73 | +2.1 | +8 | 2.7 | REROUTE in 2.7 s |
| Chennai -> Singapore | severe | 100.0 | 39.3 | 20.84 | 0.0 | 26.88 | 9.1 | +979 | +24.6 | +98 | 2.2 | REROUTE in 2.7 s |
| Mumbai -> Singapore | none | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | +0 | +0.0 | +0 | 0.8 | - |
| Mumbai -> Singapore | mild | 46.0 | 13.7 | 0.0 | 0.0 | 10.87 | 1.24 | +649 | +15.9 | +62 | 4.0 | ADVISE in 4.5 s |
| Mumbai -> Singapore | severe | 100.0 | 0.0 | 21.2 | 0.0 | 28.31 | 0.0 | +940 | +25.1 | +102 | 3.6 | REROUTE in 4.2 s |
| Mumbai -> Colombo | none | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | +0 | +0.0 | +0 | 0.3 | - |
| Mumbai -> Colombo | mild | 38.0 | 34.1 | 0.0 | 0.0 | 4.58 | 3.77 | -6 | +0.1 | +0 | 1.9 | ADVISE in 1.8 s |
| Mumbai -> Colombo | severe | 100.0 | 17.9 | 21.23 | 0.0 | 25.64 | 2.03 | +563 | +10.5 | +41 | 2.9 | REROUTE in 1.1 s |
| Singapore -> Colombo | none | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | +0 | +0.0 | +0 | 0.4 | - |
| Singapore -> Colombo | mild | 43.4 | 15.2 | 0.0 | 0.0 | 7.73 | 0.89 | +512 | +16.6 | +65 | 2.5 | ADVISE in 1.8 s |
| Singapore -> Colombo | severe | 100.0 | 15.8 | 21.23 | 0.0 | 26.23 | 0.86 | +629 | +14.9 | +60 | 2.3 | REROUTE in 1.6 s |
