# Tasks

## 1. Contracts

- [x] 1.1 Create `src/minetl/contracts/` with `types.py` (enums, dataclasses), `paths.py`, `keys.py`, `errors.py`. Verify: `pyright` strict passes on the package.
- [x] 1.2 Implement `jcs`, `sha256_hex`, `base32`; include the RFC 8785 appendix cases as vectors. Verify: vector test passes.
- [x] 1.3 Removed by the owner's ruling, 2026-12-24: the source layer has no record schemas beyond the catalogue entry and its options, which each connector's `Options` model already checks. `manifest` and `docs` keep theirs.
  Not met, checked 2026-12-24: `contracts/schemas/` holds `manifest` and `docs` only, and no task of S2 names the others.
- [x] 1.4 Write `contracts/vectors/*.json` for every function of `paths.py` and `keys.py` and a test that runs them all. Verify: `pytest tests/minetl/rebuild/test_contracts.py` passes in under 2 s.
- [x] 1.5 Add the test that fails on a dataset path literal outside `contracts`. Verify: it fails when a literal is planted, passes when removed.
- [x] 1.6 Update `docs/minetl/rebuild/NAMING.md` for anything the implementation had to decide. Verify: every table row in NAMING.md sections 1 and 2 has a vector.

## 2. Landing

- [x] 2.1 Define `Adapter`, `Raw`, `Http` in `landing/ports.py`; implement `LocalRaw`. Verify: a put interrupted before rename leaves no file under `raw/` and no snapshot (test kills between write and rename).
- [x] 2.2 Implement `ConnectorAdapter` over the existing `arcgis` connector. Verify: unit keys for the pinned layer are stable across two listings.
- [x] 2.3 (as built: the existing client's retry and pacing, set by `Backoff`; no new library) Wrap `services/http` with `stamina` retry and a per-host `aiolimiter`. Verify: a fake transport returning 503 twice then 200 yields one landed unit; two hosts are limited independently.
- [x] 2.4 Implement `land` with a unit budget, snapshot written after the last put. Verify: a failure on unit 5 of 8 leaves 4 landed units and the previous snapshot current.

## 3. Producers and engine

- [x] 3.1 Spike: call the mapping interpreter of `sources/harmonise.py` on one decoded table as a function. Verify: rows returned without touching disk. If it cannot be done with a thin wrapper, stop and report.
- [x] 3.2 Implement the producer registry, `decode_unit` and `map_site`. Verify: unit test on one pinned unit.
- [x] 3.3 Implement `engine/app.py` (`partition_main`, `step`), row stamping, reuse of published rows by input hash, and the call counter. Verify: second `app.update()` reports zero producer calls; with engine state deleted, a `cpu` test producer is still not called.
- [x] 3.5 Verify reconciliation of staging: remove one unit from the snapshot, run, and confirm its staging file is gone.

## 4. Run, compaction and CLI

- [x] 4.1 (as built: a copy; see design, As built) Implement `runner/compact.py`. Verify: output sorted by `(h3_fine, id)`; file metadata carries licence and source id.
- [x] 4.2 Add `minetl add <source>` and `minetl run --pin`. Verify: the success-criteria commands of the proposal.
- [x] 4.3 (a second run writes no file) Test byte stability of compaction across two runs. Verify: identical SHA-256, or record the finding and switch the criterion to row hashes.

## 5. Harness and pin

- [x] 5.1 Run `minetl add au_qld_minocc --units 8` on the iMac and commit the pin with `expect/`. Verify: pin is under 5 MB; prints counts only.
- [x] 5.2 Implement `harness.replay` and `harness.expect` as a pytest plugin with a `NoNetwork` transport. Verify: replay passes in under 10 s and fails if any request is attempted.
- [x] 5.3 Write `test_side_by_side.py`. Verify: zero differing rows on shared columns.

## 6. Documentation and close

- [x] 6.1 Update `docs/minetl/PLATFORM.md` package table and `tests/minetl/test_minetl_architecture.py` ranks after the lead records the decision. Verify: architecture test passes.
- [x] 6.2 Update `docs/minetl/rebuild/README.md` status and this change's spec deltas for anything that differed. Verify: `openspec validate --all --strict` passes.
**Sprint 1** (`docs/minetl/rebuild/SPRINTS.md`, task 1.7): 6.3 is ticked from the full run recorded in #271, then this change is archived.

- [x] 6.3 (once, at the end of the sprint: D173's testing rule) Run `uv run pytest -q` once and write the result in the pull request.
  Run on the iMac on `ff98dc17`, 2026-12-24: 1000 passed, 2 skipped, 1 expected failure, 261 s. Then `-m slow`: 4 passed,
  2 skipped, 1 expected failure (fetching memory, S2 task 2.2), 61 s.

## 7. Sources that cannot work yet (owner, 2026-12-24: by options and the common adapters, never code for one source)

A fix is a catalogue entry, an option of a kind, or a change to a common adapter that holds for every source of that
kind. Each has a test on a recorded body through the adapter contract suite. No module, branch or special case names
a source.

- [x] 7.1 `wfs`: a last page that is an empty collection with no `features` list ends the paging. Verify: a recorded two-page body ends cleanly; `check` reads to the end of a short source, not one record. (test_an_empty_last_page_with_no_features_list_ends_the_paging, test_check_reads_a_short_source_to_its_end)
  Live, 2026-12-24: `check de_bb_mining_rights` is ok; its second page is such a collection.
- [x] 7.2 `wfs`: the output format is the one the server's capabilities list for JSON, or the entry's `output_format` option. Verify: a recorded capabilities body that lists only `application/json; subtype=geojson` is read. (test_the_json_format_the_capabilities_list_is_asked_for_and_read)
  Live, 2026-12-24: `check fr_brgm_mines` was served GeoJSON in the listed format; it still fails, because its features
  carry no id and the reader requires one. That is not a task here.
- [x] 7.3 `arcgis`: a field of a type the reader cannot hold (raster) is left out and named in the snapshot; the other columns are kept as served. Verify: a recorded layer with such a field gives its table. (test_arcgis_leaves_out_a_field_it_cannot_hold_and_the_snapshot_names_it)
- [x] 7.4 Every table kind: a publisher's column whose name is one we add is kept under the publisher's name, and ours moves. Verify: a recorded body with `feature_id` and `geometry_wkb` columns loses neither. (test_table_columns.py: test_*_keeps_*)
- [x] 7.5 `file` (CSV): the field size limit is the body's size. Verify: a recorded row with a 200,000 character field is read. (test_a_csv_field_longer_than_the_readers_default_is_read)
- [ ] 7.6 Catalogue: `no_ngu_m4eu_wfs` names its `type_name`; `nz_gns_germ` points at its layer or is marked as having no dataset.
  2026-12-24: `nz_gns_germ` is marked. `no_ngu_m4eu_wfs` names the INSPIRE schema's type, but the service answered 503,
  so neither the type nor the format is confirmed: open until one `check` of it passes.
- [x] 7.7 Catalogue: the entries of kinds `zip`, `csv`, `kml` and `csv_zip` become kind `file` with a `format` where that reader already reads them. Verify: `check` on each; one that does not pass stays as it is, with the reason.
  2026-12-24, 12 entries: `ca_ab_mineral_occurrences` passes and is now `file`. `us_usgs_mrds` (timed out) and the two
  `ca_on` KML files (certificate not verified) were tried as `file` and do not pass. The other eight name no file the reader
  reads. Each entry's note says which.
- [x] 7.8 Unreadable units are quarantined, as the landing spec requires. Verify: a body that cannot be parsed is recorded `quarantined` and the last readable body stays current. (test_a_malformed_page_is_quarantined_and_the_previous_body_stays_current)
- [x] 7.9 The rebuild's client has the browser step of the access ladder (D83), which the current pipeline has and the rebuild left out: `runner/__main__.py` builds its `Client` with no `browser`, so a source the plain request is refused on is never tried in a headless browser. Wire `services/browser.py` in as the current pipeline does. Verify: a fake that refuses the plain request and serves the browser is fetched, and the snapshot records which step answered. (test_browser_step.py: test_a_refused_source_is_landed_by_the_browser_and_the_snapshot_says_so)
- [x] 7.10 One browser session for each host in a run, not one for each request: the site's check runs once and its cookies serve every later download from that host, through the same browser session. No cookie is copied into another client, written to the store, logged or kept after the run. Verify: a fake host that sets a cookie on the first answer is asked for its check once across ten downloads. (test_browser_step.py: test_one_session_runs_a_hosts_check_once_and_keeps_its_cookie; skipped without node, playwright-core and Chrome)
- [x] 7.11 `probe` (our client beside a headless browser, with the control) is run once on each source that is refused or marked blocked, and the result is written to its catalogue entry. One the browser passes becomes fetchable by 7.9; one both are refused on stays blocked (D175).
  2026-12-24, one pass of `probe --compare`, control passed, 13 sources on 13 hosts: nine refused to both (gb_bgs,
  za_sanbi, ca_nb, do_sgn, kg, lt, us_co_drms, us_mn, us_mi); bg and us_tn gave no answer; us_co_dnr_gis is 404 to both;
  mx_sgm answers both, but its address is a web page with no known dataset. None became fetchable. Each entry's note says.
- [x] 7.12 (owner, 2026-12-24) A source that cannot work stays in the catalogue and says so: `catalog_source` carries `state` and `state_reason` from the code `status` uses (S2 cards spec, "Every source says what state it is in"); `docs.json` and the source card show them. The entries' hand-written `status: planned` is left as it is: `apps/minetl/scripts/build_snapshot.py` reads it, and the current pipeline is frozen. The rebuild stops writing it into new entries and reads it nowhere. Verify: one test reads the states from `status` and from the built table on the fake layer and finds them equal; a failing and a blocked source appear with their reasons. Proved by `tests/minetl/rebuild/test_source_state.py::test_the_table_and_status_give_every_source_the_same_state`.
- [x] 7.13 `catalog_source` carries the measured health columns of the S2 cards spec ("A source's health is measured columns"), from the run history; the source card and `docs.json` show them. PLAN.md section 2 promised these on the cards and only `state` and the last fetch were built. Verify: a fake history with one failing and one clean source gives the columns the spec's scenarios state. Proved by `test_source_state.py::test_the_health_columns_say_what_the_history_holds` and `::test_attempts_alone_make_no_commit_and_a_changed_state_is_published_with_fresh_health`.
- [x] 7.14 `catalog_connector`, generated from the connector registry (S2 cards spec, "Connector kinds are described as data"). Verify: every registered kind has a row whose `options_schema` validates the options of each catalogue entry of that kind. Proved by `test_source_state.py::test_every_registered_kind_has_a_row_whose_schema_takes_each_entry_of_it` and `::test_a_new_kind_documents_itself`.
- [x] 7.15 Shared option names (S2 cards spec, "Options that mean the same are spelled the same"): one base model; `ckan` `rows` and any other spelling of a shared option become the shared name, in the connectors and in every catalogue entry, with no alias kept (D174). Verify: the catalogue loads; a test fails if two kinds declare the same meaning under two names. Not in this task: typed parameters from SQL (PLAN.md section 8) and a storage mode for each resource, which stay unbuilt and are listed in OPERATING.md for the owner. Done: `tests/minetl/rebuild/test_option_names.py` proves it. The `wfs` names (`sort_by`, `output_format`, `cql_filter`) are held for the cutover (OPERATING.md).
- [x] 7.16 (owner, 2026-12-24) No bare strings for values with a meaning, in the rebuild's packages (`runner`, `landing`, `engine`, `producers`, `store`, `harness`, `contracts`): 82 comparisons with a string literal were counted on 2026-12-24, among them run statuses (`held`, `ok`, `failed`, `landed`), the states of `status`, row kinds (`run`, `check`, `table`, `facet`), stages, parts, and error classes compared as text although `ErrorClass` exists. Each becomes a `StrEnum` or constant in `contracts`, used everywhere; published values do not change. Connector kinds compared by name in `runner` (`arcgis`, `ckan`, `ogc_api`, `file`) are replaced by a property the connector class declares, so `runner` names no kind. Verify: a fast test scans those packages' syntax trees and fails on a comparison, `match` case or keyword argument that uses a string literal where a declared enum or constant has that value; every published file is byte for byte as before.
  Done: `tests/minetl/rebuild/test_named_values.py` (the syntax trees, its own planted forms, the lists of the
  `docs.json` schema). Bytes: one scripted run of the fake publishers on the base and on this change, with the same
  clock and code version and one publisher at a time: 134 of 134 files of the store and both datasets identical.

