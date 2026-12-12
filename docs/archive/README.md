# Validation archive

Each `validation_<UTC timestamp>/` folder holds the outputs of an **earlier** run of
`Backend/scripts/validate_scenarios.py`, moved here automatically before the next run overwrote them.
They are historical records: their results, text and evidence are kept exactly as generated. The current
results are in [`../VALIDATION_REPORT.md`](../VALIDATION_REPORT.md).

| Run | Contents |
|---|---|
| `validation_20261011T175136/` | report and results of the 2026-10-11 validation (pre-2.3.0) |
| `validation_20261207T010548/` | partial run (E0, E2, E4, E8) of 2026-12-07 01:05 UTC |
| `validation_20261207T012553/` | full run of 2026-12-07 01:25 UTC |

## Restored graphs (2026-12-11)

The validation suite archives reports, results and CSV evidence, but not the graph images. Later runs
overwrote `docs/evidence/graphs/`, so the archived `VALIDATION_REPORT.md` files of the two 2026-12-07 runs
pointed at graphs that no longer existed (11 broken image links).

The graphs in `validation_20261207T010548/evidence/graphs/` and `validation_20261207T012553/evidence/graphs/`
were **extracted, unmodified, from the `VALIDATION_REPORT.pdf` of the same run**. Each PDF embeds exactly
one losslessly compressed (FlateDecode) raster image per graph reference, in document order, with the
original pixel dimensions. The Markdown reports themselves were not edited: their existing relative links
(`evidence/graphs/*.png`) now resolve to these files.
