# Tasks

The wording is as it was when these tasks stood in `s1-first-table`: a number 7.x inside it is the old id, mapped in
`docs/minetl/rebuild/OPERATING.md`.

## 1. Sources that cannot work yet (owner, 2026-12-24: by options and the common adapters, never code for one source)

A fix is a catalogue entry, an option of a kind, or a change to a common adapter that holds for every source of that
kind. Each has a test on a recorded body through the adapter contract suite. No module, branch or special case names
a source.

- [x] 1.1 `wfs`: a last page that is an empty collection with no `features` list ends the paging. Verify: a recorded two-page body ends cleanly; `check` reads to the end of a short source, not one record. (test_an_empty_last_page_with_no_features_list_ends_the_paging, test_check_reads_a_short_source_to_its_end)
  Live, 2026-12-24: `check de_bb_mining_rights` is ok; its second page is such a collection.
- [x] 1.2 `wfs`: the output format is the one the server's capabilities list for JSON, or the entry's `output_format` option. Verify: a recorded capabilities body that lists only `application/json; subtype=geojson` is read. (test_the_json_format_the_capabilities_list_is_asked_for_and_read)
  Live, 2026-12-24: `check fr_brgm_mines` was served GeoJSON in the listed format; it still fails, because its features
  carry no id and the reader requires one. That is not a task here.
- [x] 1.3 `arcgis`: a field of a type the reader cannot hold (raster) is left out and named in the snapshot; the other columns are kept as served. Verify: a recorded layer with such a field gives its table. (test_arcgis_leaves_out_a_field_it_cannot_hold_and_the_snapshot_names_it)
- [x] 1.4 Every table kind: a publisher's column whose name is one we add is kept under the publisher's name, and ours moves. Verify: a recorded body with `feature_id` and `geometry_wkb` columns loses neither. (test_table_columns.py: test_*_keeps_*)
- [x] 1.5 `file` (CSV): the field size limit is the body's size. Verify: a recorded row with a 200,000 character field is read. (test_a_csv_field_longer_than_the_readers_default_is_read)
- [x] 1.6 Catalogue: `no_ngu_m4eu_wfs` names its `type_name`; `nz_gns_germ` points at its layer or is marked as having no dataset.
  2026-12-24: `nz_gns_germ` is marked. `no_ngu_m4eu_wfs` names the INSPIRE schema's type, but the service answered 503,
  so neither the type nor the format is confirmed: open until one `check` of it passes. 2026-12-24, one more `check`,
  09:25 AEST: 503 again; the entry is `down`. The requirements of this change are true and are in `openspec/specs/`
  since that day; the change is archived when this task is done.
  Closed 2026-12-24 (architect): `nz_gns_germ` has pointed at its layer, `gns:MINERAL.GERM_FEATURE_VIEW`, since it was read
  that day. `no_ngu_m4eu_wfs` answered 503 to a last `check` at 14:55 AEST and is `down` with that date, which is a
  finished state: its type is still not confirmed, and the entry's note says so.
- [x] 1.7 Catalogue: the entries of kinds `zip`, `csv`, `kml` and `csv_zip` become kind `file` with a `format` where that reader already reads them. Verify: `check` on each; one that does not pass stays as it is, with the reason.
  2026-12-24, 12 entries: `ca_ab_mineral_occurrences` passes and is now `file`. `us_usgs_mrds` (timed out) and the two
  `ca_on` KML files (certificate not verified) were tried as `file` and do not pass. The other eight name no file the reader
  reads. Each entry's note says which.
- [x] 1.8 Unreadable units are quarantined, as the landing spec requires. Verify: a body that cannot be parsed is recorded `quarantined` and the last readable body stays current. (test_a_malformed_page_is_quarantined_and_the_previous_body_stays_current)
