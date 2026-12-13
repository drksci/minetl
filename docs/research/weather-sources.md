# Weather sources for the water forecast (read 2026-12-13)

Read by a research agent from the providers' pages; Bureau of Meteorology pages returned
403 from here and are from search snippets only.

- **Open-Meteo**: data CC BY 4.0 ("API data is offered under the Attribution 4.0
  International license"). "The free API is for non-commercial use": 600 calls a minute,
  5,000 an hour, 10,000 a day, 300,000 a month, by IP and application. Commercial
  includes sites or apps with subscriptions or advertising and commercial products.
  Paid tiers exist (1M, 5M, 50M+ calls a month); prices not on the page read. Attribution:
  a link, e.g. "Weather data by Open-Meteo.com". Multiple coordinates may be comma
  separated; no maximum stated, no grid or bounding-box mode found. Server is open source
  (AGPLv3) and self-hostable. Archive: ERA5 from 1940 (0.25°), ERA5-Land from 1950 (0.1°),
  five days behind. Bureau ACCESS models are flagged "no updates since 2025-06-26".
  Live test at -16.1, 144.8: forecast endpoint 200 with seven daily values; archive
  endpoint 429 "Daily API request limit exceeded" (limit is per IP; this environment
  shares one), so the archive was not exercised.
- **SILO**: CC BY 4.0, © State of Queensland. Gridded daily rain as one NetCDF per year
  (about 410 MB) on public storage,
  `…/silo-open-data/Official/annual/daily_rain/<year>.daily_rain.nc`, "1889 to yesterday";
  point API (`DataDrillDataset.php`) takes an email address as username. No rate limit
  stated. Latency to be checked by reading the latest day.
- **Bureau of Meteorology**: its copyright page says it does not allow automated
  extraction from its site; free FTP products are "not for commercial use" and not for
  supply to others; data licence agreements exist and were not read. Licences for AGCD
  and forecast grids on NCI were not found. Water Data Online (gauges, SOS) answered 200.
- **Others, not verified this session**: ECMWF open data (CC BY 4.0, 0.25°); GPM IMERG
  (NASA, login needed); MSWEP (non-commercial terms).
