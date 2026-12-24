# Tasks

## 1. The check

- [x] 1.1 Failing tests first, in `test_short_fetch.py`, for `arcgis`, `ogc_api`, `ckan` and `wfs`: a fetch short of the count keeps the last snapshot, a table that shrank is whole, a lower count is no fault, no number and no ids mean no check, a sample is not compared, and every kind with a count says how many records a page holds. In `test_fill.py`: the run's row gives both numbers and the table stays
- [x] 1.2 One check in `landing/land.py` on `Kind.total` and the new `Kind.records`; the one in `wfs` is removed
- [x] 1.3 The next try after a short fetch asks for every page again. A page that gave nothing leaves no body to miss, so clearing the bodies was not enough: the driver forgets the fetch

## 2. Look back

- [x] 2.1 Every stored table with a stored count against its rows, offline: 305 compared, one short, `ca_on_aggregate_inactive` (1,281 of 2,802). 5 staged sources have no count, and 34 are of a kind without one
- [x] 2.2 The published tables, read without an account: 281 compared, the same one short. Nothing changed there
- [x] 2.3 Its cause: the server leaves 1,521 rows out of any answer with geometry, and gives them without it

## 3. Entries

- [x] 3.1 `eu_egdi_mines`: GML once, then half pages to the feature; `down`
- [x] 3.2 `us_ky_eec_mine_permits`: one row's geometry, in two formats; `down`
- [x] 3.3 `OPERATING.md`: the row of M8, the breakage seen, and moving the installed code
