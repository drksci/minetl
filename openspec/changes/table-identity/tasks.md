# Tasks: table-identity

Tests are in `tests/minetl/rebuild/test_table_identity.py` unless named. A box is ticked when its check passed on the iMac.
Each test is seen to fail on the code before it.

## 1. Names and hashes

- [x] 1.1 The names of design section 1, and the docstring of `unit_id` (C14). Verify: `test_named_values.py`, `test_contracts.py`
- [x] 1.2 The row hash of filled cells, in slices, as the last column; the content hash from it. Verify: an empty column and a new
  `geometry_error` leave the other rows' hashes; the slices give the bytes of the whole; a publisher's column of that name is refused

## 2. What a table says

- [x] 2.1 `crs`, `described`, `about`; the refusal for ArcGIS and WFS. Verify: a page in another CRS keeps the last table;
  `test_connector_contract.py` and `test_live_entries.py` unchanged
- [x] 2.2 `minetl.crs` and `geo`. Verify: DuckDB gives the geometry with its CRS; a table with a CRS a row, and one with none known
- [x] 2.3 ISO WKB. Verify: a 3D shape has the same coordinates; a 2D one the same bytes
- [x] 2.4 The key: stated, found, none. Verify: a stated key that repeats; a small table; a made-up GeoServer id
- [x] 2.5 The publisher's label, description and codes for ArcGIS. Verify: read back from a file and from a merged one
- [x] 2.6 The order served. Verify: a CSV by `file_row_number`; an Access table is
  written in the order of `mdb-export`, with no sort (`connectors/access.py`, read, not tested)

## 3. Once, and not again

- [x] 3.1 `is_same_table` in `compact` and `publish`. Verify: a new fetch with the same rows uploads nothing; a changed key, CRS or label
  uploads that table once; another PROJ text uploads nothing
- [x] 3.2 Statements and the column hold read the publisher's columns only. Verify: `test_run.py`, `test_cycle.py`, `test_mappings.py`
- [x] 3.3 Runs over the recorded layer with a publisher that is a folder. Verify: a second run, and a new fetch of the same rows,
  upload no table (`test_cycle.py`, `test_table_identity.py`)

## 4. Said

- [x] 4.1 The card: CRS, key and how it is known, labels; our columns apart from the publisher's. Verify: `test_cards.py`
- [x] 4.2 The guide (`data.md`, `connectors.md`, `glossary.md`), NAMING.md sections 3 and 4, OPERATING.md. Verify: `test_guide.py`
- [ ] 4.3 `openspec validate --all --strict`, ruff and pyright on the files changed
