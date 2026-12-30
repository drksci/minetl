# Tasks

- [x] 1.1 `blob` and `blob_origin` of the files found through a listing, from the stored snapshots. Check: one file under two listings is one `blob` and two origins; an unfetched file has no SHA-256; a second run writes nothing.
- [x] 1.2 Count, for each kind, the stored answers that describe columns; the counts go in the pull request. Then `described` for those kinds. Check: read back from a file; a source whose answers say nothing has no field metadata.
  Counted by the reviewer, sources that describe columns of those with a snapshot: arcgis 182 of 265; arcgis_image 3 of 3
  (none has a catalogue, so nothing lands); file as a geodatabase 2 of 3, shapefile 1 of 1, csv in a zip 1 of 4,
  geopackage 0 of 4, mdb 0 of 1, kml 0 of 1. Not scanned: wfs, ckan, ogc_api, wmts, stac, kml_links, and files as plain
  csv, geojson, xml, sparql or osm.
- [x] 1.3 The order of an Access table. Check: the rows are in the order of `mdb-export`.
- [x] 1.4 `catalog/key_spaces.yaml` and its loader. Check: every key space a mapping names has one line and one own source; adding one adds a line at the end.
- [x] 1.5 The documents. Check: `openspec validate --all --strict`.
