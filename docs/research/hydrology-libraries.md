# Hydrology libraries (read 2026-12-13)

Versions and dates from PyPI; the GitHub API was not reachable, so last-commit dates and
most star counts were not checked.

| Library | Licence | Latest release | Verdict |
|---|---|---|---|
| pyflwdir (Deltares) | MIT | 0.6.0, 2026-11-10 | **use**: flow direction, accumulation, basins; numba only |
| xarray-spatial | MIT | 0.10.20, 2026-10-27 | fallback; hydrology coverage not verified |
| pysheds | GPL-3.0 | 0.5, 2025-08-14 | reject: licence |
| richdem | GPLv3 | 0.3.4, 2018-07-13 | reject: stale, licence |
| whitebox / whitebox-workflows | MIT wrapper; binary and Pro tier terms not read | 2.3.6 / 2.0.6 | avoid for now |
| HydroMT, RavenPy, Wflow, LISFLOOD | various | | too heavy for this job |
| hydrogr (GR4J, GR5J, GR6J port of airGR) | not stated on PyPI | 1.2.2, 2025-10-18 | candidate only after a licence and quality check |
| superflexpy | LGPL | 1.3.3, 2026-07-03 | usable unmodified; not needed first |
| spotpy | MIT | 1.6.7, 2026-02-16 | **use** if calibrating |
| HydroErr | MIT | 2.1.0, 2026-12-03 | **use** for scoring |
| hydroeval | GPLv3 | 0.1.0, 2021-04-22 | reject |
| pyet | MIT | 1.5.0, 2026-05-26 | only if evaporation beyond SILO's is needed |
| awra_cms (Bureau model code) | custom AWRAMS licence | | do not depend on |
| AWRA-L gridded outputs | CC BY per the collection record (not opened) | daily, 5 km | cross-check; access and latency unconfirmed; no daily forecast found |
| Bureau 7-day streamflow forecasts | terms not confirmed; no documented API | | larger gauged rivers only |
| GloFAS via Open-Meteo flood API | non-commercial free tier | live call returned 200 and zero flow | not useful for small ephemeral catchments (judgement) |
