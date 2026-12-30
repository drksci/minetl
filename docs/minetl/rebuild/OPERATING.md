# Operating the rebuild

How the work is run, where it stands, and how a new session picks it up. The lead keeps the state table below true
in the same pull request as any merge that changes it. The design is in [the guide](../../guide/README.md) and the open changes; the tasks are
`openspec/changes/`; this page is the method, the order of work and the state.

## Starting a session, or taking one over

1. Read `AGENTS.md`, `openspec/config.yaml`, [the guide](../../guide/README.md), [NAMING.md](NAMING.md),
   and this page. Not a summary of them.
2. Load the skill of every framework the task touches before designing, specifying or reviewing with it: `cocoindex` (project skill, `.claude/skills/cocoindex`, from the CocoIndex repository), `hf-cli`, and `wrangler` for Cloudflare. A spec that says what a framework cannot do cites the skill or the framework's documentation for it, not memory.
3. Read the state table below and `openspec list`. Do not rely on what a previous session remembered.
4. Continue the lowest layer that is not closed. Build nothing above it, and nothing whose change is not approved. A layer above may be designed when the owner asks for it.

## Roles

| Who | Does | Never |
|---|---|---|
| Owner | decides scope, anything in `AGENTS.md` "Live systems", a conflict with a recorded decision, the cutover | |
| Architect (Fable, one at a time) | the design and specs, each sprint's tasks, the review that closes a rung, rulings | builds, or watches a run |
| Lead (Opus) | starts workers, reviews and merges each pull request against its spec, runs the checks on the real store, keeps this page true | ticks a task from a claim |
| Worker (Sonnet) | one task: the files of its row, its tests, its spec text | touches another file without asking |

## Scope, and the circuit breaker

**The owner approved the second layer, Unify, on 2026-12-28** ("go"), as designed in `openspec/changes/unify-layer`, and
asked that AI do the mapping and the vocabulary in all of it, first in a session of our own. It is built milestone by
milestone. Documents, app tables and inference above it wait for it; deploys, the cutover and spending stay the owner's.

The changes S2 to S9 in `openspec/changes/` were built in part before their layers were approved. Their code is on `main`
and their data is public; none of it is built on until its layer is taken up.

**The circuit breaker.** The lead stops a task and puts it right, without asking the owner, when:

- it belongs to a layer that no written approval covers (the table below), or stands on one that is not closed;
- it contradicts a decision in `openspec/config.yaml`. Only this goes to the owner, when the decision itself has to change.

**What the owner is asked**, and nothing else: spending, a deploy or the cutover, deleting published data, a change to a
decision the owner recorded, and building our own in place of what a library or framework offers. A question is
asked once, with a recommendation, and work that does not depend on it goes on. A figure in a plan (lines, days, counts) is
an estimate and not a limit, unless the owner set it as one.

**Owner, 2026-12-24: the lead does everything except spending and deploys.** The goal is parity: the rebuild
supports everything the current pipeline and site do, in the same detail, and only then is it cut over, by the owner.
The architect approves each layer and each change, in order, the lower one closed first; decides and approves each change (owner, 2026-12-24: "you are the architect and dev manager"), writes the approval
and its date in the change's `proposal.md`, and reports it. A passing test or a sprint plan is not approval.

| Layer | Change | Owner approved | State, 2026-12-24 |
|---|---|---|---|
| 1. Sources into tables | S1 (landing, adapter seam, `check`, decode; archived, its specs in force), with the fetch half of S7 and the guardrails of S2 | yes, 2026-12-24 | **closed 2026-12-25**: M1 to M8, M10 and M11 below, and the statement under them |
| 2. Mapping to the shared model | `unify-layer` (approved 2026-12-28, above); `mapping-as-built` is closed into it and archived without its specs | **yes, as designed there** | what stands today was built without approval: the old interpreter wrapped as one step; 38 of 323 stored sources mapped; none of its seven requirements is true as written |
| 3. Everything above | S2 cards and facets, S4, S5, S7's facets stage, S8, S9 | **no** | built in part, unapproved; on hold |
| later | S3, S6 | **no** | specified only |

A layer is **closed** when every task of it is ticked by a check that was run (not by a pull request's claim), its
commands have been run on the real store with what they printed in the change, the architect
has reviewed it against its spec, and the owner has been shown the result. An open task is finished, or
moved out by a written ruling; it is never left behind.

## Milestones of layer 1

Section 7 of `s1-first-table` is now four changes, and its tasks of layer 2 are `mapping-as-built`. The old ids, still used in
pull requests, tests and code comments, are:

| Old id | New id |
|---|---|
| 7.1 | `source-fixes` 1.1 |
| 7.2 | `source-fixes` 1.2 |
| 7.3 | `source-fixes` 1.3 |
| 7.4 | `source-fixes` 1.4 |
| 7.5 | `source-fixes` 1.5 |
| 7.6 | `source-fixes` 1.6 |
| 7.7 | `source-fixes` 1.7 |
| 7.8 | `source-fixes` 1.8 |
| 7.9 | `browser-access` 1.1 |
| 7.10 | `browser-access` 1.2 |
| 7.11 | `browser-access` 1.3 |
| 7.12 | `source-metadata` 1.1 |
| 7.13 | `source-metadata` 1.2 |
| 7.14 | `source-metadata` 1.3 |
| 7.15 | `source-metadata` 1.4 |
| 7.16 | `named-values` 1.1 |
| 3.1 | `mapping-as-built` 1.1 |
| 3.2, 3.3, 3.5 and 4.3, the part about facets | `mapping-as-built` 1.2, 1.3, 1.4 and 1.6 |
| 4.1 | `mapping-as-built` 1.5 |
| 5.3 | `mapping-as-built` 1.7 |
| 3.5, the part about tables | `source-layer-defects` 3.5 |
| 5.1, 5.2 | `source-coverage` 1.5, 1.6 |

A milestone is **PASSED** when every task of it is ticked by a check that was run, and the date and the proof are
written here in the same merge. Until then it is **OPEN**. M1's tasks are in
`openspec/changes/archive/2026-12-24-s1-first-table/tasks.md`; the others name their change. Requirements in force are in
`openspec/specs/`.

| | Milestone | Tasks | Requirements | State | Proof, or what is left |
|---|---|---|---|---|---|
| M1 | A source is fetched, stored as served and decoded into its tables | 1.1 to 1.6, 2.1 to 2.4, 3.2, 3.3, 4.3, 6.1 to 6.3 of `s1-first-table`; `source-layer-defects` 1.1 to 4.2 | `openspec/specs/landing`, `openspec/specs/naming-and-contracts` | **PASSED** 2026-12-24: independent audits at `dadafaf7`, `57b6a917` and `79796e50`, their findings put right, then the architect's drift check | `source-layer-defects/tasks.md` names the test of each task; the fast tier on the merged tree of #349: 1422 passed, 1 expected failure. It was marked passed on 2026-12-24 in error, before the check below. Task 4.2 (`run --pin`, `add <source>`) is not to be built |
| M2 | Every kind of connector is proven, or says why not | [SPRINTS](https://github.com/drksci/minetl/blob/cf023cc2/docs/minetl/rebuild/SPRINTS.md) 3.8, `source-coverage` 1.5 and 1.6 | `openspec/specs/harness` | **PASSED** 2026-12-24 | `test_adapter_kinds.py` runs every kind through the contract suite with no network, on the recorded answers of a real publisher (`tests/pins`) or, for want of one, on a written body with the reason. The guide, "How each is proven", says which, and the suite holds it to that |
| M3 | A run cannot fill the disk, and its work folder can be deleted | `s2-first-publish/tasks.md` 2.1, 2.3 | `s2-first-publish/specs/landing` | **PASSED** 2026-12-24 | `test_large_bodies.py`, `test_cycle.py` (#305) |
| M4 | The sources that failed on our side work, through options and the common adapters | `source-fixes` 1.1 to 1.8 | `openspec/specs/landing`, `openspec/specs/naming-and-contracts` | **PASSED** 2026-12-24: independent audits at `dadafaf7`, `57b6a917` and `79796e50`, their findings put right, then the architect's drift check | #308 to #310: 1033 passed. Archived. The Norwegian service of 1.6 answered 503 to a last `check` on 2026-12-24 at 14:55 AEST: its entry is `down` with that date, which is a finished state |
| M5 | A refused source is tried in a browser; one session a host; each blocked source is tested once | `browser-access` 1.1 to 1.3, 2.1 to 2.3 | `openspec/specs/landing` | **PASSED** 2026-12-24: independent audits at `dadafaf7`, `57b6a917` and `79796e50`, their findings put right, then the architect's drift check | `test_browser_step.py`: 12 passed with the real script and Chrome on the iMac. The gate skips 4 of them unless it is given `NODE_PATH`, as `run.sh` is (below). One pass of `probe --compare` on 13 sources (#314): none became fetchable |
| M6 | Sources and connectors describe themselves: state, health, the connector table, shared option names, named values | `source-metadata` 1.1 to 1.4, `named-values` 1.1 | `openspec/specs/cards`, `openspec/specs/naming-and-contracts` | **PASSED** 2026-12-24: independent audits at `dadafaf7`, `57b6a917` and `79796e50`, their findings put right, then the architect's drift check | `test_source_state.py` (#316), `test_option_names.py` (#315), `test_named_values.py` (#320). The WFS renames wait for the cutover (#313). `connectors` is read by `test_named_values.py` too (#349) |
| M7 | Fetching runs as CocoIndex custom sources, within the memory limit | `cocoindex-sources` 1.1 to 5.3; the fetching part of `s2-first-publish/tasks.md` 2.2 moves here | `openspec/specs/landing` | **DONE 2026-12-24**, archived: every kind is fetched through the engine, within the memory limit and with no published byte changed; the live check (5.3) passed the second time; audited, and the audit's findings are M11 | replaces ADR 0001 with ADR 0009. Six experiments on cocoindex 1.4.0 are in its design, section 11. `source-coverage` and `source-layer-defects`, which it waited for, have merged. Memory with ten sources was 11% over one on `434af167`, against 20% |
| M8 | Layer 1 closed | | all of the above, archived into `openspec/specs/` | **PASSED** 2026-12-25: the statement is below this table | archived: `s1-first-table`, `named-values`, `source-metadata`, `source-coverage`, `source-layer-defects`, `browser-access`, `source-layer-audit-2`, `source-fixes`, `source-layer-small-gaps`, `cocoindex-sources`, `fetch-integrity`, `run-no-publish`, `killed-page-cost`, `errata`, `layer-1-closing`, `gone-files`, `failing-sources`, `missing-intermediates`, `kml-network-links`, `short-tables`, `short-windows`, `raster-windows`. Two audits of what was merged since `79796e50`, by agents who built none of it, found eight faults that block closing; `closing-audit` and `closing-run` mend them, and the same agents checked the mending until neither had a fault left that blocks. Both are archived, with `reader-proofs`. **Shown 2026-12-24 on a clone of the real store**, on `79796e50`, with a publisher that only records: `status`, `check`, `run --dry-run`, `run --offline`, `run` on six sources of five kinds and the errata, the same `run` again (nothing fetched that was not due), a SIGKILL during a fetch and the run after it, `errata`, and a read of every stored body and table (all whole). Publishing the whole store would remove no file from either dataset. **Expected, not a fault:** `au_qld_gsq_maps`, `au_qld_gsq_reports`, `au_qld_qsa_catalogue` and `au_qld_slq_catalogue` are fetched whole once more, because the option `fq` is now `where` (accepted by the architect: no shim, D174); their old tables stay until a whole new fetch lands. **Done 2026-12-24 on the real store**, on `1129f0d1`: `status`, then `run --no-publish` on the same six sources, twice, `errata`, and a read of every stored body and table (all whole). Three sources were fetched for the first time, and the errata list. The second run made one request, for the errata's marker, and fetched nothing. No facet was built and neither dataset changed: the next ordinary `run` publishes what waits, and `status` says `not published yet` until then. **The rest of 2026-12-24:** the 24 sources that `status` called failing are read, being read, or say why not (`failing-sources`). Peru's cadastre and Morocco's two services can be read, with Sectigo's intermediate for their hosts (#382, #383): `check` read them, and their fetch is left to a run. Ontario's mineral inventory is read through the 1,379 files its KML links to (#384); its full read is left to a run. A fetch that ends short of the publisher's own count now fails, and of 305 stored tables with a count one is short, `ca_on_aggregate_inactive`, which is published so (`short-tables`). It can be read whole since `short-windows`: into a scratch store all 2,802 rows came, 6 without geometry, in 73 requests. **The long run of 2026-12-24 has ended** (`run --no-publish`): `au_qld_gsq_report_files` holds all 7,171 files, `cl_sernageomin_mining_concessions` is whole, 598,032 rows, and `gb_bgs_mine_plans` keeps its fetch of 2026-12-23 (below). `ca_on_aggregate_inactive` is stored whole and not published |
| M9 | A correction to one record, committed to a Hugging Face dataset, is checked and reported by the next run, with no merge | `errata` 1.1 to 3.11 | `openspec/specs/{errata,landing}` | **DONE 2026-12-24**, archived and audited; the audit's findings are group 3 | `test_errata.py`. ADR 0010. Applying errata is `errata-application`, on hold with the mapping layer. For the owner to try, since it needs an account: editing the list in Data Studio |
| M10 | Every catalogue entry has a kind that reads it, or says why it is not read | `source-coverage` 1.1 to 5.1 | `openspec/specs/{cards,harness,landing}` | **PASSED** 2026-12-24: independent audits at `dadafaf7`, `57b6a917` and `79796e50`, their findings put right, then the architect's drift check | `test_catalogue_reasons.py`: an entry says the day it was read, or that it never was and what the last try got, or what it waits for, or why it is never fetched. It proves what each entry says, not that a service answers today: that is `check`, one source at a time |
| M11 | A fetch can be left to run unattended: damage on disk, a full scratch, a kill or a cancel at a bad moment costs its own unit or source | `fetch-integrity` 1.1 to 6.5 | `openspec/specs/landing` | **DONE 2026-12-24**, archived | `test_fetch_integrity.py`: each defect of the audit at `3796278d` failed there first. The architect's rulings on what was left open are built (group 6): a damaged stored body is fetched again and put back, and a state that ends two runs with nothing finished is discarded |
| M12 | Both datasets are published, with one standard card for each source and each shared table | `standard-cards` 1.1 to 1.7 | `openspec/specs/cards` | **OPEN** | what is left is in `openspec/changes/standard-cards/tasks.md` |
| M13 | How the source layer works can be read, with drawings, and cannot fall behind the code | `living-docs` 1.1 to 1.4 | `openspec/specs/documentation` | **DONE 2026-12-28**, archived | `test_guide.py`; [the guide](../../guide/README.md) |
| M14 | Anyone can read how minetl works and look a source up, on a website that checks and publishes itself | `docs-site` 1.1 to 1.7 | `openspec/specs/documentation` | **DONE 2026-12-28**, archived | `npm run look`; https://drksci.github.io/minetl/ |

**Layer 1 is closed: the architect's statement, 2026-12-25.** Every task of it is ticked by a check that was run. The
gate passed on `98217d28`, 2,042 tests. What was run on the real store with that code is in
[the measurements of that day](https://github.com/drksci/minetl/blob/cf023cc2/docs/minetl/rebuild/MEASUREMENTS.md). Its requirements are in force in `openspec/specs/`, and each difference from the
design is a row of the table below. A source is fetched as served, stored, decoded into its own tables and asked again
when it is due, with nobody watching; one that fails says why and costs no other source.

Closed does not mean that all is loaded or published, nor that a run is scheduled:

- 343 sources are stored and 158 entries are not filled, each with its reason. Four sources of raster windows are stored
  in part, and a run goes on with them. A fetch of three sources last failed at the publisher, and is tried again.
- The public datasets are behind the store until M12: the owner wants both layers published (D180), so an ordinary `run`
  does it. `ca_on_aggregate_inactive` is public with 1,281 of its 2,802 rows until then.
- `status` says `failing` of `site` and of `au_qld_gsq_report_files`, and `waiting` of `publish`: rows that a publishing run
  of 2026-12-23 (UTC) left, which the next one clears or repeats.
- A source that the Hub never takes holds back those of its own commit, and two such commits in a row hold back what
  comes after (`closing-run`, accepted).

**What the check against the code found, 2026-12-24** (each requirement and ticked task of four changes, the code and its
test opened; counts are of the text as it stood before it was corrected):

| Change | Requirements | True | Partly | Stale | Untrue | Removed by ruling | Ticked tasks: true, of all |
|---|---|---|---|---|---|---|---|
| `s1-first-table` | 20 | 1 | 9 | 4 | 5 | 1 | 7 of 21 |
| `browser-access` | 6 | 3 | 3 | 0 | 0 | 0 | 2 of 3 |
| `source-metadata` | 4 | 3 | 1 | 0 | 0 | 0 | 4 of 4 |
| `named-values` | 1 | 0 | 1 | 0 | 0 | 0 | 1 of 1 |

Most of "partly" and "stale" was text that the code had outgrown, and is corrected. What was wrong in the code was
`source-layer-defects`, now built and archived.

**The drift check, at every milestone and before a layer closes.** The architect reads what was built against
`openspec/config.yaml` (the owner's decisions), [the guide](../../guide/README.md), and the specs of the
milestone, with the framework's skill loaded, and writes the result here: each difference is either put right, or
written into the spec with the owner's agreement, or listed below as open. A milestone with an unlisted difference
is not passed.

| Drift from the design as first agreed | Found | State |
|---|---|---|
| Fetching was built outside CocoIndex (ADR 0001); the owner intended connectors as CocoIndex custom sources | 2026-12-24 | closed 2026-12-24: `cocoindex-sources` (ADR 0009), archived; M7 |
| Work ran past the layer the owner approved (mapping, cards, text, links, app tables) | 2026-12-24 | stopped; held for the owner |
| `openspec/specs/` was empty: no change was ever archived, and the design lived in PLAN.md and a sprint table | 2026-12-24 | put right. What is archived: `ls openspec/changes/archive`. What is in force: `grep -c "^### Requirement" openspec/specs/*/spec.md` |
| The browser step of the access ladder (D83) was left out of the rebuild's client | 2026-12-24 | put right (#314) |
| Source health on the cards, promised in PLAN.md section 2, was not built; no table of connector kinds | 2026-12-24 | put right (#316) |
| Values with a meaning typed as bare strings | 2026-12-24 | put right (#320) for the values `named-values` 1.1 lists; column names, facet names and option keys, which the rule in `AGENTS.md` also names, are not converted |
| `s1-first-table` promised what was not in the code: a harness, record schemas, a cell state, sorted compaction, keys by range | 2026-12-24 | put right: the text says what is built, layer 2 is `mapping-as-built`, the harness is specified anew in `source-coverage`, record schemas are deleted (the owner's ruling) |
| Settings a source accepts and nothing reads (`backoff.pause_s`, three of `limits`), and request and retry counts always published as 0 | 2026-12-24 | put right (#345) |
| The pause of a host is not kept from one source to the next | 2026-12-24 | put right (#345): one `Pace` for a command, which the browser's requests keep too |
| Four catalogue entries whose `blocked` mark, or lack of one, contradicts their probe note | 2026-12-24 | put right: `test_catalogue_reasons.py` holds the mark to the note |
| "Records added at the end change at most two pages" cannot hold for a service that states its total in every page (`ckan`, and any WFS or OGC API that does): growth changes every page, so all are stored again | 2026-12-24 | the text says so (`openspec/specs/landing`, "Stable unit keys"); ruled by the architect, 2026-12-24: stored as served, a known cost (`cocoindex-sources`, design section 1) |
| `wfs` was widened in code the frozen pipeline shares (`source-coverage` 3.3), and no table said so | 2026-12-24 | admitted: a held row below. The stored fetches of 2026-12-22 and 2026-12-23 of the 10 live `wfs` entries that have one were counted: all 376,132 features have an id of their own, and every page and hits answer gives the count. `au_sa_mindep`, the eleventh, has no stored fetch, and `publish.yaml` leaves it out of the live edition |
| Kept in the run history (`runs.jsonl`) and not in the snapshots: when a source may be tried again, the publisher's last change marker, and the licence text last heard. PLAN.md section 2 and ADR 0002 say that a run needs only what is published. Without that file every source is fetched whole once more, a licence that changed meanwhile is taken as first heard, and nothing else is lost | 2026-12-25 | open: right for one machine; to settle before a second machine runs |
| Commits hold whole snapshots, after 10 minutes, 99 files or 3 GB; PLAN.md 2b has a commit every 64 units, 256 MB or 5 minutes, of unfinished snapshots too. A killed run loses no body: those of an unfinished fetch wait in the work folder, the others in the store | 2026-12-25 | open: accepted by the architect for one machine, as the row above |
| Scratch is capped at 2 GB for each fetch, four at once, and not at one figure for the machine or by the free disk. The work folder is trimmed when a run starts, not when it ends | 2026-12-25 | put right in part (`closing-run`): a run starts only with twice what the four may hold free, about 17 GB |
| A changed licence text does not hold a source; `minetl withdraw` does not exist | 2026-12-25 | put right (`source-upkeep`): a hold where the publisher's own answers state a licence, and `withdraw <source> --reason … --confirm`. A licence stated only on a web page is not watched |
| A source table did not say its CRS, its key, a hash of each row or the publisher's words for its columns | 2026-12-28 | put right in the code (`table-identity`). The published tables get it at the next `run`, which decodes every source once from the stored bodies, asks no publisher for it and uploads each table once |
| The run history is not cut to 90 days | 2026-12-25 | open: nothing is due yet. Its oldest row is of 2026-12-22, so the first is too old on 2027-03-22 |
| Files of a partition are joined by pyarrow, not DuckDB | 2026-12-25 | accepted by the architect: one library fewer, and the plan names pyarrow as the way back |
| `au_qld_gsq_reports` (1.9 GB) is fetched whole whenever one record changed. CKAN can be asked for the records with a newer `metadata_modified`, with its count to notice deletions | 2026-12-23 | open: works, and costs the publisher more than it has to |
| No container image. The owner's decision is that one OCI image runs everywhere | 2026-12-25 | open: nothing runs outside the iMac yet. To build before anything does |
| Designed and not built: source parameters from SQL (section 8), storage mode for each resource, `setup`, `plan`, alerts, leases, spans | 2026-12-24 | held for the owner; none is needed by layer 1 today |

**Two ticks in the archive that were wrong.** `source-layer-defects` ticks 5.7 and 7.3, and part of each was not built. A
version of a kind's reader is CocoIndex's own `version=`, and belongs to `cocoindex-sources` 2.1. Canonical JSON is
still written in more than one form: the row in "Held, and waiting" names when that is settled. The archive is not edited.

Built and passing but **not** a milestone of this layer, because the owner has not approved the layer they belong to:
`mapping-as-built` (`statement`, `site`, the side by side).

**What state each source is in is said by the data.** No entry or connector is removed because a source does not work: the published table `catalog_source` carries its `state` and `state_reason`, from the same code as `status` (`source-metadata` 1.1). The sources that cannot work yet, and why, are that table filtered, not a list kept by hand.

**Whether a kind of source works is said by the tests.** `tests/minetl/rebuild/test_adapter_kinds.py` runs the adapter
contract suite on a recorded body for each registered kind, and fails when a kind has neither that nor a written
reason; the table by kind is in [the guide](../../guide/connectors.md#tests). `status` says why a single source cannot work. How much has been fetched is the run's
business and is not a measure of anything here.

## Publisher breakage seen

What a publisher's server did that our side cannot mend. Nothing is changed for it; the next `run` asks again.

| Source | Seen | What |
|---|---|---|
| `au_qld_gsq_maps`, and any search of the same portal | 2026-12-23 22:49 UTC | `geoscience.data.qld.gov.au/api/3/action/package_search` answered HTTP 200 with a web page (`text/html`), not JSON, to our client and to headless Chrome alike |
| `au_sa_mindep` | 2026-12-22 to 2026-12-24 | `services.sarig.sa.gov.au` resets the connection or lets it time out, to our client and to headless Chrome alike, while a control site passes. The entry is held for the live edition, so it is said here and not there |
| `eu_egdi_mines` | 2026-12-24 | after 32,000 of 62,409 features, ordered by `hidden_id`, a page comes short and says that it is the last. The feature at position 32,492 cannot be had: asked for alone the answer is empty, and its neighbours are served. GML leaves out 3 of the 2,000 from 32,000. No feature is passed over, so nothing is stored |
| `us_ky_eec_mine_permits` | 2026-12-23 and 2026-12-24 | every row of attributes arrives; a query with geometry fails with a server error, for one row alone too, as Esri JSON (error 500) and as GeoJSON in EPSG:4326 (a web page) |
| `ca_on_aggregate_inactive` | 2026-12-23 and 2026-12-24 | counts 2,802 rows and gives 1,281 when geometry is asked for, at any page size, without saying that any are missing. Without geometry all 2,802 come. A window of ids comes back short in silence too. Read as `gappy`, with short windows halved, all rows come and 6 have no geometry. Fetched again on 2026-12-24 (15:23 UTC): the stored table holds the 2,802. The published one holds the 1,281 until the source is next published |
| `gb_bgs_mine_plans` | 2026-12-24 | the host reset connections, let them time out and answered HTTP 504. The store holds the whole fetch of 2026-12-23, 131,768 rows, the publisher's own count, and `check` read the service on 2026-12-24; what failed is the fetch after it, which the next `run` takes up |

## Held, and waiting for the owner

| What | Why | Asked |
|---|---|---|
| Source parameters worked out by SQL (PLAN.md section 8) and a storage mode for each resource of one source | designed in PLAN.md, never built; no source needs either today. A mode for each source is built (`source-coverage`) | 2026-12-24 |
| Rename the `wfs` options `sort_by` to `order_by`, `output_format` to `format` and `cql_filter` to `where` | the current pipeline's live edition reads 10 `wfs` sources through the same model: a rename would change their entry hash and ask their publishers again, and no alias is kept (D174). To do when its fetches stop; `test_option_names.py` names the three | at the cutover |
| Delete `src/minetl/connectors/mirrored.py` and import those names from `contracts` | the current pipeline imports `connectors`, and its tests forbid live code from naming `contracts` (`openspec/changes/archive/2026-12-24-source-coverage/design.md`, section 1). Until then a test holds the repeated enums equal to those of `contracts` | at the cutover |
| Delete `Unit.cached` and what the kinds set it to | the current pipeline resumes a fetch by it, through `bridge.py` and `drive.walk`; the rebuild resumes in the engine. `test_connector_contract.py::test_the_rebuild_reads_nothing_of_the_frozen_pipelines_page_cache` holds that nothing above the kinds reads it | at the cutover |
| Delete `Fetched.answer` and what the kinds give in it | as the row above: it is what the page cache keeps. The same test holds it | at the cutover |
| Delete `src/minetl/connectors/pagecache.py` (`DirPageCache`), the `PageCache` protocol, `Want.cache` and the branch of `drive._fetched` that reads it | only `sources/extract.py` and `sources/ingest.py` make one. The same test holds it | at the cutover |
| Delete `src/minetl/connectors/bridge.py`: `Bridged`, the base class of `Kind`, the `limit` of `registry.build` and the `Connector` protocol it answers | the current pipeline calls `pages`, `decode`, `probe` and `cache` on a connector, and `sources/extract.py` passes the `limit`; the rebuild does neither. `test_connector_contract.py::test_landing_runner_harness_and_the_kinds_do_not_import_the_bridge` and `::test_a_source_is_landed_and_parsed_without_the_bridge` hold that | at the cutover |
| Delete `tests/minetl/rebuild/live_entries.json` and `test_live_entries.py`, and give the entries it names `verified` with its day, which the file holds for them now. `au_sa_mindep` gets `verified: false`: its note says that it was not read, and the entry has no mark that says so | the file holds the entry hash and the request hash of each entry the current pipeline reads, and any edit to such an entry changes its hash (D172). `test_live_entries.py::test_no_entry_of_the_live_pipeline_has_changed` | at the cutover |
| Delete `ScriptBrowser` in `services/browser.py` and `scripts/browser_fetch.mjs` | only `jobs/wiring.py` uses them; the rebuild has `SessionBrowser`. `test_connector_shared.py::test_no_package_of_the_rebuild_imports_or_calls_the_capture_code` holds that | at the cutover |
| The `wfs` kind accepts features with no ids, and hits with no count, for both pipelines; the current pipeline used to fail with a changed shape. Nothing is deleted at the cutover: the row goes | the code is shared. None of the 10 `wfs` sources the live edition reads does either (the drift table above). `test_adapter_wfs.py::test_features_without_an_id_are_rows_in_the_order_served_with_no_row_key`, `::test_hits_with_no_count_leave_it_unknown_and_paging_still_reaches_the_end` | at the cutover |
| One form of canonical JSON. `wfs` and `stac` each write their own, one escaping characters outside ASCII and the other not, and `landing/connector.py` hashes a request over a third | one form changes stored bytes, and the third changes stored request hashes, so every source would be fetched again. A change of its own. What it waited for, `cocoindex-sources` 4.3, is done | with the next change that has every source fetched again, or at the cutover |
| Add `tile_list: tileList.txt` to the options of `xx_copernicus_dem_glo30` | the live edition reads this entry for its terrain captures, and its entry hashes are frozen (D172). The kind is proven on a copy of the catalogue; until then the entry's state is `waiting`, with that reason. It is the one entry of its kind, so `cog_grid` has no pin until then (`test_adapter_kinds.py`, `NO_PIN`). At the cutover `Traits.needs_option` goes too; `test_connector_shared.py::test_what_is_held_for_one_frozen_source_goes_with_the_frozen_pipeline` fails when it is time | at the cutover |
| Always read the attributes of XML elements, and delete the `file` option `attributes` | the XML reader drops them, which leaves out part of what `au_qld_heritage_register` serves. The live edition reads that source through the same code, so its table is held (D172); an entry that needs its attributes sets the option. The same test as the row above fails when it is time | at the cutover |
| Delete the capture code: in `arcgis_image.py` `items_at`, `export`, `export_box`, `window_bbox`, `Window` and `Export`, with the options `study_area`, `window_m`, `derive`, `lidar_max_res_m` and `views`, and on `arcgis_image` itself `item_max_res_m` and `item_pick`; in `cog_grid.py` all that reads a cell; in `ports.py` `ViewOptions` and `ViewedOptions`. `picked`, `item_of`, `ItemOptions` and `export_params` stay: `arcgis_image_windows` uses them. It and `cog_grid_files` replace the rest | the current pipeline's terrain and view captures call it; the rebuild does not. `test_connector_shared.py::test_no_package_of_the_rebuild_imports_or_calls_the_capture_code` holds that | at the cutover |
| Build an entry in one place. `runner/catalogue.py` (`_with_envelopes`, `_entry`) repeats `sources/catalogue.py` (`_with_envelopes`, `load_entry`), which reads every country's file again for each entry and gives a study area's boxes to the kind `arcgis` alone | `sources/` is frozen (D172), so the shared part cannot be taken out of it. `test_catalogue_load.py::test_an_entry_is_what_load_entry_returns` holds the two equal, faults and study areas included | at the cutover |
| Move `LocalObjectStore` out of `publish/stores.py`, which `runner/__main__.py` imports | `publish/` belongs to the current pipeline, which imports it from there. `test_connector_shared.py::test_the_rebuild_takes_one_module_of_the_frozen_publisher` holds that it is the only one | at the cutover |
| Split `runner/cycle.py`: it runs layer 1 (fetch, decode, publish the sources) and also the facets and column holds of the layers above | their design is not approved, so where to cut is not known. `test_connector_shared.py::test_the_run_reaches_above_layer_1_by_these_modules_alone` holds what it reaches | when those layers are approved |
| What comes after layer 1 | the unify layer, then what stands on it. The owner accepted the inference design (C1 to C12, and its one bespoke part) on 2026-12-28; it waits for the layers below it | 2026-12-28 |
| A scheduled `run` | the lead decides scheduled jobs (`AGENTS.md`, "Live systems"); the daily run is specified in `unattended-runs`, which the owner paused until Unify is done | after Unify |
| `mx_sgm_geoinfomex` and the other refused sources | a block stands unless the owner decides (D175) | at the cutover |

## A pull request, from task to merge

1. The task belongs to an approved OpenSpec change, with the files it owns and the check that proves it.
2. One worker, one branch, one worktree on the iMac. It changes code, tests, the spec text and these documents together.
3. The lead reads the diff against the spec, then runs the whole fast tier on the merged tree (`gate`, below). A test
   is changed only when the design changed, and the pull request says so.
   A change to documents only (the guide, its site, the specs, and `minetl.runner.guide` that writes parts of the guide) does
   not run the gate: the tests of the guide, `openspec validate` and the site's build are enough (owner, 2026-12-29).
4. Merge. If it changes a state above, this page changes in the same merge.
5. At the end of a sprint the lead runs the milestone on the real store and the architect reviews; then the rung closes.

## What every worker is told

- Read `AGENTS.md`, `openspec/config.yaml`, the row and the tasks, their design and spec, then the code. Follow the
  repository's instructions only.
- The simplest thing that works; delete what is replaced; no aliases, no migration. Source data is never altered.
  No Hugging Face call. Other repositories are frozen: do not read or change them. No secrets; counts, not rows.
- Stay in the files of the row. If another is needed, say so and stop on that point.
- Never change a test to make it pass; list each test whose promise a ruling changed. Ruff and pyright clean on the
  files changed; `openspec validate --all --strict` clean. Tick only what a test proves.
- If a ruling is wrong or cannot be built as written, stop on that point, go on with the rest, and report at once.
- End with a short report: pull request, each task with the test that proves it, counts, and anything that failed
  or took too long with its cause and smallest fix.

## The iMac (`ssh home-imac-01`)

| For | Command or place |
|---|---|
| One heavy command at a time | `~/bin/imac-build <command>` for every pytest, pyright and store build; a network wait never holds it |
| The shared environment | `~/minetl-runs/rebuild/.venv` with `PYTHONPATH=src`; not changed by a worker |
| The test disk | `/Volumes/minetl-test`, a RAM disk for `TMPDIR`: the machine waits on its disk, and with it the fast tier takes 11 s in place of 108 s. It is gone after a restart; make it again with `diskutil partitionDisk $(hdiutil attach -nomount ram://6291456 \| tr -d ' \t') GPT APFS minetl-test 0`. It has to be APFS (HFS+ keeps file times to the second, so a quick second change goes unseen) and 3 GB (a rehearsal refuses a disk with under 1 GB free) |
| A worker's checkout | a git worktree `~/minetl-runs/w-<task>` from `origin/main`; `TMPDIR` under `/Volumes/minetl-test` |
| The gate | `~/bin/imac-build bash ~/minetl-runs/tools/gate-apfs.sh <pr>…`: the fast tier on `main` merged with those pull requests, in four parts, about 3 minutes; `main` in place of a number gates `main` alone. It exits 0 only when every part ran to its end and passed, and its last line is `GATE PASSED` or `GATE FAILED`: merge on nothing else. A part still running after 15 minutes is stopped and fails. The tests of the real browser are skipped unless it is started with `PATH=$HOME/.local/node/bin:$PATH NODE_PATH=$HOME/minetl-runs/tools/browser/node_modules` |
| OpenSpec | `PATH=$HOME/.local/node/bin:$PATH; npm ci && npx --no -- openspec validate --all --strict` |
| The real store | `~/minetl-runs/source` (`code` a checkout of `main`, `store`, `work`, `logs`); `bash ~/minetl-runs/source/run.sh <command>` runs `python -m minetl.runner` on it and reads the token itself |
| The frozen edition | `~/minetl-runs/rebuild-baseline/` (edition 13 and 12), for the comparisons of CUTOVER.md |
| The live edition's job | launchd `space.drksci.minetl-edition` is not loaded (seen 2026-12-24); only the owner loads it. Its clone, `~/minetl-runs/minetl`, is at `1ff4b487` (`git rev-list --count 1ff4b487..origin/main` says how far behind), and its environment has neither OWSLib nor pystac until its own `uv run --frozen` next syncs it |
| Not to be touched | `~/minetl-runs/{home,home-edition,edition-state,minetl}` and `~/prospect-atlas`: the old pipeline |

A `run` on the real store is started by hand, detached, and left: nobody watches it, and a kill is safe.

## The tests the gate leaves out

The gate runs pytest with its default, `-m 'not slow and not live'` (`pyproject.toml`). **The lead runs the slow tests once
before a milestone is passed**, on `main`, and records the result: a slow test that errors is seen by nobody otherwise.

```bash
cd <worktree of main> && PYTHONPATH=src TMPDIR=/Volumes/minetl-test/<name> MINETL_BASELINE=$HOME/minetl-runs/rebuild-baseline \
  ~/bin/imac-build ~/minetl-runs/rebuild/.venv/bin/python -m pytest -q -s -rs -m slow -p no:cacheprovider tests/minetl
```

| Left out | What it holds |
|---|---|
| `rebuild/test_cycle.py`, two tests | memory with ten sources against one, fetching and decoding: at most 20% more |
| `rebuild/test_run.py`, two tests | a changed page reruns only what depends on it; published rows are reused when the engine's state is lost |
| `test_dossier_e2e.py` | one site through every stage of the current pipeline |
| `rebuild/test_side_by_side.py` | the rows of the frozen edition; skipped without `MINETL_BASELINE` |
| `rebuild/test_large_bodies.py`, one test | the pinned Access database; skipped without `MINETL_ACCESS_PIN` and mdbtools, which the iMac does not have |
| `test_minetl_arcgis_live.py` (`live`) | asks a publisher; not part of this run |

## The design check at every gate

Asked for by the owner, 2026-12-24. The lead asks each worker, and checks the diff itself, before a branch merges:

- **Nothing repetitive.** A step done the same way for many entries or kinds is one function, one parametrised test
  or one reviewed script, not the same edit made by hand many times.
- **Nothing duplicated.** Search before writing. Logic lives once, in the base or a shared helper; a second copy is
  moved, not kept. Give the result of a duplicate check over the changed packages.
- **One pattern.** Every connector kind, producer and command has the same shape as its siblings, with only its own
  particulars inside. A branch on a kind's name outside that kind's module is a defect.
- **Nothing a library in the project already does.**
- **No sprawl.** A change adds the fewest files, modules, options and commands that do the job, and deletes what it
  replaces in the same change. A new module, option or command says in the pull request why an existing one would not do.
- **No debt in the end state.** Nothing is left "for later" in the code: no second copy, shim, flag, unused setting or
  commented-out path. The one exception is what the frozen pipeline forces until the cutover. Each such item is a row of
  "Held, and waiting" above, with the test that holds it and what is deleted at the cutover; anything not in that
  table is a defect.

What is found is fixed before the merge or named as a task. The lead's report gives the evidence.
