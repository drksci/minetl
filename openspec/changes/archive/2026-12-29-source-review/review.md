# Review of the source layer as built

2026-12-28, at `f5fb24cd` (branch `source-review`, on pull request 402). The unify layer is not reviewed here; section 7
lists what it needs from this one.

## 1. How this was done, and how far to trust it

- **Read by the reviewer, in full:** AGENTS.md, OPERATING.md, the guide pages concepts, architecture, pipeline, policies,
  fetching and publishing, `openspec/config.yaml`, the landing, naming-and-contracts and harness specs, ADR 0009;
  `contracts/*`, `store/*`, `landing/{land,collection,raw,ports,connector,transport,check,quarantine}.py`,
  `engine/{fetch,app,readable}.py`, `runner/{run,runlog,holds,compact,hub}.py`, `producers/{decode,spec}.py`,
  `services/http.py`, `connectors/drive.py`; in part `runner/{cycle,fill,__main__}.py`, `connectors/{kind,arcgis_table}.py`.
- **Read by four reviewing agents (Opus), each with one area and no conclusion given to it:** every connector kind; the
  runner, store and publishing; the client, browser, secrets and the two changes under way; and every requirement of
  the three specs against the code and its tests. Their findings are below. Those marked **R** I read again at the lines
  named and agree with. Those marked **A** are an agent's trace that I did not repeat: treat them as leads with a
  place to look, not as proven.
- **Run:** only the tests of the two fixes (section 8). Nothing else was executed, no publisher was asked anything, and
  the real store was read for counts only: 622 rows of history over six days and 391 sources; of 126 failed fetch
  rows, 98 transient, 49 changed shape, 16 refused, 14 invalid.

## 2. Verdict by area

| Area | Verdict |
|---|---|
| 1. Correctness and data integrity | **Sound at its core, with gaps at the edges.** Bodies are stored once under their hash, raw goes before the snapshot that names it, a table and the removal of its old parts are one commit, and a killed run is repaired by the next. The gaps: an answer cut short under a cap was accepted (fixed); ArcGIS rows can be published twice and nested polygon holes go to the wrong shell; no table says its CRS; files are renamed into place without `fsync`. |
| 2. Requirements | **Good.** 103 requirements: 94 implemented with a test that would fail without them, 2 partly untested, 7 that differ from the spec in a clause, none missing. The clauses that differ are about politeness (section 3, P1 to P4). |
| 3. Architecture | **The frame is right; the edges are not yet standard.** One `Kind` contract, one loop, one client, one store port, names in `contracts`. But shared code lives in the wrong modules of `connectors`, state is carried in the wording of messages, the constant for the geometry column is written in a dozen places, and one kind (`ckan`) writes our column names instead of the publisher's. |
| 4. Unattended operation | **Not yet "just works".** One unreadable stored file, one country file that is not YAML, or an expired token stops the whole daily run with only the name of an exception; a run that finds the lock held exits 0 for ever; a failed source is asked again the same day. These are the findings to fix first. |
| 5. Security and publishers' servers | **No secret leaks today and TLS is verified everywhere.** The breach of our own rule is that `run` has no memory of a host that refuses ("stop and try another day"). Child processes inherit the whole environment, the Hub token included. |
| 6. What the unify layer needs | **Half there.** Tables have types and geometry. They lack a stated CRS, a named key column, the row hashes that are computed and thrown away, and any way to tell which page or file a row came from outside collections. |

## 3. Findings

Severity is what it costs when it happens: **high** loses or corrupts data, stops every source, or breaks a rule of
AGENTS.md; **medium** costs one source, repeats work or needs a person; **low** is debt. State: **fixed** here,
**recommended** (with where it should go), or **left** with a reason. Paths are under `src/minetl/`.

### Correctness and data integrity

| # | Sev | Where | What goes wrong, and when | State |
|---|---|---|---|---|
| C1 | high | `services/http.py:516` | **R.** A body read into memory under a size cap used `read(n)`, which returns what came when the connection drops (Python 3.13, `http.client`: "we would raise IncompleteRead ... but it might break compatibility"). `Recording` gives every request of a source its scratch cap, so each in-memory answer was exposed: a held listing, a count, a whole document. A CSV or GML cut at a record boundary decodes as a smaller table. Pages fetched through the engine go to a file and were already checked. | **fixed** |
| C2 | high | `connectors/arcgis_table.py:188-213`, `landing/land.py:144-147`, `connectors/kind.py:176` | **R.** The rebuild has no check for a repeated row. `key_column` ("for the duplicate check") is called only by the frozen pipeline's bridge. The count check puts object ids in a set, so a row sent twice counts once, as the spec says, and `build_table` then writes it twice. When: a layer paged by offset with `order_by` set to a field that is not unique, or rows moving while it is read. WFS and OGC API refuse a repeated id. | recommended: refuse or collapse a repeated object id in `build_table` (connectors: needs D172 care) |
| C3 | medium | `connectors/arcgis_table.py:168-172` | **R.** A hole goes to the first shell that contains it, and shells are tested without their holes; one inside no shell goes to shell 0. When: an island inside a lake inside a larger polygon, the island having a hole of its own. The island is stored solid. | recommended: the smallest containing shell; changes hashes of the frozen pipeline for such shapes, so the lead decides when |
| C4 | high for unify | `contracts/metadata.py`, `producers/decode.py:23`, `engine/app.py:119-129` | **R.** No vector table records its CRS; it is in the catalogue entry only (`run.py:325` passes it to mapping). **A:** five entries (4 ArcGIS, 1 WFS) have no `crs`, and the CRS a server actually returns is not compared with the entry for ArcGIS (`spatialReference` is never read) or WFS GeoJSON (`wfs.py:304-311`); `arcgis_layer.py:126` drops a `crs` that is not `EPSG:<digits>`. | recommended: `minetl.crs` in the table's footer, and a refusal when the answer states another |
| C5 | medium | `store/files.py:94-101` | **R.** `_whole` writes a temporary file and renames it, with no `fsync` of the file or the folder. A power cut can leave a snapshot or table of the right name and the wrong bytes. A raw body is caught by its hash. A table or snapshot is not, and that is what makes U1 below happen. | recommended: `fsync` before the rename for a local store |
| C6 | medium | `connectors/arcgis_layer.py:116-128`, `arcgis_table.py:108-118` | **A.** Z and M values of ArcGIS geometry are never asked for and never kept, and nothing records that; the module calls its geometry lossless. | recommended: say so in the guide, or ask for them |
| C7 | medium | `core/spatial.py:31`, `file_tables.py:363,451`, `ckan.py:290` | **A.** `geometry_wkb` has two dialects for 3D shapes: shapely's default "extended" WKB in some kinds, GeoPackage's and GDAL's bytes passed through in others. | recommended: one flavour, stated in `contracts` |
| C8 | medium | `wfs.py:328-334,377`, `gml.py:171,175`, `file_tables.py:185,480` | **A.** Where types are inferred (WFS GeoJSON, OGC API, GeoJSON, GML, KML, XML) a column's type follows the data of each fetch: all null is `string` one week and `int64` the next, a value repeated once becomes a list, and `geometry_wkb` disappears when every geometry is null. | recommended: for the unify layer, record the schema seen and hold on a change of type, as a missing column is held |
| C9 | medium | `connectors/osm_pbf.py:69-78` | **A.** OSM objects with an invalid location or a broken multipolygon are skipped with no count; other kinds keep the row with a null geometry and `geometry_error`. | recommended |
| C10 | medium | `connectors/ckan.py:35-79,234,243,309-326` | **A.** `ckan` writes a fixed schema of our own names, drops CKAN keys that are not mapped, turns unreadable dates and sizes into null without a reason, and writes the text `None` into an id when `native_id` is missing. This is the one kind that is not "the publisher's columns". | recommended: decide whether `ckan` is a source table or a listing of ours |
| C11 | medium | `engine/app.py:141`, `contracts/keys.py:26,90` | **A.** One NaN, infinity or time-of-day value in a table fails the whole source as `invalid` (our fault), because every table is hashed and the hash refuses them. | recommended: a rule for them in `contracts/keys.py` |
| C12 | medium | `kml_links.py:181`, `file.py:227,246,276,306` | **A.** Size limits apply to the compressed bytes; a small zip or KMZ can expand without limit into memory or disk. | recommended: a cap on what is read out of an archive |
| C13 | low | `landing/raw.py` (`_note`) | **R.** `damaged.json` is rewritten in place; the reader tolerates a torn file. | left: harmless |
| C14 | low | `contracts/keys.py` (`unit_id`) | **R.** The docstring says a unit id is "never its position in a listing"; a page's id is its position (`landing/connector.py:284-287`, and the spec "Stable unit keys"). | recommended: correct the docstring; matters for the unify layer (section 7) |
| C15 | low | ADR 0009, limits | **R.** Accepted by the architect: a table fetched over several runs can mix two states of the publisher's data, and a row deleted while an offset-paged layer is read shifts the rows after it, so one is missed and the second count agrees. | left: accepted; say it on the page of the source |

### Unattended operation

| # | Sev | Where | What goes wrong, and when | State |
|---|---|---|---|---|
| U1 | high | `runner/publish.py:139,175,673-687`, `cycle.py:446,551,630`, `run.py:289,530`, `__main__.py:283` | **A**, the top-level handler **R.** One stored table or snapshot that cannot be read stops the cards, the facets and the run: nothing guards one source from the others there, and the run ends with `the run could not work: ArrowInvalid`, exit 2, no summary. It does not repair itself: the decode reads the old footer before deciding to decode again. | recommended, first: guard each source in the card pass, and treat an unreadable table as absent so that it is decoded again |
| U2 | high | `cycle.py:301`, `sources/catalogue.py:161`, `cycle.py:150` | **R.** A country file that is not valid YAML: `finish` reads the entry outside its `try`, so any stored source of that country ends the run; `load_source_infos` parses every file unguarded, so every source gets a failed `publish:` row. The comment at `cycle.py:140` promises the opposite. | recommended after `source-upkeep` merges (it edits these lines): move the read inside the `try`; skip a bad file in `load_source_infos` and say so |
| U3 | high | `cycle.py:641`, `publish.py:83-85` | **R.** An expired or revoked Hub token stops the run before anything is fetched: the first Hub call is `ensure`, a 401 is not "the Hub is away", and the output is the class of the exception. The words "the Hub refused the credential" exist only on later paths. Fetching needs no token. | recommended after `source-upkeep`: at `ensure`, a refused credential sets `broken`, the run fetches and decodes, and ends saying so |
| U4 | medium | `__main__.py:258-260`, `fill.py:88` | **A.** A run that finds the lock held prints one line and exits 0. A stuck run therefore cancels every later one, and a scheduler sees success. | recommended: exit 1 and say since when the lock is held |
| U5 | medium | `cycle.py:207,309-328` | **A.** A column hold is released by an unrelated mistake: when a held source's entry cannot be read, `_plan_of` gives None, the hold is not asked for, and the held tables are published. | recommended: an entry that cannot be read holds |
| U6 | medium | `fill.py:124-143`, `land.py:107-113` | **R** for `next_try`. A failed source is due again at once until its third failure in a row, then waits 15 minutes doubling to a day, whatever its cadence: a held or undecodable source with a weak marker is downloaded again daily until a person acts. | recommended with P1 |
| U7 | medium | `publish.py:226-243,631`, `compact.py:99` | **A.** Each run hashes every local raw file and table that is already public, and again for the cards. Duration not measured. Against "do nothing twice" (D79). | recommended: measure, then compare by the hash in the footer |
| U8 | medium | `fill.py:484-486`, `cycle.py:276,637` | **A.** A full disk mid-run: writing the history row is outside the `try`, so the error ends every source. The floor is checked only at the start. | recommended |
| U9 | medium | `run.py:251`, `engine/app.py:132-154`, `compact.py:94-95` | **R** for `load`. Decode holds every packed body of a snapshot, then the tables, their Parquet bytes and the published copy. The cap on input is 2 GiB, so the peak is a multiple. `quarantine` did the same with every body of rows (**fixed**, Q1). | recommended: measure the largest source; decode a table at a time |
| U10 | medium | `engine/fetch.py:313-314`, `fill.py:402`, `cycle.py:619` | **A.** A source that takes longer than its time cap and whose marker changes in between starts again each slice, counts as "still coming", and never ends the run. Nothing limits slices in a row. | recommended: a limit on capped slices in one run |
| U11 | medium | `publish.py:74-80,532` | **A.** A failed LFS upload is wrapped by `huggingface_hub` as `RuntimeError`, which is taken for one source's fault: the commit is split and each source marked `invalid`. | recommended: test with the real wrapper |
| U12 | medium | `cycle.py:482`, `compact.py:93-100` | **A.** If the second table of a source fails to write in `compact`, statements are built from new and old tables together. The source dataset is protected; the facets are not. | recommended |
| U13 | low | `cycle.py:263` | **A.** The whole history is read and validated again for every `note`; it is never trimmed (OPERATING.md lists the cut as not built). 622 rows after six days. | recommended with the history cut |
| U14 | low | `files.py:98` | **A.** A killed write leaves `.tmp-*` in the store; nothing removes them and they count toward the 50 GB limit. | recommended |
| U15 | low | `__main__.py:83` | **A.** The lock covers the store, not the work folder: two runs with different stores share `out/work` and its CocoIndex state by default. | recommended |
| Q1 | medium | `landing/quarantine.py:107-132` | **R.** Judging a source after a decode failed kept every readable body of rows in memory, also when it has no other part to judge beside them. | **fixed** |

### Security and publishers' servers

| # | Sev | Where | What goes wrong, and when | State |
|---|---|---|---|---|
| P1 | high | `fill.py:124-143,224,461-498`, `landing/land.py:270-290`, `runner/probe.py:87-104` | **R.** `run` does not stop for a host that refuses or is down. `_Patience` closes the one collection that met the refusals; the next due source on that host is asked, with up to five sends a request. The log that rests a host for a day is read by `check`, `land`, `probe`, `add` and `discover`, not by `run`. The spec ("Whole sources and collections fail differently", "the host refuses") and AGENTS.md ("stop and try another day") both say otherwise. 253 hosts; the busiest has 25 sources. | recommended, first: `run` reads and writes the same host log |
| P2 | medium | `fill.py:224,461,470` | **R.** The lock that makes sources take turns on a host is keyed by the host of the entry's `url`. A collection whose files are on another host does not hold that host's lock; the pause still spaces requests, but two sources can be in flight on one file host. | recommended: lock the hosts asked |
| P3 | medium | `connectors/kind.py:230-236`, `arcgis.py:269,342-355`, `services/http.py:544-549` | **R** for `kind.fetch`. A failing page is halved on any transient failure, a 429 and a refused connection included: five sizes of three sends each, and the wait a 429 named is dropped between sizes. `Retry-After` is capped at 600 s, waited for after the host's turn is released, and never reaches `next_try`. | recommended: halve on a timeout, a cut body or a 5xx only; carry `Retry-After` to the breaker |
| P4 | medium | `runner/__main__.py:93-106`, `services/http.py:355-362` | **R.** The last rung of the access ladder, a copy the owner supplies (D83), cannot work in the rebuild: `_client` never passes `pinned=`. A layer read from pinned copies (`staged`) is another path and works. | recommended: wire it or strike it from the spec |
| P5 | medium | `services/browser.py:34,141`, `runner/probe.py:196`, `connectors/mdbtools.py:41`, `scripts/browser_session.mjs:19` | **A.** Node, Chrome and mdbtools inherit the whole environment, `HF_TOKEN` included when a run publishes, and they read publishers' JavaScript and databases. The scripts do not ask for Chrome's sandbox (whether Playwright then turns it off was not checked). | recommended: an allow-list as `env`; `chromiumSandbox: true` |
| P6 | low | `services/http.py:208-213,506-511` | **A.** A redirect is followed inside the first host's turn: the target gets no pause, lock or count, the first host's headers go with it, and https to http is not refused. | recommended: refuse another host, as `same_host` does for links |
| P7 | low | `http.py:365,393`, `__main__.py:216,326`, `probe.py:248` | **A.** A whole URL with its query can reach a log line or an error. No catalogue URL carries a credential today, and spans strip the query. | recommended: strip the query there too |
| P8 | low | `runner/publish.py:98,444`, `landing/connector.py:223`, `pins.py:97-137` | **A.** `has_secret` looks at snapshots and entry URLs, not at tables or pins: a signed URL in a publisher's listing would be published as served. D176 says source data is not altered, so this is a decision, not a bug. | left for the owner if a case arises |
| P9 | low | `connectors/mdbtools.py:73,116` | **A.** A publisher's table name reaches `mdb-export` without `--`; one that begins with `-` is read as an option. No shell is involved. | recommended |

Checked and fine (**A**, the TLS part **R**): verification is never turned off, an extra intermediate serves its listed
host alone, a certificate failure does not fall through to the browser; the browser fills no form and keeps no cookie;
store paths are validated and record names are hashes; a traceback hides local values.

### Architecture

| # | Sev | Where | What | State |
|---|---|---|---|---|
| A1 | medium | `runner/fill.py:131`, `cycle.py:268,463,469,619`, `status.py:89,96,106,107,119` | **A**, three of them **R.** State is carried in the wording of messages: `message == CAPPED`, `startswith("publish:")`, `OVER_SCRATCH in message`, and a log line matched by `"steps=0 "`. A reworded message changes behaviour. This is the rule "a value with a meaning has one name" broken where it matters most. | recommended: a field on `RunRow` |
| A2 | medium | `connectors/arcgis_table.py:40`, `wfs.py:75`, `rasters.py:67` and about ten more | **A.** `geometry_wkb`, `feature_id`, `geometry_error`, `decode_error` are constants in some kinds and literals in others; `wfs._kind` returns bare `"json"`, `"text"`, `"int"` that are then compared. **R:** `AUX = "aux"` is a constant in `connectors/drive.py` while `Part` is an enum in `contracts`; `contracts/paths.py` writes `"raw/"`, `"snapshots/"`, `"staging/"` beside the constants for them; `run.py:347-407` writes `"site"`, `"site_alias"`, `"statement"`; `engine/app.py:258,291` writes `"state"`, `"files"` that `fetch.py:56-57` names. | recommended: one sweep, with the test `test_named_values` extended to refuse them |
| A3 | medium | `connectors/wfs.py`, `access.py`, `gml.py` | **A.** Code shared by kinds lives in a kind: `build_table`, `typed_array`, `feature_collection` in `wfs.py` serve `ogc_api` and `file_tables`; `slugs` is in `access.py`; object-id chunk paging is written twice (`arcgis.py:281-298`, `arcgis_image.py:222-257`); a CRS name is parsed three ways; there are two rules for naming a table. | recommended: `connectors/tables.py` for what is shared |
| A4 | medium | `connectors/access.py:34` | **A.** "A kind imports no engine" (`kind.py:12`) is broken: `access.py` imports `cocoindex` at module level and `file.py`, `file_tables.py`, `ogr.py` import `access`. | recommended: split the frozen pipeline's driver out of it |
| A5 | low | `landing/raw.py:52,275` | **R.** `SOURCE_REPO` and an `hf://` address are built inside `landing`, against "only `store` knows Hugging Face". `storage-destinations` removes both by name. | left to that change |
| A6 | low | `landing/connector.py` (`_request_hash`) | **R.** The third form of canonical JSON; already a held row in OPERATING.md. | left: held for cutover |
| A7 | low | `engine/app.py:97`, `run.py:106,110`, `services/hf.py:78`, `arcgis_staged.py`, `connectors/file.py:151-169` | **A.** Dead or unread: `Counts.rows`, `RunReport.calls` and `.written`, `HfRepo.last_change`, `geometry_pages`; `RunRow.cpu_seconds`, `token_count`, `cost_usd`, `edition` are published and never set; `file` accepts `encoding`, `delimiter`, `record_tag`, `tables` for formats that ignore them. | recommended: delete, and refuse the options |

The cutover debt that OPERATING.md already holds (`mirrored.py`, `bridge.py`, `pagecache.py`, `Unit.cached`,
`Fetched.answer`) was not reviewed again.

### Requirements against tests (**A**)

No requirement is unimplemented. The clauses that differ are P1 to P4 above, plus: the count check in `land` reads pages
outside the one-page-at-a-time lock (`land.py:129-151`); a redirect and the browser's own requests are neither paced
nor counted; `Recording.post` ignores the time cap (no kind posts while fetching). Weak tests that matter:
`test_fill.py:181` says "one host, one source at a time" and asserts only the order of rows; the backoff settings other
than `attempts` are in no test; the three real-browser requirements skip where Chrome is missing; `check`, `land` and
`run` are never started through the real `_client`. No test looked bent to pass. CI runs only the guide's tests; the
suite is a manual step on the iMac.

## 4. Is the source layer fully integrated with CocoIndex?

**Answer.** Fetching and decoding are CocoIndex programs, built the way its documentation and its custom-source post
say to build them, and they use the parts that fit: an app for each source, a memoised component for each unit, memo
keys and memo state, `use_mount` for a chain of pages and `mount_each` for the files of a collection, context, a
directory target, an exception handler, explicit environments, pickled return values and `inspect`. It does not use
everything, and mostly for reasons that hold: the layer has no push source (live mode), no model (batching, runners),
no database target, and its ids and its change markers have to live in the published data, not in a local LMDB file.
Three things were written by us where CocoIndex has something: the pause between requests, the count of what ran, and
the gate that runs decode steps one at a time. Only the last two could be handed back, and they are a few lines each.
The heavy part we own, recovery of a damaged state (about 150 lines in `engine/app.py` and `readable.py`), defends
against something the documentation says cannot follow from a kill; it rests on the project's own experiments, which I
did not repeat, and I found no evidence either way in the logs I could read. I would not rebuild anything on this
basis. ADR 0009's three reasons were tested against the documentation and the installed package: all three hold.

**The version.** `uv.lock` pins 1.4.0 and the iMac has 1.4.0. Everything the documentation describes is present there
except `LiveStream` and `write_committed_state`; the S3 and Kafka connectors need packages that are not installed.

| Capability (docs) | State | Where, or why not |
|---|---|---|
| App, `AppConfig`, `update` | used | `engine/fetch.py:418` (one app a pass, a state folder a source), `engine/app.py:292` |
| Explicit `Environment`, `Settings(db_path)`, `close()` | used | `engine/app.py:236-242`; this is the documented way to isolate state, and it is why a damaged state costs one source |
| Default environment, `@coco.lifespan`, `COCOINDEX_DB` | not used, rightly | a state for each source and stage; the default is one shared database |
| Processing components, stable paths | used | a unit's path is table, part, key and turn (`fetch.py:89,264`); a step's is producer, partition, part (`app.py:186`) |
| `use_mount` | used | a page returns the unit after it (`fetch.py:264`); the return value is the memo |
| `mount` and `handle.ready()` | used | decode steps (`app.py:185-189`) |
| `mount_each` | used | files of a collection (`fetch.py:276`) |
| `coco.map` | not used, rightly | it runs calls inside one component, which commit together; a unit has to commit alone to survive a kill |
| `mount_target`, `localfs.mount_dir_target`, `declare_file` | used | the records of a fetch and the staging files of a step |
| Memoisation `memo=True` | used | `_unit`, `_step` |
| Memo key `__coco_memo_key__` | used | `_Wanted` (place, request hash, version, `at`), `Step` |
| Memo state `__coco_memo_state__`, `MemoStateOutcome` | used | `fetch.py:101-104`: a unit is finished only while its record can be read. The docs name this hook for freshness checks such as an ETag; ours are made before the app runs because the marker must also be in the published snapshot (ADR 0002). Reason holds. |
| `version`, `logic_tracking="self"` | used | `fetch.py:244`: an edit to our code is not a reason to ask a publisher again |
| `deps`, `LogicDep`, `logic_propagated_to_callers` | not used, rightly | what changes a request is in the request hash, which is in the key |
| `DataDep`, `use_data_dep` (experimental) | not used | nothing to gain: inputs are arguments |
| `use_state` | not used | **could** hold the record of a unit in place of a declared file, but the driver reads records outside the app (what is too old, what to clear from scratch, how large a batch is, whether a fetch moves). A file is the simpler thing. |
| Context: `ContextKey`, `ContextProvider`, `use_context` | used | the fetcher, the records folder, the engine's services |
| `detect_change` on context | not used, rightly | a new client is not new data |
| Serialization, `serialize_by_pickle`, `unpickle_safe` | used | `fetch.py:62-66`; a `Unit` is pickled into the state. Note: a change to `Unit`'s fields makes old entries a logged miss, which costs a refetch of unfinished sources only. |
| Exception handler (environment) | used | `fetch.py:345-348` hears of each failed file by its `stable_path`; the others go on |
| Failure isolation between components | used | a failed file or step is its own; `Counts.failed` |
| Concurrency: `max_inflight_components` | used | `fetch.py:418` (1). **Missed, small:** `engine/app.py:181-189` writes its own gate (`one_at_a_time` and `handle.ready()`) for what `max_inflight_components=1` does. A few lines; worth doing when that file is next touched, after a test that memory is the same. |
| Rate limiting: `RateLimiter` | not used; ADR's reason holds | It is a token bucket awaited inside async functions of one app. Our pause is "one request at a time to a host, and an interval after the last one ended", shared by threads, by every source of a run, by the browser step and by commands that run no CocoIndex app (`check`, `probe`, `add`, `discover`). It could not replace `Pace`. |
| Retries | none in CocoIndex | ADR's claim is true: an exception does not poison the memo and the next run tries again, which is not a retry with backoff and `Retry-After`. Ours stays. |
| Timeouts: `coco.timeout`, `check_cancellation`, `DeadlineExceededError` | not used; reason holds | Cooperative: it cancels at an `await`, and the docs say client I/O needs its own timeout. A fetch is a blocking read on a thread. The time cap in the one getter is the right place. Not tried by me. |
| Batching, `max_batch_size`, `RetryWithSmallerBatch`, runners, GPU | not applicable | no model in this layer. Our "batch" of a collection is a budget of bytes for scratch, which CocoIndex has no notion of. |
| Live mode: `live=True`, `LiveComponent`, `auto_refresh`, `LiveMapView`, `LiveMapFeed`, `LiveMap` | not used, rightly | Publishers are polled and none pushes; publishing goes in a few commits an hour. The post's first way to keep fresh is "a schedule", which is what `run` is. |
| Custom source | used as documented | In v1 a custom source is "ordinary async Python plus processing components": a listing, a fetch, a memoised component keyed by the item with its version as an argument. That is `Kind.units`, `Kind.fetch` and `_unit` with `_Wanted.version`. There is no connector class to inherit, as ADR 0009 says. |
| Custom target (`TargetHandler`, sinks, reconcile) | not used; reason holds | A target is reconciled component by component, and batches are not atomic across components. Publishing needs one commit for a table, its old parts and its raw files, and at most a few commits an hour. The docs' own tip says to use a plain function for such a case. |
| Target state reconciliation (delete what is no longer declared) | used for records and staging; kept away from the store | "The engine never deletes what is stored" is a requirement; bodies are written beside the records, undeclared. ADR's claim that undeclared files are never touched matches the docs. |
| File resources: `FileLike`, `FilePath`, matchers, `walk_dir` | not used, rightly | they read a local folder; the store is read through fsspec, the same for a folder, the Hub and S3 |
| Built-in connectors: `amazon_s3`, `azure_blob`, `oci`, `google_drive`, `postgres`, `kafka` and the rest | not used | S3 is a source only (list and read): it cannot be the lake of `storage-destinations`, and needs `aiobotocore`. The database, vector, graph and stream targets have nothing to hold here. |
| Id generation: `generate_id`, `IdGenerator` | not used, rightly | they keep ids in the local state; ours are hashes of content, so a lost work folder changes none |
| `connectorkits.fingerprint`, `statediff` | not used | our hashes are published in footers and must be stable across versions of a library |
| Statistics: `UpdateHandle.stats()`, `watch()`, `stats_group`, `report_to_stdout` | **missed, small** | `Counts.calls` counts runs of a step by hand, and `last_received` tells a moving fetch from a stuck one by the age of record files. `stats()` gives executed against skipped for free. Low value; do it with the gate above. |
| `preview`, `component_selector` | not used | a source has an app of its own, so there is nothing to select; a preview still runs the fetch, so it is no dry run |
| `full_reprocess` | not used, rightly | forgetting a fetch must clear scratch as well (`fetch.py:468-472`) |
| Internal storage, `LmdbSettings`, `cocoindex.inspect` | `inspect` used | `readable.py:65-68`. Defaults for LMDB are kept. |
| CLI: `cocoindex ls`, `show --db --app-name` | **missed, free** | It reads a state folder without loading our module: `cocoindex show --db <work>/fetch/<source>/state --app-name minetl_fetch --tree`. Worth one line in the guide's page on runs, for whoever debugs a stuck source. `update`, `drop`, `init`, `auth` do not apply. |
| Multiple environments | used | above |
| Telemetry | turned off | `COCOINDEX_DISABLE_USAGE_TRACKING` before the import, in `engine/app.py:22`, `readable.py:19` and the run script |
| State recovery after a crash | **ours, and the docs disagree that it is needed** | The docs: state "stays consistent after a crash or `kill -9`". Ours: a mark file while open, a trial of a copy in another process, and a discard after two processes in a row end without progress (`app.py:201-248`, `readable.py`). ADR 0009 says this is for a state damaged on disk, which ends the process with a signal nothing can catch. Cost of keeping it: a copy and a walk of the state after every kill, and a restart of an unfinished fetch killed twice. Recommendation: keep it, and count in the history how often a state is discarded; if it is never, in a quarter, remove it. |

**Documentation read.** In full: overview, quickstart, installation, AI coding agents, core concepts, programming
guide (app, target state, processing component, function, context, live mode, serialization, SDK overview), common
resources (data types, vector schema, id generation, live map, rate limiting), connectors overview, Amazon S3, local
filesystem, all of advanced topics (concurrency, timeouts, progress, memoization keys and states, error handling,
internal storage, multiple environments, live components, custom target connector), the CLI reference, the FAQ,
telemetry, the HackerNews walkthrough (the custom source), and the post `custom-source`. **In part:** Postgres (as a
source), Discord (memoisation), Azure Blob (as a source). **By headings only:** the other connector pages (BigQuery,
Doris, FalkorDB, Google Docs and Drive, Iggy, Kafka, LanceDB, Neo4j, OCI, Qdrant, Snowflake, SQLite, SurrealDB,
Turbopuffer, Valkey, zvec), the four operations pages (entity resolution, LiteLLM, sentence transformers, text) and the
other 28 walkthroughs. They are targets and models this layer does not have; entity resolution matters to the unify
layer and should be read for its plan. The Rust pages are not in the file.

## 5. The two changes under way

**`source-upkeep`** (read by an agent; findings 1 and 2 **R** at the lines named). The design is sound: the hold cannot
release itself, a withdrawn source is guarded at decode, facets, sites and publish, and each dataset is one commit. Fix
before it merges:

1. `runner/withdraw.py:147` passes `accept_gone=True`, which turns off the guard against losing more than 1% of sites,
   and `publish_facets` deletes every published facet the local store lacks. The "wrong store" check refuses only a
   store with none of the published sources. From a partial or older store, `withdraw` removes other sources' facets,
   and the preview does not show it. Refuse a deletion that is not this source's.
2. `landing/licence.py:14` ignores years and dates written with `/` or `-` only. `01.02.2026` to `02.02.2026`, `3 March`
   to `4 March` and a timestamp each hold the source: a publisher that dates its notice so is held at every update.
3. It also misses "Terms 2019" becoming "Terms 2024" (years are ignored), and a first restrictive text where none was
   known is accepted without a line in `status`.
4. One `--accept` releases a licence change and a large drop together and shows only the first (also U6's cousin:
   `--accept` releases a missing column and a drop at once, `cycle.py:327`, `fill.py:396`).

**`storage-destinations`** (design only, read by an agent). Sound, and it removes A5. One thing to settle in the design:
the index and its e-tag are kept on the publisher object and `head()` replaces them; if `StoreRaw` shares that object
and reads on another thread during a commit, the conditional write can succeed against a newer index. Copy both to
locals at the start of `commit`. It makes `withdraw`'s fault (1) matter more, since the store becomes changeable.

## 6. Recommended order

1. P1 and U6: `run` remembers a failing host. It is our rule, and the publishers' servers are not ours.
2. U1, U2, U3: one bad file, one bad YAML, one expired token must not stop a day. After `source-upkeep` merges.
3. C4 with section 7: the CRS and key column in the footer, before the unify layer is designed on tables that lack them.
4. C2, C3: ArcGIS repeats and holes, with the D172 question answered.
5. A1, A2: state out of message text, then the sweep of bare names.
6. The rest as the files are next touched.

## 7. What the unify layer needs from the source tables

| Need | What there is | What is missing |
|---|---|---|
| A stable id for a record | ArcGIS object id; `feature_id` for WFS, OGC API and GML (null where the service gives none); `urn` for ckan; `osm_id`; STAC `id`; `key` and `sha256` for a file of a collection | Nothing for CSV, XML, shapefile, Parquet, Access; KML only where the file has one. The key column is not named in the table: `Kind.key_column` exists and nothing in the rebuild records its answer. **Ask:** `minetl.key_column` in the footer, and a rule for tables with none (the hash of the row). |
| Is that id stable over time | Publisher ids are as stable as the publisher keeps them | Some GeoServer layers without a primary key make a new feature id at each request (suspected by an agent, not confirmed): the unify layer must not assume `feature_id` survives a fetch. A page's unit id is its position, so it identifies no record. |
| Types | Declared and stable for ArcGIS, GeoPackage, GDB, shapefile, Parquet, Access | Inferred from the data of each fetch for WFS GeoJSON, OGC API, GeoJSON, GML, KML, XML (C8). **Ask:** hold on a change of type as on a missing column; `minetl.columns` already exists for facets. |
| Geometry | One column, `geometry_wkb`, with `geometry_error` beside it where a shape could not be made | Two WKB dialects for 3D (C7); no Z or M from ArcGIS (C6). |
| CRS | The catalogue entry | Not in the table, and not checked against the answer (C4). **Ask:** `minetl.crs` in the footer; refuse a mismatch. |
| Schema for a source | The Parquet schema; `minetl.table` (the publisher's name), `minetl.tables` | The publisher's name is already a slug for GeoPackage, GDB and shapefile (`decode.py:23`). The publisher's own description of a field (alias, domain, unit) is in the stored layer description, not in the table. |
| Change detection by row | `row_hashes` are computed for the table hash (`engine/stamp.py:59-63`) and thrown away | **Ask:** keep the row hash as a column of ours (`minetl_row_hash`), or publish it beside the table, so that the unify layer maps only rows that changed. Today a change of one row is a new table hash and nothing finer. |
| Provenance | Per file: `minetl.snapshot`, `minetl.fetched_at`, `minetl.content_hash`, `minetl.input_hash`. Per row only in collections (`key` or `file_url`, `sha256`) | Which page or unit a row came from; when a row was first seen and last changed. With quarantine, a table can hold rows of two fetches and nothing says which rows are the older ones. |
| A source that mixes states | Stated as a limit in ADR 0009 | The unify layer should treat a table as "as of `fetched_at`, approximately" for sources with a weak marker. |
| Licence and credit for a row | The catalogue, the card, and the snapshot's step of the access ladder | Fine as it is; `source-upkeep` adds the hold. |

## 8. The fixes, and their checks

Both tests were run on the code before the fix and failed for the reason they test, then on the fixed code; the
results as printed are in the report that goes with this change.

- C1: `tests/minetl/rebuild/test_large_bodies.py::test_an_answer_under_a_cap_that_stops_short_is_not_taken_for_the_whole`
- Q1: `tests/minetl/rebuild/test_quarantine.py::test_a_source_of_rows_alone_is_judged_one_body_at_a_time`

## 9. Not checked

- The full suite, and anything live: no publisher, no Hub, no run on the real store.
- The experiments behind ADR 0009 (a kill, an overwritten LMDB page, a cancelled update) were not repeated.
- Durations and memory peaks named above (U7, U9) are read from the code, not measured.
- Everything marked **A**. In particular the GDAL and Playwright behaviours those findings lean on (WKB flavour,
  `--no-sandbox`, the codepage of a DBF without `.cpg`), and the XML parsers' handling of entities.
- `runner/{add,discover,probe,card*,errata,guide,docs_json,catalog_tables,publish_facets}.py`, `services/{hf,browser}.py`,
  `harness/*` and the catalogue's entries one by one were read by agents or not at all, not by the reviewer.
- The cards, documentation and errata specs; the producers of shared tables; the frozen pipeline.
- Whether the five entries without a `crs` are read today.

## 10. What the architect decided (2026-12-28)

| Finding | Decision |
|---|---|
| P1 to P3, U1 to U6, U8, U10, U11 | one change, `unattended-runs`, built next, when `source-upkeep` is merged. The daily run is not scheduled before it is done |
| C4, C7, C8, C14 and the asks of section 7 | one change, `table-identity`: the CRS, the key column and the row hash in what is published, before any code of the unify layer |
| C1, shared with the frozen pipeline | accepted. An answer that was cut short was stored as if whole, which is a breakage under D172 |
| C2, C3 | corrected on the rebuild's side only. The frozen pipeline's hashes do not change (D172) |
| A1 to A4, A7, P5 to P7, P9, C5, C9 to C12 | one change of upkeep after those two |
| CocoIndex | nothing is rebuilt. The two small parts that could be handed back go when their file is next changed |
