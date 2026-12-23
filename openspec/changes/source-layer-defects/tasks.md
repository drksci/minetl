# Tasks

Found by the audit of 2026-12-24. Each task lands with its test. "After source-coverage merges" means its files are being
changed there now: rebase, read what it made of them, then do the task.

## 1. Settings and counts that say something untrue

- [ ] 1.1 **After source-coverage merges.** The run row carries the requests and retries of the attempt, a failed one included. Files: `src/minetl/runner/fill.py`, `src/minetl/landing/transport.py`, `tests/minetl/rebuild/test_fill.py`. Verify: a new test in `test_fill.py` lands a source whose second request answers 503 once, and the row counts that retry and every request the fake publisher saw.
- [ ] 1.2 **After source-coverage merges.** Delete `Backoff.pause_s`, `Limits.requests_per_host`, `page_rows`, `cpu_workers` and the two constants (design, decision 1). Files: `src/minetl/landing/transport.py`, `tests/minetl/rebuild/test_landing.py` (its assertion on two of these fields goes, because the design changed). Verify: a test loads an entry with each deleted key and is refused by its name; a search of `src` finds none of them.
- [ ] 1.3 **After source-coverage merges.** `backoff.attempts` is the number of requests, for a page as for any other (design, decision 4). Files: `src/minetl/landing/transport.py`, `src/minetl/services/http.py`, `tests/minetl/rebuild/test_landing.py`, `tests/minetl/test_minetl_http.py`. Verify: against a host that always answers 503, `attempts: 1` sends one request and `attempts: 3` three, and a call that asks for fewer retries keeps its own number.
- [ ] 1.4 **After source-coverage merges.** `check` and `land --units` pass the entry's `limits` to the adapter. Files: `src/minetl/runner/__main__.py`, `tests/minetl/rebuild/test_cycle.py`. Verify: an entry with a scratch cap of a few bytes fails as `resource` in `check`, `land` and `run` alike.

## 2. A host's pause

- [ ] 2.1 **After source-coverage merges** (for `fill.py`; `services/http.py` is free now). The pause of `fetch.yaml` holds between any two requests to a host in one run (design, decision 2). Files: `src/minetl/services/http.py`, `src/minetl/runner/{fill,__main__}.py`, `tests/minetl/test_minetl_http.py`, `tests/minetl/rebuild/test_fill.py`. Verify: with a fake clock, two clients that share a `Pace` wait the host's own interval from a `FetchConfig`, and `fill` over two sources of one host waits between the last request of one and the first of the next.

## 3. Behaviour no test holds

- [ ] 3.1 Two units with identical bytes are one stored body. File: `tests/minetl/rebuild/test_landing.py`. Verify: a small body and one of 8 MB or more, each served twice, are each stored once, and both records read back.
- [ ] 3.2 **After source-coverage merges.** A table source refused at every step, through `fill`. Files: `tests/minetl/rebuild/test_fill.py`, `test_cycle.py`. Verify: with a client and a browser that both refuse, the row is `failed` and `refused`, no snapshot is written, the earlier tables stay, and the cycle does not ask the source again in that run.
- [ ] 3.3 **After source-coverage merges.** The contract suite's growth check runs for every paged kind, not only `arcgis`. Files: `tests/minetl/rebuild/test_adapter_kinds.py`, `test_adapter_*.py`. Verify: each paged kind gives `make_grown`; one that cannot is listed with its reason.
- [ ] 3.4 A producer that imports CocoIndex fails the architecture test. File: `tests/minetl/test_minetl_architecture.py`. Verify: a planted import in a module of `producers` is found; only `engine` may import it.
- [ ] 3.5 The staging file of a table is gone when what it was made from has left. File: `tests/minetl/rebuild/test_run.py`. Verify: a source with two tables loses one, `run` is repeated, and the staging folder and the published tables have no file of it.
- [ ] 3.6 The cases of RFC 8785 (its key order by UTF-16 units, its strings, and the number samples of its appendix B) and a vector for each type `plain` takes. Files: `src/minetl/contracts/vectors/keys.json`, `tests/minetl/rebuild/test_contracts.py`; `contracts/keys.py` only if a case shows it wrong. Verify: every vector runs, and the coverage test names `plain` when its vector is taken out.

## 4. Documents and catalogue

- [ ] 4.1 `docs/minetl/rebuild/NAMING.md`: take out the rows of things with no function (`views/<facet>.sql`, `blob/<source>/part-<n>.parquet` and the blob row, leases), and say in section 8 that the vectors are four files, not one for each function. Verify: every path in section 2 has a function in `contracts/paths.py` or a constant.
- [ ] 4.2 **After source-coverage merges.** The mark of four entries follows from its probe note. `gb_bgs_ogc_services` and `za_sanbi_active_abandoned_mines` were refused to both clients and are not marked; `mx_sgm_geoinfomex` answered both and `us_co_dnr_gis` was not found by either, and both are marked `blocked`. `source-coverage` 4.4 and 4.5 look at the last two; what they leave is done here. File: `catalog/sources/*.yaml`. Verify: the test of `browser-access` 2.3 passes on the whole catalogue.
