# Design: table-identity

Figures are of the real store, read only, 2026-12-28: 369 sources, 522 tables, 592 files, 19,761,721 rows, 2.02 GB.

## 1. Names

```python
# contracts/metadata.py: keys of a table file's footer
META_CRS = "minetl.crs"            # "EPSG:4283"; absent: no geometry, or no one CRS is known
META_GEO = "geo"                   # GeoParquet 1.1, written from META_CRS
META_KEY = "minetl.key_column"     # absent when META_KEY_FROM is `none`
META_KEY_FROM = "minetl.key_from"
# contracts/states.py
class KeyFrom(Named): STATED = "stated"; FOUND = "found"; NONE = "none"
# contracts/columns.py
SOURCE_ROW_HASH = "minetl_row_hash"
# connectors/ports.py, since a connector names nothing of `contracts`
FIELD_ALIAS, FIELD_DESCRIPTION, FIELD_CODES = "alias", "description", "codes"   # Arrow field metadata
# contracts/records.py
@dataclass(frozen=True)
class About:                       # what a connector can say of one table
    geometry: str | None = None        # the column
    may_have_key: bool = True          # False: a part of a collection's table
    crs: str | None = None
    key_column: str | None = None
    fields: Mapping[str, Mapping[str, str]] = {}
```

## 2. Who says it

```python
class Kind:
    def key_column(self, table, parsed, bodies) -> str | None        # exists; the rebuild now asks it
    def crs(self, table, bodies) -> str | None                        # the entry's, else the protocol's; refuses another
    def described(self, table, bodies) -> Mapping[str, Mapping[str, str]]: return {}

class ConnectorAdapter:
    def about(self, tables, bodies) -> Mapping[str, About]           # and the same on CollectionAdapter
```

`parse` stays as it is, because the frozen pipeline calls it (D172). `identified(decode_tables(parsed), about)` puts the
answers in the footer; the engine adds the row hash where it already computes it. `DECODE.version` becomes 2.

## 3. CRS

The answer's own, else the entry's, else the one the protocol fixes (`Traits.standard_crs`: OGC API, STAC, WMS, WMTS,
OpenStreetMap). The entry's and the answer's are compared with pyproj, axis order ignored; a difference is
`ChangedShapeError`, so the last table stays. GeoPackage, GML, GeoJSON, KML, shapefile, geodatabase and GeoParquet are
compared in `parse` today. New: ArcGIS (`spatialReference` of the first page that has one) and WFS GeoJSON (`crs`).

Measured on one stored page of each of 265 ArcGIS sources: 249 state the entry's CRS, 16 state none, **none states
another**, so the refusal stops nothing today. 33 tables with geometry have no `crs` in their entry: 23 OGC API, 5 CKAN,
3 WMTS, 1 STAC, 1 ArcGIS. Where a row states its own (CKAN's `crs`, the service row of `arcgis_image`), the file says none.

`geo` holds the CRS as PROJJSON, `"crs": null` when unknown, `geometry_types: []` (the standard's "not said"). Tried: DuckDB
2.0.1 then gives the column as `GEOMETRY` with its CRS, with no extension loaded. It gives BLOB today: said in the guide.

**WKB (C7).** GeoParquet asks for ISO WKB. shapely 2.2 writes 3D shapes in the extended form by default. `decode_tables`
(`identified`) rewrites those values alone (told by the flag bits of the type) with `shapely.to_wkb(flavor="iso")`: same coordinates.

**After the review of 2026-12-28.** WFS GeoJSON of which no page has a `crs` is WGS 84, as the format has it: of the 33 stored WFS sources that
serve GeoJSON, 7 state none; three have EPSG:4326 in their entry, and four (`de_bb_*`) had EPSG:25833 over degrees, now corrected.
`connectors.ports.require_shapes_in` refuses any table whose shapes cannot lie in its CRS. Over the 592 stored files it
refuses none. A raster table (`cog_grid_files`, `arcgis_image_windows`) says no CRS: each row has its image's own.

**Whose a column is.** The reader marks each column it adds (`core.arrow.added`: `minetl.added` on the Arrow field). A name does
not tell: `au_qld_mineopenings` has a `feature_id` of its own. The frozen pipeline's `decode` takes the marks off.

## 4. Key

- **stated**: what `Kind.key_column` names (an ArcGIS object id, a feature id, CKAN's `urn`; new: STAC's `id`), if every
  row has a value and none repeats. One that fails this gives `none`: a table whose stated id repeats has no key to look for.
- **found**: else, in a table of 20 rows or more in one file, the first of the publisher's columns, whole numbers or text, that is
  filled and distinct on every row. A text column counts only when every value is one word of at most 64 characters, and
  not when all are numbers and one has a decimal part, or all are dates. That leaves out names, descriptions, addresses and
  measures. It is looked for afresh at each decode: when the column stops qualifying, the next that does is named, or none.
- **none**: else. The row hash then stands in.

| | Tables | Rows |
|---|---|---|
| stated | 359 | 3,696,307 |
| found | 110 | 2,044,878 |
| none, 20 rows or more | 32 | 14,020,422 (GeoNames alone 13,485,779) |
| under 20 rows, not stated | 21 | 114 |

Counted before the rule on texts: about 5 of the 110 did not read as ids (`description`, `ObName`, `url`), and the rule leaves
them out. Neither word promises the publisher's own
number: of the 26 mapped tables with one key column, a person's key is distinct on every row in 25, and it is the first such
column in 17. An ArcGIS object id is stated, and `site_no` is what a person chose. So Unify's `record` still decides, and starts from here.

**Ids made up at each request.** Two WFS tables (`ca_bc_mineral_tenures`, `ar_segemar_sigam`, 44,627 rows) have ids of the
form GeoServer writes for a layer with no key (`fid-<hex>_<hex>`). They are published as served and not called stated.
That they change each time is **unconfirmed**: one fetch is stored. If so, their row hashes and files change at each fetch.
The next ordinary fetch settles it; leaving such an id out of the hash would then be a small change of its own.

## 5. Row hash

`contracts.row_hash` of the row's **filled** cells: a column that is all empty, or that a reader adds only when a row needs it
(`geometry_error`), then changes no other row's hash. Facets keep their rule; the function and its vectors do not change.
It covers the publisher's columns and the reader's, not itself. Hex text, as every hash here: 36.5 bytes a row stored, against
33.2 as bytes. A table's content hash is made from this column, its names and types, so it can be checked from the file.
Two equal rows have one hash: it names what a row says, not which row it is.

It is worked out 100,000 rows at a time. The bytes are the same and the lists of a 13-million-row table are not held at once.

## 6. Not here: types that drift (C8, asked as 5)

A type is guessed only for WFS, OGC API, GeoJSON, GML, KML and XML. A hold here would keep a publisher's new data from
being published until a person came, for a change that is itself what was served. The column hold already does it for every
column a mapping reads, by name and type; Unify's rows remember their column's profile, type included, and make a change a
gap. So it goes there. What this layer gives is a row hash that an empty column does not move.

## 7. The order of rows

File formats and databases keep the order served. ArcGIS, WFS, OGC API and GML sort by the service's id, so that pages
that came in another order give one table; none of them cuts a text across rows. `file_row_number` (tried, DuckDB 2.0.1) is the
order. The Access tables that Unify's `Text` query needs are of the first sort.

## 8. When a table is the same

```python
def is_same_table(a: pa.Schema, b: pa.Schema) -> bool:      # store/tables.py
    """Columns, types and what the footers say, but for which fetch it came from (input, fetched_at, snapshot, tables) and
    `geo`, which is `minetl.crs` again in words that change with PROJ's version."""
```

Both `compact` (the store) and `publish` (the Hub, whose footer it reads by range already) use it in place of the content
hash alone. It covers columns, types, content hash, CRS, key, the publisher's words and the decoder's version.

Readers of a stored table that must see the publisher's columns only (statements, the column hold) leave
`SOURCE_ROW_HASH` out at the one place each reads. Facets are built again once, since their inputs' hashes change.

## 9. What is rebuilt

| | Once | After |
|---|---|---|
| decoded | all 369 sources, from 7.5 GB of stored bodies, no request to a publisher | only what changed |
| time | about 2 hours, **an estimate**: 14 sources, 244,411 rows, took 141 s (read 63, parse 68, hash 10); GeoNames apart | seconds |
| uploaded | 592 files, about 2.75 GB (2.02 and 0.72 of hashes), at least 6 commits; 369 cards; the facets, 0.29 GB | 0 files when nothing changed |

An ordinary `run` does it. It is not part of the build, and is started by the lead.

## 10. Verified, and not

Verified on the iMac: pyarrow 26.0.1 keeps field metadata through Parquet; DuckDB 2.0.1 as above; pyproj's PROJJSON;
the figures above. The found-key rule over the stored tables (2026-12-28): `description`, `ObName` and `url` are
no longer named, and `geonameid` is, for GeoNames. The hash of a made-up table of 14 million rows and three columns: 1.83 GB at the
peak, of which 0.98 GB is the table. **Unconfirmed:** that the Hugging Face viewer shows a file with a `geo` footer as before (a test on a
private dataset would settle it, and it needs a yes); memory for GeoNames, whose last run peaked at 6.2 GB.

## 11. Alternatives not taken

- Row hashes in a file beside the table: two files to keep in step, and Unify asks for a column.
- `minetl.crs` alone: every reader would need our word for it. `geo` alone: it changes with PROJ and is long to read in SQL.
- DuckDB's `hash()` or CocoIndex's fingerprint: neither promises to be stable from one version to the next.
- Column descriptions as JSON in the footer: Arrow has a place for them. DuckDB cannot read it; pyarrow, which reads the footers, can.
