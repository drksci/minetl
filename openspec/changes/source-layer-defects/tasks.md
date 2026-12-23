# Tasks

Found by the audit of 2026-12-24. Each task lands with its test. `Backoff` and `Limits`
are in `src/minetl/connectors/ports.py` since `source-coverage`, and the tasks name the files as they are now.

## 1. Settings and counts that say something untrue

- [ ] 1.1 The run row carries the requests and retries of the attempt, a failed one included. Files: `src/minetl/runner/fill.py`, `src/minetl/landing/transport.py`, `tests/minetl/rebuild/test_fill.py`. Verify: a new test in `test_fill.py` lands a source whose second request answers 503 once, and the row counts that retry and every request the fake publisher saw.
- [ ] 1.2 Delete `Backoff.pause_s`, `Limits.requests_per_host`, `page_rows`, `cpu_workers` and the two constants (design, decision 1). Files: `src/minetl/connectors/ports.py`, `src/minetl/landing/transport.py`, `tests/minetl/rebuild/test_landing.py` (its assertion on two of these fields goes, because the design changed). Verify: a test loads an entry with each deleted key and is refused by its name; a search of `src` finds none of them.
- [ ] 1.3 `backoff.attempts` is the number of requests, for a page as for any other (design, decision 4). Files: `src/minetl/connectors/ports.py`, `src/minetl/services/http.py`, `tests/minetl/rebuild/test_landing.py`, `tests/minetl/test_minetl_http.py`. Verify: against a host that always answers 503, `attempts: 1` sends one request and `attempts: 3` three, and a call that asks for fewer retries keeps its own number.
- [ ] 1.4 `check` and `land --units` pass the entry's `limits` to the adapter. Files: `src/minetl/runner/__main__.py`, `tests/minetl/rebuild/test_cycle.py`. Verify: an entry with a scratch cap of a few bytes fails as `resource` in `check`, `land` and `run` alike.

## 2. A host's pause

- [ ] 2.1 The pause of `fetch.yaml` holds between any two requests to a host in one run (design, decision 2). Files: `src/minetl/services/http.py`, `src/minetl/runner/{fill,__main__}.py`, `tests/minetl/test_minetl_http.py`, `tests/minetl/rebuild/test_fill.py`. Verify: with a fake clock, two clients that share a `Pace` wait the host's own interval from a `FetchConfig`, and `fill` over two sources of one host waits between the last request of one and the first of the next.

## 3. Behaviour no test holds

- [ ] 3.1 Two units with identical bytes are one stored body. File: `tests/minetl/rebuild/test_landing.py`. Verify: a small body and one of 8 MB or more, each served twice, are each stored once, and both records read back.
- [ ] 3.2 A table source refused at every step, through `fill`. Files: `tests/minetl/rebuild/test_fill.py`, `test_cycle.py`. Verify: with a client and a browser that both refuse, the row is `failed` and `refused`, no snapshot is written, the earlier tables stay, and the cycle does not ask the source again in that run.
- [ ] 3.3 The contract suite's growth check runs for every paged kind, not only `arcgis`. Files: `tests/minetl/rebuild/test_adapter_kinds.py`, `test_adapter_*.py`. Verify: each paged kind gives `make_grown`; one that cannot is listed with its reason.
- [ ] 3.4 A producer that imports CocoIndex fails the architecture test. File: `tests/minetl/test_minetl_architecture.py`. Verify: a planted import in a module of `producers` is found; only `engine` may import it.
- [ ] 3.5 The staging file of a table is gone when what it was made from has left. File: `tests/minetl/rebuild/test_run.py`. Verify: a source with two tables loses one, `run` is repeated, and the staging folder and the published tables have no file of it.
- [ ] 3.6 The cases of RFC 8785 (its key order by UTF-16 units, its strings, and the number samples of its appendix B) and a vector for each type `plain` takes. Files: `src/minetl/contracts/vectors/keys.json`, `tests/minetl/rebuild/test_contracts.py`; `contracts/keys.py` only if a case shows it wrong. Verify: every vector runs, and the coverage test names `plain` when its vector is taken out.

## 4. Documents and catalogue

- [ ] 4.1 `docs/minetl/rebuild/NAMING.md`: take out the rows of things with no function (`views/<facet>.sql`, `blob/<source>/part-<n>.parquet` and the blob row, leases), and say in section 8 that the vectors are four files, not one for each function. Verify: every path in section 2 has a function in `contracts/paths.py` or a constant.
- [x] 4.2 The mark of four entries follows from its probe note. `source-coverage` settled three: `gb_bgs_ogc_services` (4f7a0e4f), `za_sanbi_active_abandoned_mines` (d5e215a6) and `us_co_dnr_gis` (`no dataset`). `mx_sgm_geoinfomex` stays `blocked`: its page answers, and the host its datasets are on, datos.gob.mx, answered 403 to both clients on 2026-12-24, as its note says; `us_tn_dep` likewise (tdeconline.tn.gov, 2026-12-23). Verify: `test_catalogue_reasons.py`, whose rule for `blocked` needs a refusal to each client on one day.

## 5. What the audit of source-coverage found in the reader

- [ ] 5.1 A source that gives no change marker can pass `check`, which says so. Files: `src/minetl/landing/check.py`, `src/minetl/harness/adapter_contract.py`. Verify: a WFS that states no count is `ok`; one whose marker request fails is not.
- [ ] 5.2 A fault of an entry's own text, an unsupported storage mode first, is a verdict of class `invalid`. Files: `src/minetl/runner/{catalogue,__main__}.py`. Verify: through `Catalogue` and through `check`.
- [ ] 5.3 A sample of a `ckan` source costs its marker and its pages, not the listing. File: `src/minetl/connectors/{ckan,drive}.py`. Verify: the requests a fake portal counts.
- [ ] 5.4 `check`, `check --record`, `land` and `discover` read and write the record of failing hosts that `run` keeps. Files: `src/minetl/runner/__main__.py`. Verify: a host that failed in one command is not asked by the next.
- [ ] 5.5 `never` and `reference` through `run`. File: `tests/minetl/rebuild/test_storage_modes.py`. Verify: one test of each.
- [ ] 5.6 `stac` stays on its host, as `ogc_api` does, unless the entry lists another. Verify: a child on another host is refused by name.
- [ ] 5.7 A unit is hashable for every kind, and each kind has a version of its reader, which `cocoindex-sources` needs for its memo key. Verify: a test over the registry.

## 6. What it found in the proof

- [ ] 6.1 A pin is compared by every row of every body it holds. File: `src/minetl/landing/pins.py`, `tests/pins/*/pin.json` (recomputed from the same answers). Verify: a changed value in a last row fails and names the table.
- [ ] 6.2 Replay blocks the socket too. Verify: code that opens a connection of its own fails the replay.
- [ ] 6.3 One adapter builder, one table from kind to fake server, one test that stored bodies decode to what the connector decodes. Files: `tests/minetl/rebuild/{serving,test_adapter_*}.py`.
- [x] 6.4 The hashes of the live pipeline's entries are held. File: `tests/minetl/rebuild/{test_live_entries.py,live_entries.json}`. Verify: the hashes were taken from `main` before `source-coverage`, and a changed key fails and names the source.
- [x] 6.5 An entry says the day it was read, or that it never was. File: `tests/minetl/rebuild/test_catalogue_reasons.py`, `catalog/sources/*.yaml`, from the run history and the checks already made: no request.

## 7. One place for each thing

- [ ] 7.1 `runner/discover.py` finds a walker by what the kind declares, and no exception is listed for it. Verify: `test_named_values.py`.
- [ ] 7.2 `test_named_values.py` reads `connectors`. Verify: a planted bare string there fails.
- [ ] 7.3 What connectors repeat is in one place: an XML tag's local name, a box and a GeoJSON geometry as WKB, canonical JSON, whether a body is HTML, the traits of `wms` and `wmts`, the error of a cut-short JSON body, the failure words of `discover`. Verify: the duplicate check.
- [ ] 7.4 What only the frozen pipeline uses is a row of "Held, and waiting" in OPERATING.md with the test that holds it: the capture code, `tile_list`, the XML `attributes`. What nothing uses is deleted.
- [ ] 7.5 `catalog_connector` has no `has_contract_test`; `docs.json` has the storage modes. Verify: `test_source_state.py`.
- [ ] 7.6 `ckan` and `ckan_files` have a pin of a real publisher once 5.3 is in, or the reason they cannot. Verify: `test_adapter_kinds.py`.
