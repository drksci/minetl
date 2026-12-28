# Sprints

> **On hold, 2026-12-24.** The owner approved only the first layer (sources into tables). Sprints 2 to 4 below were
> planned and partly built without that approval. Nothing here is a task until its layer is approved in
> [OPERATING.md](OPERATING.md) and written as an OpenSpec change.

The remaining work of the rebuild as four sprints. Written 2026-12-23 by the architect (Fable) and changed by the
review of sprint 2: **the rebuild is live** is sprint 3's milestone, **ready to cut over** is sprint 4's, and what
neither needs is listed under "After the cutover". All work is in `drksci/minetl`.

**Frozen (owner, 2026-12-23):** `drksci/prospect` and every other repository, until the rebuild is live and cut
over. The cutover comes after sprint 4 and only the owner starts it.

**How a sprint runs.** Opus leads: it starts Sonnet workers from the task table, merges, and reviews at the end.
Fable then does the architecture review and adjusts the next sprint. A milestone is a command and what it prints,
never how much data has landed. Nobody watches a run: a run that needs a hand is a defect, fixed with a test.

**Rules for every sprint**

- **One milestone at a time, closed before the next is built on** (owner, 2026-12-24). A sprint is closed when every
  task of its changes is ticked by a check that was run, its milestone's commands have been run on the real store and
  what they printed is in [MEASUREMENTS.md](MEASUREMENTS.md), and the architect has reviewed it. Until then no work of
  a later sprint is merged and no worker is started on one. An open item is finished or moved out by a written
  ruling; it is never left behind. **State, 2026-12-24:** sprints 1 and 2 are being closed in that order; sprint 3's
  merged work stands but its milestone has not been run; sprint 4 is on hold, with one pull request (the adaptor,
  task 4.0) held unmerged.
- A worker owns the files in its row and touches no others. If it needs one, it says so and stops.
- At most three workers at once (four cores). While working, a worker runs its own test files only. The fast tier
  runs once a pull request, one run at a time, on the RAM disk of [OPERATING.md](OPERATING.md#the-imac-ssh-home-imac-01) (108 s becomes 11 s).
- Merges that touch `catalog/`, `connectors`, `core`, `services`, `sources` or `jobs` start a live build of about
  100 minutes. They wait for the sprint's one batch and go in back to back. Everything else merges when reviewed.
- Opus reviews each pull request against its spec and runs the milestone. Fable reviews the sprint: the seams, the
  peer test (PLAN.md section 1b), what to cut, and the next sprint's tasks.
- **Whoever leads or reviews reads the design first, not a summary of it:** [PLAN.md](PLAN.md) sections 1 to 6 and
  17, [NAMING.md](NAMING.md), `openspec/config.yaml` and this file, at the start of a session and again after a
  handover. A plan or ruling names the owner decisions of `openspec/config.yaml` and PLAN.md section 17 it touches,
  and one that contradicts a decision goes to the owner before any work starts on it.
- **Done means proven to work, never an amount of data.** A source kind is done when its adapter passes the contract
  suite and `check` passes on one live source of that kind; the rest is the run's business. Reports to the owner
  name what cannot work yet and why (no reader, changed shape, blocked), not how much has landed.
- **The architecture review covers every package the sprint changed,** `landing` and the connectors included, and
  says which of them it did not read. A package nobody has reviewed against its spec is listed as such in the
  sprint's close, not passed over.

## Sprint 1: it runs itself

**Goal.** One command brings both public datasets up to date and recovers from being killed, with no one helping.
Closes S1 and S7. S2 closes in sprint 2, with task 2.5 (review, below).

**Milestone** (iMac, real store, commands in [README.md](README.md)):
```sh
python -m minetl.runner run       # killed after ten minutes, started again, then left alone
python -m minetl.runner status    # exit 0; or exit 1 and every line names a command or the next try
python -m minetl.runner verify    # both datasets read back with no token
```

**Stop point.** `openspec list` no longer shows S1, S2 or S7. If the real-store run needed any step by hand, that
step is a failing test and a fix before sprint 2 starts. The run is checked once, by `status`, when it has exited.

| Id | What | Files owned | After | Model | Verified by | Time |
|---|---|---|---|---|---|---|
| 1.1 | Close S7 (#271): two mappings, the `status` error, the real-store test | `openspec/changes/s7-*`, `engine/app.py`, `runner/status.py`, `test_recovery.py`, two files in `catalog/mappings/`, `MEASUREMENTS.md` | | Opus, running | S7 tasks D.1 to D.3 | running |
| 1.2 | Readers for GML-only WFS, zipped shapefile and geodatabase, KML (`readers-2`) | `src/minetl/connectors/**`, `tests/minetl/rebuild/test_adapter_*` | | Sonnet, running | the adapter contract suite for each reader; `status` counts fewer `no reader` | running |
| 1.3 | Close S2 (`s2-close`): audit, the `catalog_*` tables, cards | `openspec/changes/s2-*`, `src/minetl/cards/**`, `runner/card.py`, `runner/facet_card.py` | | Sonnet, running | S2 tasks, on a folder store | running |
| 1.4 | `discover` (#262): rebase, fast tier, merge | `runner/discover.py`, `test_discover.py`, one command in `runner/__main__.py` | | Sonnet | fast tier passes | 30 min |
| 1.5 | The catalogue is parsed once a run; `status` is quick | `runner/catalogue.py`, a new `test_catalogue_load.py` | 1.1 | Sonnet | a test counts one read a YAML file; `status --offline` on the real catalogue under 5 s, in `MEASUREMENTS.md` | 45 min |
| 1.6 | S2 task 1.3: one live commit to a scratch dataset, one with a stale parent (decision 1) | one line of the S2 design | 1.3 | Opus | the Hub's exception is recorded; the scratch dataset is gone | 15 min |
| 1.7 | Close: tick S1 6.3 from the full run in #271, archive S1 now and S7 after 1.8, bring `README.md` up to date | `openspec/**`, `README.md` | all | Opus | `openspec validate --all --strict` | 30 min |
| 1.8 | From the review: the store holds the run history and the lock; the dataset is read once a run; `status` says what it did not; the cuts (S7 group E) | `runner/fill.py`, `runner/cycle.py`, `runner/status.py`, `runner/holds.py`, `runner/publish.py`, `runner/__main__.py` but the `add` command, in `runner/run.py` the `pins` parameter and the memory check, in `runner/publish_facets.py` the `infos` and `dry_run` parameters, `test_cycle.py`, `test_fill.py`, `test_publish.py`, `test_recovery.py`, `test_catalogue_load.py`, `README.md` (the commands) | #277 merged | Sonnet; Opus reviews | S7 tasks E.1 to E.7; the strict xfail of `test_catalogue_load.py` passes and loses its mark | 2.5 h |

**Parallel:** 1.1 to 1.4 now. 1.5 waits for 1.1, 1.6 for 1.3 and the owner.
**The batch:** #271, `s2-close`, `readers-2`, in that order, at the end.
**Architect's ruling on #271:** accept the 14 empty `statement` files. A file a mapped source is what records the
columns its mapping read (the column hold), and no site id moves. No code; D174 covers the replaced files.
**Opus reviews:** each pull request; the milestone. **Fable reviews:** the cycle and holds as built against the S7
design, the publisher port, and whether `status` alone would have told yesterday's agents what to do.

### Review of sprint 1 (Fable, 2026-12-23, code at `24c7b229`)

**Verdict: not closed.** The cycle, the holds and the port are sound and the kill on the real store was repaired with
no help. Three things are missing:

1. The run's outcome. It has not reached the 241 first fetches or the facets. `status` once when it has exited, then
   `verify`, both into `MEASUREMENTS.md`.
2. The step done by hand. On 2026-12-23 the history was in two folders and was joined by hand. The stop point makes
   that a failing test and a fix: task 1.8 (finding 1). Tasks 2.0 and 2.3 carry on, since neither fetches nor
   publishes; sprint 2's batch and milestone wait for 1.8.
3. S2 is not done as written. Its three open requirements are restated here (rulings 1 and 2); what the owner added
   and nobody built is task 2.5.

**The cycle and the holds against the S7 design.** As designed, with three differences. The facets are built after
every pass, not only when a source that feeds one changed (`cycle.py:369`); the engine skips the steps, so this is
accepted, but see finding 9. Every stored source is published one call at a time at the start (finding 2). The
design's "decoding one source at a time bounds memory to one source" is not true of `site` (ruling 1). The holds are
recomputed and never stored, as designed.

**The publisher port.** It holds: two backends, both used every day (the Hub; every test and `run --rehearse`), and
`Stale` is confirmed against the live Hub. Two notes. The seam was to hold the idempotent write, and that half is not
in the port: `publish.py:122-161` and `publish_facets.py:125-128,204` each decide for themselves whether a file is
already published (finding 11). `read` has one user outside the tests (`publish_facets.py:264`), which `fetch` serves.

**Would `status` alone have told the agents of 2026-12-23 what to do?** Two of four times.

| What needed a person | Did `status` say it | Now |
|---|---|---|
| The history was in two folders | No. It said `due 282`, 42 of them stored | finding 1 |
| Two mappings could not be read | Not then; now it names the key and the file (`cycle.py:123-135`) | built |
| The machine ran out of memory | No | ruling 1 |
| A run was already working | Only by starting a second one | finding 3 |

**Findings**, ranked. Lines are of `src/minetl/` at `24c7b229`.

| # | Finding | Where | Why it matters | Smallest fix | When |
|---|---|---|---|---|---|
| 1 | The run history and the lock are in the work folder, which a flag names and whose default is the current folder | `runner/__main__.py:117,142`, `runner/fill.py:54-97` | A `run` typed without `--work` has an empty history: every stored source is `due  never fetched` and is fetched whole, 339 publishers' listings after this run. It also takes another lock, so two runs can write one store. The history is the one file a run cannot make again, and it lies beside the folders a run trims | `runs.jsonl` and the lock are in the store's root. The work folder holds only what can be made again. The lead moves the file once; no code looks in the old place | before sprint 2's facets (1.8) |
| 2 | At its start a run publishes each stored source in a call of its own | `runner/cycle.py:377-379,225-234`, `runner/publish.py:269-286`, `runner/hub.py:43-54`, `sources/catalogue.py:151` | Each call parses every source file (0.7 s) and asks the Hub four things, one of them the whole file list. With 98 sources that is about 400 requests and 70 s of YAML before anything is done; it is why the run was "still working through the stored sources" at 8 min 22 s. With 339 it is about 1,400 requests in the first minutes. Whether the Hub slows a client at that rate is not confirmed | `publish` is called once for every stored source; it keeps the head and the file list and reads them again only after its own commit or a `Stale`. The cycle loads the source infos once and hands them to `publish`, `publish_facets` and `card_and_clear` | before sprint 2's facets (1.8) |
| 3 | `status` calls a stored source with no run row `due  never fetched`, says nothing of a run that is working, sends a person with a column hold to `--accept` before the mapping, and offers `check <source>` for a failed publish | `runner/status.py:59,73,99-100`, `runner/holds.py:98`, `runner/__main__.py:94-109` | `land` without `--units` stores a whole snapshot and writes no row, so the next run fetches it again (`au_qld_gsq_reports` today). `check` asks the publisher, who has nothing to do with a commit that was refused | The state is read from the snapshot before `never fetched` is said. `land` requires `--units`. One line when the store's lock is held. The hold's message names the mapping file. `check` is offered for a decode failure only | before sprint 2's facets (1.8) |
| 4 | A catalogue without `facets.yaml` publishes cards with no text | `runner/catalog_tables.py:138-140,383` | A rule of production was loosened for the test catalogues, and sprint 2 adds four facets whose text is the check | Ruling 2 | before sprint 2's facets (2.5) |
| 5 | Memory grows with one source and with all statements | `runner/run.py:234-238,304-312`, `producers/site.py:60-62`, `engine/app.py:126-148` | Ruling 1 | Ruling 1 | in sprint 2 (1.8; 2.1 and 2.2) |
| 6 | Two parts of one partition cannot be in one engine; `site` keeps a folder the other producers are put inside | `engine/app.py:178-179`; #277 `runner/run.py` (`derive`) | 2.1 needs a step a part. The folder is a special case kept to save a rebuild that costs nothing: published rows are reused by input hash | Sprint 2, task 2.0 | in sprint 2 (2.0) |
| 7 | `check` decodes a whole zipped shapefile or geodatabase to keep one row | `connectors/ogr.py:73`, `connectors/file.py:208` | 1.31 GB for one source (#274), and `add` runs `check` on every draft | The sample's limit reaches `read_arrow(max_features=…)`; the `file` reader takes no limit today | in sprint 2 (2.6, in the batch) |
| 8 | Things with one user or none | ruling 7 | | Ruling 7 | in sprint 2 (1.8) |
| 9 | The catalogue tables are measured again at every `publish_facets` call, outside the engine | `runner/publish_facets.py:189`, `runner/catalog_tables.py:190-228` | At least twice a run, over every column of every facet file, also when nothing changed; `calls=0` does not see it | None yet. The lead times the second `run` of sprint 2's milestone; over 30 s, the tables become the last declared producer | later |
| 10 | A source's decode is keyed by its whole entry | `runner/run.py:174`, `runner/catalogue.py:150`, `runner/compact.py:55`, `runner/run.py:206-223` | Ruling 5 | Ruling 5 | later |
| 11 | "Is this file already published" is written twice | `runner/publish.py:122-161`, `runner/publish_facets.py:125-128,204` | The publisher seam was to hold it once | One function beside the port | later (final review) |
| 12 | A run row's peak memory is the process's so far, in bytes on macOS and kilobytes on Linux | `runner/fill.py:380` | Wrong by 1,024 on the first runner that is not a Mac | Divide by platform, or leave the column null | later |
| 13 | Any GDAL warning is written beside every null geometry; a GML value of spaces becomes null though the module says every value is the text served | `connectors/ogr.py:100-102`, `connectors/gml.py:123` | A row with no geometry of its own gets another row's warning | Keep the warnings that name a geometry; say what `gml.py` does | later, when the reader is next touched |
| 14 | A fetched source is decoded by `fill` and then asked to decode again by the cycle | `runner/fill.py:321-331`, `runner/cycle.py:204-213` | The second call reads footers only; two call sites for one job | `fill` leaves decoding to `then` | later |
| 15 | The engine uses a private attribute of CocoIndex, needed code for state it cannot read, and makes the tests need a memory disk | `engine/app.py:36,197,211-217` | Reuse already comes from published footers (`run.py:136-152,206-223`), so a peer will ask what the second memo buys | Nothing now: the engine is one file behind `Engine.update`. Decided at the final review, from the time of a run with the state deleted | later |

**The peer test.** Clear and unsurprising: the cycle keeps no state of its own; a hold is a row, recomputed; the
folder publisher shows nothing of a killed commit; `status` is one table read top to bottom. Odd: findings 1, 2, 6,
10, 11, 14 and 15, and `hub.py:32`, which builds a client to learn its type.

**Rulings**

1. **Memory (S2 task 2.2): restate, and refuse before the limit.** Not fixed now. The join that makes sites reads
   every statement because deciding which records are one site needs them all, and its code
   (`registry/sites.py`, `sources/harmonise.py`) is the frozen pipeline's until the cutover. Statements grow when a
   person writes a mapping, not when a run fetches. The honest limit: decoding and statements hold one source;
   `site` holds every statement, 4.20 GB at 2,484,972 statements, about 1.7 GB a million. On the 16 GB iMac, at half
   its memory, that is about 4.5 million statements, under twice today's. The requirement becomes: no stage's memory
   grows with the number of sources, and a build that would pass half the machine's memory is refused as `resource`
   before it starts, the last good facets stay, and `status` says so (1.8). New producers (2.1, 2.2) read by part and
   by column. The registry is made to work in blocks after the cutover, when it is ours to change.
2. **S2 tasks 2.1 and 2.3: the worker's wording is accepted**, with one change each. 2.1: scratch holds the bodies
   of the snapshot being fetched, to 2 GB; past it the source fails as `resource` and publishes nothing; a
   collection commits every 256 MB. Added: `status` names the cap and the way out, which is to make the source a
   collection (`options.limits.max_scratch_bytes` caps one body, not a source's total: `cycle.py:168`). 2.3: once finding 1 is fixed the work folder holds only what a run can make again, which
   is simpler than the list proposed. **The `run` table and the citations** were asked for by the owner and are in
   no task: they are task 2.5, and S2 stays open until then. A card cannot name the commit it is part of, so the
   citation is the URN with `@<commit>` and where to read the commit; the resolver URL waits for a resolver.
   **`facets.yaml` is required**: a catalogue without it that has a facet to publish fails to load, and the test
   catalogues copy the file.
3. **`runner/catalogue.py` beside `load_entry`: accept until the cutover.** The frozen file is not edited for it (a
   merge there is a live build, and D172). The test that compares the two is the guard. At the cutover the loaders of
   `sources/catalogue.py` are deleted with their callers and the models stay. **`load_source_infos`:** no second
   copy. The cycle calls it once and hands the result down (finding 2), in task 1.8, which then removes the xfail.
4. **The 405 coal sites: publish them; it blocks nothing.** The rule is the entry's own (`identity.match`, same name
   within 1,000 m), set by D73 after joining by nearness alone retired 47 published ids. Two sites for one mine can
   be seen and joined later, and the retired id is kept as an alias, far under the 1% that holds a publish; two
   mines joined as one hide each other's facts. Whether the 34 are duplicates is read from the data, not the code:
   the lead counts the 34 pairs by name and distance into `MEASUREMENTS.md` (counts, not rows). If most are one mine
   under two names, the fix is the name rule in the entry or the mapping, in sprint 3 beside 3.4.
5. **Decoding again when engine state is lost: it does not matter; no mechanism.** It costs about 6 minutes of this
   machine, no request, no upload and no commit. The cause is worth one line when that code is next changed: the
   decode's input hash takes the whole entry (`run.py:174`), so a changed `note` decodes a source again. It should
   take what decoding reads (kind, url, crs, options). Not done alone, because changing the key decodes everything
   once.
6. **A command that writes the documentation as JSON: out.** (Reversed by the review of sprint 2, ruling 9.) Nothing reads it. The facets, properties, mappings
   and producers are already published as the `catalog_*` tables, the records as JSON Schemas, the commands by
   `--help`. A fifth copy can only drift.
7. **Cut** (all in 1.8 unless said):
   - `run --pin`, `_pin` and the `pins` parameter (`__main__.py:125,135-137,170-177`, `run.py:346,375`): no test
     and no command uses them, and on the real store they would build facets from a sample.
   - `land` with no `--units`: finding 3.
   - `dry_run` of `publish` and `publish_facets` (`publish.py:262`, `publish_facets.py:136`): their commands are
     gone and `run --dry-run` does not use them.
   - `Publisher.read`: later, with finding 11.
   - Kept: `runner/selection.py` and the collection adapter have one user until 4.1 gives them a second; `probe`
     is what the access rule of `AGENTS.md` runs.

## Sprint 2: a source from a URL, reports as text, the publisher's links

**Goal.** Adding a source takes a URL and a licence; every stored report becomes searchable text; and reports are
tied to sites by what their publisher states. Closes S4; builds the first half of S5 and of S8.

**Milestone**
```sh
python -m minetl.runner status           # typed from any folder with only MINETL_STORE set: the same counts
python -m minetl.runner add <url of a source the catalogue lacks> --licence CC-BY-4.0
#   prints the drafted entry, `check: ok`, and each value it could not find
python -m minetl.runner run --offline    # real store: document, chunk, document_extent, site_document are built
python -m minetl.runner run --offline    # again: calls=0 on every stage
python -m minetl.runner run --rehearse   # the new facets are published to a folder and read back
```

**Stop point.** S2 and S4 are archived. A producer is added by one module and one line; if 2.1 or 2.2 had to edit
`runner/run.py`, the seam of 2.0 is wrong and is mended before sprint 3. Nothing of 2.1, 2.2 or 2.5 is published
before 1.8 is merged.

| Id | What | Files owned | After | Model | Verified by | Time |
|---|---|---|---|---|---|---|
| 2.0 | Producers join `run` by declaration (S4 group 1) | `runner/derived/__init__.py`, `runner/run.py`, `runner/publish_facets.py`, `runner/facet_card.py`, `test_run.py`, and from the review `engine/app.py` | sprint 1 | Sonnet; Opus reads it before 2.1 and 2.2 start | a test producer is built, published and skipped on a second run with no edit to `run.py`; one failing producer stops only those that read it; two parts of one partition are built in one stage; `site` has no folder rule of its own | 2 h |
| 2.1 | `document` and `chunk` from the publisher's text (S4 groups 2 to 4) | `producers/text.py`, `producers/chunk.py`, `runner/derived/text.py`, `catalog/minetl/rebuild/document*.yaml`, `test_documents.py`, `pyproject.toml`, `uv.lock` | 2.0 | Sonnet | S4 tasks; token counts recounted; a version bump of `chunk_text` reads no `ocr_text` row; with ten times the parts, peak memory grows by less than 20% | 2.5 h |
| 2.2 | Finish #246: `document_extent`, the publisher's own mine links, wired into `run` (S5 group A) | `producers/resolve.py`, `producers/extent.py`, `runner/derived/links.py`, `catalog/minetl/rebuild/site_document.yaml`, `test_resolve.py` | 2.0 | Sonnet | S5 tasks A.1 to A.4; a new site reruns only the join; it reads the columns it joins on and no others | 2 h |
| 2.3 | `add` (S8 group A) | `runner/add.py`, `runner/discover.py`, one command in `runner/__main__.py`, `test_add.py` | 1.4 | Sonnet | S8 tasks A.1 to A.5; the drafted entry loads and passes `check` | 2 h |
| 2.4 | Close: the milestone, numbers into `MEASUREMENTS.md`, archive S2 and S4 | `MEASUREMENTS.md`, `README.md`, `openspec/**` | all | Opus | the milestone's commands; the time of the second `run` (finding 9); the 34 coal pairs counted (ruling 4) | 1 h |
| 2.5 | What S2 left (S2 group 6): `facets.yaml` required; the `run` facet from the history and its lines on the source cards; the citation on the cards; what #277 left in `catalog_tables.py` | `runner/catalog_tables.py`, `runner/facet_card.py` (after 2.0), a new `runner/derived/history.py`, `catalog/minetl/rebuild/facets.yaml`, `test_cards.py`, the `catalogue()` helper of `test_cycle.py` (after 1.8) | 2.0, 1.8 | Sonnet | S2 tasks 6.1 to 6.4; the `run` facet alone never makes a commit | 2 h |
| 2.6 | `check` reads one feature of a zipped shapefile or geodatabase | `connectors/ogr.py`, `connectors/file.py`, `landing/connector.py` (the limit only), `test_adapter_ogr.py` | | Sonnet | a test reads one feature of a layer of many; a whole decode gives the tables it gave; the lead runs `check us_usgs_usmin` once and writes its peak memory (1.31 GB before) to `MEASUREMENTS.md` | 45 min |

**Parallel:** 2.0 and 2.3 start together; 2.1 and 2.2 start when 2.0 is merged (it touches no live package, so it
merges at once). Each adds its one line to the list in `runner/derived/__init__.py`; the lead settles the order.
1.8 starts when 2.0 is merged and takes the first free place, before 2.2; 2.5 follows 1.8; 2.6 fills any gap.
**The batch:** 2.1, 2.2 and 2.5 (their `catalog/` files) and 2.6 (`connectors`), together, at the end.
**Changed by the review of sprint 1.** 2.0 also owns `engine/app.py`: a step is mounted at producer, partition and
part, always, with a test of two parts in one stage; `site`'s engine folder is `work/derived/site` like any other
(its published rows are reused, so nothing is rebuilt); `Reader.table` takes the columns to read. 2.1 and 2.2 read
by part and by column (ruling 1). 2.3 keeps its course: it does not write documentation as JSON (ruling 6), and its
`check` on a zipped file is made cheap by 2.6, which it does not wait for.
**Opus reviews:** the registry before others build on it; the usability thresholds; link scores against a sample
of 30 read by hand; what `add` infers against what it asks. **Fable reviews:** the registry as a seam (is it
smaller than what it replaced), the `document` and `chunk` schemas before they are public, and S5 group B's tasks.

### Review of sprint 2 (Fable, 2026-12-23, code at `61f0ac0b`)

**Verdict: publish after one task (2.7).** The build is sound and the seam holds. Four things in the new facets are
not fit to build on yet: a link method that links nothing, an id that can be two rows, columns that are empty by
design, and two names in `run`. They are one worker's pull request of about 1.5 hours, and its `catalog/` files are one
live build. Nothing else waits: the batching fix, stopping the old run and moving its history do not depend on it.
Not read line by line: `runner/add.py` and `runner/discover.py` (their structure only), and the branch
`publish-in-batches`, which was not on `origin` at the time.

**The producer seam, with five producers on it.** It holds. `run.py` and `publish_facets.py` were edited for the seam
three times (`Reader.table(columns)`, no stage for a producer with no steps, `Reader.history`) and, as the pull
requests state, never for a producer. `runner/derived/__init__.py` is 69 lines. The wiring modules are over half as long as the producers they wire
(480 lines against 820), which is the price of steps that say what they read. What it does not hold yet: running a
producer's steps one at a time (ruling 4), its own imports (ruling 5), and `site`, which still has a stage name and a
folder of its own (`run.py:446-449`) although task 2.0 was to be verified by "`site` has no folder rule of its own".

**The peer test.** Clear: a producer is a pure function plus a module that lists paths, hashes and two closures;
`publish_facets` takes its facets from the list; a failed producer stops only its readers. Odd, most first:

- A semaphore taken in one coroutine and released from a worker thread, in a module about report text
  (`derived/text.py:74-97`), beside `run.py:478`, which gets the same effect for decodes with a stage a step.
- An import at the bottom of a package and a published constant written twice because of it (`derived/__init__.py:61`,
  `derived/text.py:31`).
- A producer whose input hash leaves out its input on purpose and which must be last in the list
  (`derived/history.py:87-108`). Accepted: it is what "the history alone makes no commit" costs, and it is said in
  the module's first lines.
- `after` is declared apart from what `steps` reads, so the two can drift (`history.RUN` reads every facet and
  declares none). Accepted: the list is short, in build order, and an entry named before what it reads raises.
- The facets stage's rows in the history are filed under the source `site` (`cycle.py:178-184`, `status.py:27`), so
  the published `run` facet has a `source` that is no source.
- `site_document.id` for an unresolved link holds the publisher's free text (`resolve.py:471`). Accepted.

**Findings**, ranked. Lines are of `src/minetl/` at `61f0ac0b`.

| # | Finding | Where | Why it matters | Smallest fix | When |
|---|---|---|---|---|---|
| 1 | 251,831 of 357,038 `site_document` rows say only that the site lies in the report's stated area | `producers/resolve.py:312-318` | The facet's summary is "a report that concerns a site"; 71% of its rows do not claim that, and a reader who does not filter gets petroleum reports on coal sites. The same join is one query over `document_extent` and `site` | Ruling 1: the method goes; the extent stays as what corroborates a name | before publishing (2.7) |
| 2 | A `document` or `chunk` id can be in two parts | `runner/derived/text.py:149-184`; `engine/stamp.py:101-103` checks one step's rows only; `NAMING.md` section 3 | `id` is "the identity of the row in its facet". Any query over `facets/chunk/**` returns a changed report's old passages beside its new ones, and nothing in a row says which is current | Ruling 3: a part leaves out the files a later part holds | before publishing (2.7) |
| 3 | `document` has four columns that are null in every row and one that repeats two others | `producers/text.py:43,45,48-50,165` | A null `authors` beside the summary "as the publisher states them" says the publisher states none. `identifiers` is the source id and `report_number` again. A column can be added later without breaking a reader; its type cannot be changed | Ruling 2: publish without the five | before publishing (2.7) |
| 4 | In the `run` facet the column `run` holds a run's id, and `started_at` and `ended_at` are text | `runner/derived/history.py:43-46` | NAMING.md section 1: `_id` identifies a thing, `_at` is a timestamp. `select run from run` is what a reader would have to write | `run_id`; both times as UTC timestamps; the card of `run` says that rows of the source `site` are the facets stage | before publishing (2.7) |
| 5 | Every part of `document` is keyed by the whole listing | `runner/derived/text.py:127,150,176`; `runner/compact.py:47-56`; `runner/publish_facets.py:224` | The listing changes weekly. Then every stored text is read and checked again, and because a facet file is the same only with the same input hash, every `document` file is written and uploaded again with the same rows. That breaks "do nothing twice" (D79); at the whole collection it is about 2 GB a week | A part's input is its own files and the listing rows of the reports in it | in sprint 3 (3.2) |
| 6 | The one-at-a-time gate is in a producer's module and lets go too early | `runner/derived/text.py:74-97`; `engine/app.py:132-149,165-166` | It is released when `compute` returns, before the rows are stamped and written as Parquet, so two parts are in memory together; a step cancelled between its load and its compute never releases it | Ruling 4: the engine runs a declared producer's steps one at a time | in sprint 3 (3.1) |
| 7 | The registry is imported from the bottom, and file metadata keys live in `run.py`, `engine/app.py` and `holds.py` | `runner/derived/__init__.py:61`; `runner/derived/text.py:31`; `runner/publish.py:33`; `runner/run.py:59-63` | `publish` imports `run` for one constant, which is what made the cycle; the principle is that every key comes from `minetl.contracts` | Ruling 5 | in sprint 3 (3.1) |
| 8 | `links.py` parses every source file again, twice a pass | `runner/derived/links.py:24,43` | Ruling 3 of the sprint 1 review: no second read. 0.7 s each, at every `facets()` call (`cycle.py:401,411`); it also makes a derived module import `holds` and `sources.catalogue` | Read `redistribute` from `reader.catalogue.raw_entry`, as `stream` already is on the next line | in sprint 3 (3.1) |
| 9 | The catalogue tables count nulls by loading every column of every facet, all parts joined | `runner/catalog_tables.py:232`, called at `runner/publish_facets.py:209` | `document.text` and `chunk.text` are read whole at every facets commit: the memory rule of S4 holds in the engine and is broken after it. Finding 9 of sprint 1, now with text in it | Count a file at a time (one line); the footers' statistics later | in sprint 3 (3.2) |
| 10 | `site` keeps a stage name and a folder of its own | `runner/run.py:446-449` | Task 2.0's own check; every other producer's folder is inside it | Two lines out; the sites are reused from what is published | in sprint 3 (3.1) |
| 11 | No kill test runs with the `run` producer | `tests/minetl/rebuild/test_recovery.py:101` | Ruling 7 | Ruling 7 | in sprint 3 (3.5) |
| 12 | Most `document_id`s lead to no `document` row | `document` has the 1,086 reports whose text is stored; `document_extent` has 112,676 and `site_document` 50,648 | A reader of a link finds a title only in the other dataset (`tables/<source>/documents`, by `urn`) | Now: the card of `site_document` says where (2.7). Later: a `document` row for every listed report, `text_missing` = `not_asked` | later, after the cutover |
| 13 | `note` reads the whole history for each source at each pass | `runner/cycle.py:178-180` | Quadratic in a file that only grows | Read it once a pass | later |
| 14 | A part number is parsed from a path outside `contracts` | `runner/derived/text.py:70-71` | "Every path comes from `minetl.contracts`" | A function beside `facet_partition` | in sprint 3 (3.1) |
| 15 | The usability check walks every character in Python | `producers/text.py:109-116` | Unmeasured at the whole collection | Measure when the collection is in; nothing now | later |

**Rulings**

1. **`extent` links: drop the method; publish `name` as it is, with its measured precision on the card.** A row of
   `site_document` must claim that the report concerns the site. "The site lies in the area" is a fact about two
   published facets, not a link, and a reader who wants it has `document_extent` and `site`. A second facet for it
   would publish a join nobody has asked for. The extent stays in `resolve_mentions` as what it is good at: it
   decides which site of a name is meant (`name` inside the extent) and where a stated name is looked for. `extent`
   leaves `method`'s values, and `extent_score` and `extent_max_sites` leave the catalogue. 105,207 rows or more
   are left. `name`: 23 of 30 plausible is what a confidence of 0.5 to 0.7 says, so the rows stay; the card gains the
   count ("of 30 read by hand, 6 were a town or district of the same name"). Telling a town from a mine needs the
   place names, which come with the mentions, after the cutover.
2. **Empty `document` columns: publish without them.** `authors`, `issued`, `series` and `language` are removed,
   and `identifiers` with them. Nobody has counted `REPORT_AUTHOR`; its shape (one text, or a list) is not known;
   and a `Report_Main` can be in another part than the Word file, so filling it is a join across parts. It is added
   when a producer reads it, after the cutover.
3. **Ids across parts: not fit; an id is one row of its facet.** The rule "the highest part wins" is right for a
   source's tables, which are kept as served, and wrong for a facet, where `id` is the promise. `read_text` builds a
   part without the files that a later part of the collection holds; the list of those files is part of that part's
   input hash, so a file fetched again rebuilds the one earlier part that had it and no other. `chunk` follows,
   since it reads `document` part by part. The parts' `file_id` column is read by column when the steps are made.
4. **The semaphore: no; the engine runs a declared producer's steps one at a time.** Every producer of the registry
   with more than one step wants that, and none wants the opposite, so it is not an option of a producer: `derive`
   asks the engine for it for every entry, the engine holds one gate round load, compute, stamp and write, and
   `_one_at_a_time` is deleted. The decodes of a collection keep their stage a step.
5. **The layout: `Reader` and `Registered` move to `runner/derived/reader.py`; `__init__.py` is the list, with its
   imports on top.** The keys of a file's metadata (`minetl.fetched_at`, `minetl.snapshot`, `minetl.sources`,
   `minetl.columns`, the two of `site`'s memory and the engine's five) move to `minetl/contracts/metadata.py`, so `publish` no longer imports
   `run` and `text.py` has no second copy. What is left of the rule is the ordinary one, and the architecture test
   states it: nothing under `runner/derived/` imports `run`, `fill`, `cycle`, `publish` or `publish_facets`.
6. **MINOCC's `Biblio` citations: later, and by catalogue, not code.** The 62,045 statements are published as
   statements, so nothing is lost. They become links when a source lists the `minocc-br` documents: then
   `reference_systems` gains a line. Not in sprint 3 and not on the way to the cutover.
7. **The kill tests without the `run` producer: right for the comparison, one test short.** What is not proven is
   that a run after a kill still builds and publishes with the history on. One test: a kill before the facets
   commit with the producer registered; the next run exits as an unkilled one does, the facets read back, and the
   `run` facet is among them.
8. **Sprint 3 as planned: no. It is replaced.** Nothing in S5 group B, S3 part B, S6 or S8 group B makes a table
   the app reads ([CUTOVER.md](CUTOVER.md)), and S3 part B wants the iMac to itself while it should be running the
   daily job. All four move to after the cutover. Sprint 3 becomes: the fixes above, the daily job, and the first of
   the app's tables through the seam. The milestone "the rebuild is live" moves from sprint 4 to sprint 3.
9. **Documentation as JSON: in (ruling 6 of the sprint 1 review is reversed).** The owner asked for it, as the S7
   worker reports: one endpoint, generated, read by the dossier site. The objection was that nothing read it and a
   copy drifts. Now something reads it, and it cannot drift if it is written in the facets commit from the tables
   of that commit. So: `docs.json` beside `manifest.json` in `drksci/minetl-facets`, written by `publish_facets`;
   its public Hugging Face address is the endpoint; no server, no authored text, no second source of truth. Task
   3.3, S2 group 7. The page is in another repository and waits for the cutover.

## Sprint 3: live, and the first of the app's tables

Rewritten by the review of sprint 2 (ruling 8). The old sprint 3 and sprint 4 are under "After the cutover" below.

**Goal.** The rebuild runs each day by itself and publishes what it builds; what it publishes describes itself in
one file; and one table the app reads is built through the seam and equals the frozen edition. Closes S1, S2, S4,
S7, and groups A of S5 and S8.

**Milestone: the rebuild is live.** All of these, on the iMac, on `main`, with no step by hand between them:

| Check | Expected |
|---|---|
| `python -m minetl.runner run`, started by the daily job, then `status` | exit 0, or 1 with only publishers' failures listed |
| `python -m minetl.runner run` again | one watermark request a source, no commit, `calls=0` on every stage |
| `python -m minetl.runner verify` and `verify <source>` | both public datasets read back with no token; `site_document`, `document_extent`, `document`, `chunk` and `run` are in `manifest.json` with a card |
| `docs.json` fetched from the facets dataset with no token | validates against `schemas/docs.json`; names every facet of `manifest.json` |
| a new weekly listing, then `run` | no `document` file is written whose reports did not change |
| `openspec list` and `openspec validate --all --strict` | S1, S2, S4 and S7 are archived; S3, S5, S6 and S8 show only tasks marked "after the cutover"; S9 is open |
| `uv run pytest -q -m "not live"` | passes; each skip is named with its reason |

**Stop point.** `site_profile` built by `run` equals edition 2026-12-22.13 row for row, or the difference is written
down and the rest of S9 is planned from it. If it needed an edit to `run.py` or `publish_facets.py`, the seam is
mended first.

| Id | What | Files owned | After | Model | Verified by | Time |
|---|---|---|---|---|---|---|
| 2.7 | Sprint 2's last task, before anything of it is published: `extent` is no link method; an id is in one part; five `document` columns go; `run_id` and timestamps in `run` (S5 A.6, S4 5.1 and 5.2, S2 6.5) | `producers/resolve.py`, `producers/text.py`, `runner/derived/text.py`, `runner/derived/history.py`, where `runner/facet_card.py` reads the `run` columns, `catalog/minetl/rebuild/facets.yaml` and `site_document.yaml`, `test_resolve.py`, `test_documents.py`, the `run` tests of `test_cards.py`, `NAMING.md` | the batching fix, so one worker is in `runner/` at a time | Sonnet; Opus reviews | a site that only lies in an extent has no row; a file fetched again leaves one `document` row and one set of chunks over all parts, and rebuilds only the part that had it; the schemas in the tests | 1.5 h and one live build |
| 3.1 | The seam mended (S4 5.3 to 5.6): the engine runs a declared producer's steps one at a time; `runner/derived/reader.py`; metadata keys in `contracts/metadata.py`; `links.py` reads the catalogue it is given; `site` in `work/derived/site` | `engine/app.py`, `runner/derived/__init__.py`, `reader.py`, `links.py`, the gate in `runner/derived/text.py`, `derive` and the constants in `runner/run.py`, `contracts/metadata.py` and the import lines that follow it in `publish.py`, `publish_facets.py`, `holds.py`, `compact.py`, `catalog_tables.py`, `test_engine.py`, `test_run.py`, `test_minetl_architecture.py` | 2.7 | Sonnet; Opus reads it before 3.2 to 3.4 start | the fixtures' published tree is byte for byte what it was (the manifest's `code` aside); with two parts, the second is not loaded until the first is written; the architecture test fails on an import of `run` from `runner/derived/` | 2 h |
| 3.2 | A part of `document` is keyed by what it reads; the catalogue tables count a file at a time (S4 5.7, 5.8) | `runner/derived/text.py`, `producers/text.py`, `_columns` of `runner/catalog_tables.py`, `test_documents.py`, one test in `test_cards.py` | 3.1 | Sonnet | a changed listing row of a report in part 2 calls `read_text` for part 2 only and writes no other file; `publish_facets` with ten times the parts peaks under 20% higher | 1.5 h |
| 3.3 | `docs.json` (S2 group 7) | a new `runner/docs_json.py`, one call in `runner/publish_facets.py`, `contracts/schemas/docs.json`, one path in `contracts/paths.py`, `test_docs_json.py`, `NAMING.md` section 2, `README.md` (its address) | 3.1 | Sonnet | S2 tasks 7.1 to 7.4 | 1.5 h |
| 3.4 | `site_profile` through the seam (S9 group 1; finishes #255) | `producers/profile.py`, a new `runner/derived/profile.py`, one line of the list, its text in `facets.yaml`, `test_profile.py`, `test_profile_side_by_side.py` | 3.1 | Sonnet; Opus runs the slow comparison | S9 tasks 1.1 to 1.3 | 2 h and one live build |
| 3.5 | A kill with the history on (S7 E.8) | `test_recovery.py` | | Sonnet | ruling 7's test, ten times in a row | 30 min |
| 3.6 | Close: the milestone; the daily job (decision 2); `add` on one `no reader` source (S8 A.6); numbers into `MEASUREMENTS.md`; archive S1, S2, S4, S7 | `MEASUREMENTS.md`, `README.md`, `CUTOVER.md`, `openspec/**`, one launchd entry on the iMac | all | Opus | the milestone's table | 1.5 h |
| 3.7 | From the lead's check against PLAN.md (2026-12-24): the three guardrails of S2 that were never built (tasks 2.1 to 2.3: a hard cap on a source's scratch, memory at ten times the sources, a work folder that can be deleted) | `landing/**` where the cap is held, `runner/fill.py`, `test_large_bodies.py`, `test_cycle.py` | | Sonnet | S2 tasks 2.1 to 2.3 | 2 h |
| 3.8 | Whether a kind of source works is said by the tests, not by a review (owner, 2026-12-24): one fast test lists every connector kind of the registry and fails unless the adapter contract suite runs it on a recorded body, or the kind is named in a short list with its reason (no reader yet, raster by reference). `status` already says why a single source cannot work. The table by kind in `README.md` is printed by that test's data, not written | `tests/minetl/rebuild/test_adapter_kinds.py`, the contract tests it finds missing, `README.md` | | Sonnet; Fable reads the list of exceptions | the test fails when a kind is registered with no contract test and no reason | 1 h |

**Order.** The batching fix is merged, the old run stopped and its history moved, as planned. 2.7 is merged, then
`run` on the new code publishes sprint 2's facets. 3.1 alone, with 3.5 beside it (it touches one test file). Then
3.2, 3.3 and 3.4 side by side: their files do not meet, but for one call in `publish_facets.py` (3.3) and one line of
the list (3.4), which the lead settles. 3.6 last. The daily job starts when 3.2 is merged, not before: until then a
weekly listing uploads every `document` file again.
**The batch:** 2.7 by itself, before the publish. 3.4's `facets.yaml` text at the end.
**Opus reviews:** each pull request; that 3.1 changes no published byte; the side-by-side of 3.4. **Fable reviews:**
the seam with six producers and the engine's gate; `docs.json` against its schema and a page drawn from it by hand;
and writes sprint 4's tasks from what 3.4 showed.

## Sprint 4: the app's tables

**Goal.** Every table the atlas build reads has a producer in the rebuild and equals the frozen edition, so the
owner can start the cutover. This is S9 (`openspec/changes/s9-app-tables`). Tasks written 2026-12-24 by the architect,
from what 3.4 showed and from the rule files in `catalog/minetl/facets/`.

**What 3.4 showed.** A table through the seam is about 40 minutes of one worker, 25 of them the same for any rule:
bind the rule file's inputs to published files, hash them, stamp, give the columns their text, prove a no-op. That is
the second case, so it is written once (4.0) and a table is then a registry line, its text and its comparison.

**What each table reads** (checked against the real store on 2026-12-24):

| Table | Rule | Reads | In the store |
|---|---|---|---|
| `geo/vocabulary` | `vocabulary` | `catalog/ontology/*.yaml` | yes |
| `geo/site-geography` | `areas_of` | `site`, states, LGAs, localities, mining districts | yes |
| `geo/site-neighbours` | `near` | `site` twice | yes |
| `discovery/heritage_links` (not read by the app; `site-land` reads it) | `link_by_name` | `site`, `site_geography`, heritage register | yes |
| `access/site-land` | `project`, `overlay` | `site`, tenements, protected areas, three fossicking layers, `heritage_links` | yes |
| `access/site-access` | `decide` | `site`, `site_land`, `rules/au_qld_fossicking.yaml` | yes |
| `geo/places` | `gazetteer` | OSM places and boundaries, Wikidata places | yes |
| `geo/site-places`, `geo/place-places`, `places/site-public-places` | `near` | `site`, `places` | yes |
| `geo/nearest-cities` | `near` | `site`, OSM places | yes |
| `hydrology/nearest_state_watercourse`, `terrain/site_terrain` (not read by the app; `site-ground` reads them) | `near`, `terrain_summary` | stream order; `imagery/terrain_products` | streams yes; **imagery no** |
| `ground/site-ground` | `decide` | `site`, the two above, stream order, `rules/ground_advice.yaml` | waits for imagery |
| `terrain/site-scene` | `site_scene` | `site`, `imagery/elevation_tiles`, openings, workings, outlines, MINOCC tables | **imagery no** |

So eleven of the thirteen need nothing fetched. The two imagery tables are captures the old jobs made
(`jobs/capture.py`, `jobs/views.py`); they are the only unknown and are measured (4.4a) before their task is written.

| Id | What | Files owned | After | Model | Verified by | Time |
|---|---|---|---|---|---|---|
| 4.0 | One adaptor for an existing rule file: `declared(facet_id, licence=...)` gives a `Registered` whose step binds each input of the rule file (`registry/sites` to `site`, a source and part to its table, a facet to the declared producer that writes it, a catalogue glob to its files), by the columns the rule names, hashes those files and the rule file, calls the executors unchanged and casts to the declared types. `after` comes from `depends_on` and the bindings. `site_profile` moves onto it only if no byte of its output changes. The manifest's catalogue hash covers `catalog/minetl/facets/` and `catalog/minetl/rules/`. A slow comparison test parameterised by table, reading the frozen file from `MINETL_BASELINE` | a new `runner/derived/rule.py`, `runner/derived/__init__.py`, `runner/derived/profile.py`, `_catalog_hash` in `publish_facets.py`, `test_rule_adaptor.py`, a new `test_app_tables_side_by_side.py` | 3.4 | Sonnet; Fable reads it before 4.1 to 4.3 start | `vocabulary` and `site_neighbours` declared with one line each, built, published, carded and a no-op on the second run, with no edit to `run.py`; a changed rule file runs only its producer; an input not yet published builds nothing and says which | 2 h |
| 4.1 | `vocabulary`, `site_geography`, `site_neighbours`, then `heritage_links`, `site_land`, `site_access` | registry lines, their text in `facets.yaml`, rows of `CUTOVER.md` | 4.0 | Sonnet; Opus runs the comparisons | each equal to edition 13 by key on every old column, or the difference written down | 2 h |
| 4.2 | **Held for the owner:** the old `places` rule reads Wikidata, and PLAN.md section 9 records the decision that places come from OpenStreetMap only. Until it is answered only `nearest_cities` (OpenStreetMap alone) is declared. Then: `places`, `site_places`, `place_places`, `site_public_places`, `nearest_cities`: ODbL stamped on these files by the adaptor from the licences of what they read, and a test that no other facet file carries ODbL | registry lines, text, rows of `CUTOVER.md`, one test | 4.0 | Sonnet; Opus measures `place_places` (9.3 million rows) alone on the iMac before it is declared | equal to edition 13; peak memory under half the machine, or the facet is partitioned by state | 2 h and one measurement |
| 4.3 | `nearest_state_watercourse` now; `site_terrain`, `site_ground` and `site_scene` once 4.4a says where the imagery comes from | registry lines, text | 4.0, 4.4a | Sonnet | equal to edition 13 | written after 4.4a |
| 4.4a | Measure the imagery (lead, no code): rows and bytes of `imagery/terrain_products` and `imagery/elevation_tiles` in edition 13; what `capture.py` and `views.py` fetch, from which hosts, how long and how many bytes for the whole collection; whether the frozen tables can be landed as a source's table as they are | `MEASUREMENTS.md` | | Opus | the numbers, and one recommendation: land the frozen tables as a collection, or capture again through a connector | 45 min |
| 4.5 | `registry/sources` read from `catalog_source`; every row of `CUTOVER.md` says "proven equal" or names an intended difference | `CUTOVER.md` | all | Opus, then Fable | the table | 1 h |

**Order.** 4.0 alone, with 4.4a beside it (no code). Then 4.1, 4.2 and the first part of 4.3 side by side: each adds
lines to `runner/derived/__init__.py` and `facets.yaml`, which the lead merges in the order 4.1, 4.2, 4.3. The
comparisons are heavy commands and run one at a time. The frozen tables are fetched once, before 4.1 starts, from
`drksci/minetl-derived` at `2995835c` into `~/minetl-runs/rebuild-baseline/edition-13/derived/` (every file under
`facets/geo`, `facets/access`, `facets/places`, `facets/ground`, `facets/terrain`, `facets/hydrology`,
`facets/discovery/heritage-links`).
**Critical path:** 4.0, then 4.1 (the chain to `site_access` is four deep), then 4.5. Beside it: 4.4a, which decides
how long 4.3 takes and is the only place the sprint can slip.
**Elapsed:** about 8 hours with three workers, plus whatever 4.4a finds.
**Not needed at the cutover, by what this repository says:** `nearest_towns`, `site_map_areas`, `area_waypoints`,
`nearest_geofabric_stream` and every `dossier/*` rule are not in CUTOVER.md's table, so they are not built.

**Milestone: ready to cut over.** Every row of CUTOVER.md's table says "proven equal" or names an intended
difference. The cutover itself is the owner's (decision 7).

## After the cutover

Not planned in detail and not needed for it. Each keeps its change and its tasks, marked "after the cutover".

| What | Change | Was |
|---|---|---|
| Coordinates, map sheets and place names read from text; `document_place`; required relations checked at compaction | S5 group B | sprint 3, tasks 3.1 to 3.4 |
| `add` proposes storage mode, completion, extent and companion files | S8 group B | sprint 3, task 3.5 |
| Two layout backends measured in a container | S3 part B | sprint 3, task 3.6 |
| PDFs as a collection, `page`, the `Parser` port, `block`, `table`, `figure`, OCR | S6 | sprint 4 |
| A `document` row for every listed report; authors and dates from `Report_Main`; MINOCC's `Biblio` citations as links | no change yet | the review of sprint 2, rulings 2 and 6, finding 12 |
| The page that draws `docs.json` at `drksci.com/dossier/minetl` | another repository | ruling 9 |

## Time

Elapsed, with three workers at the peak: sprint 1 about 5 h; sprint 2 about 11 h, and 2.7 with its live build about
3 h more before the publish; sprint 3 about 8 h (3.1, then three lanes of 2 h, the close, one live build). Sprint 4
is not estimated until 3.4 has shown what one of the app's tables costs; 4.3 is the unknown.
**Critical path:** the batching fix → 2.7 → the publish → 3.1 → 3.2 → the daily job → 3.6. Beside it, to the
cutover: 3.1 → 3.4 → 4.1 to 4.4 → 4.5 → the owner's start.

## Owner decisions

| # | Needed | Decision | Recommended |
|---|---|---|---|
| 1 | sprint 1 | One live commit to a private scratch dataset, then delete it (S2 task 1.3) | Yes. It settles the last unconfirmed claim about the Hub, costs nothing and takes 15 minutes |
| 2 | sprint 3, when 3.2 is merged | May the iMac start `run` each day by itself? | Yes: one launchd entry, no code. Without it "runs itself" still means someone types `run` |
| 3 | sprint 2 | Embeddings (`chunk_embedding`): in the rebuild or later? | Later, with the query side that reads them (`query-embedding`). Nothing in S1 to S8 reads a vector, and D151 stands as it is |
| 4 | sprint 4 (4.4) | A link from a document to an OpenStreetMap place: published under ODbL? | Yes: stamp those files ODbL, keep them apart, move on |
| 5 | after the cutover | If Colima will not install: a paid Hugging Face job of a few cents to measure the parser | Yes, up to 1 USD, recorded in `docs/COSTS.md` |
| 6 | after the cutover | S6's scope if the parser is slower than 15 s a page; and whether figure crops are stored (a paid bucket) | Rows only, no crops and no bucket; a slow parser runs on rule-picked documents only |
| 7 | after sprint 4 | Starting the cutover | Only the owner starts it, once every row of [CUTOVER.md](CUTOVER.md) is proven |
| 8 | now | Sprints 3 and 4 as the review of sprint 2 rewrote them: the app's tables before the mentions, the layout parser and the PDFs | Yes. Nothing the app reads comes from the work moved out, and the iMac is free for the daily job |
| 9 | sprint 3 | `docs.json` in the facets dataset as the documentation endpoint; the page that draws it after the cutover | Yes, as the owner's request is reported. The page's repository is frozen until then |

## Dropped or deferred

| What | Goes to | Why |
|---|---|---|
| `site_profile` (#255) and the other tables only the app reads | S9, sprints 3 and 4 | they are what the cutover waits for (sprint 2 review, ruling 8) |
| Embeddings and the embedder comparison (S4) | `later-shared-work`, decision 3 | no reader until there is a query path |
| PDF text layer, `page`, `files` resources, `text_of` (S4) | S6, sprint 4 | they need the PDFs, which only S6 fetches; where a Word file exists the layer adds little (`MEASUREMENTS.md`) |
| `setup`, a limits file, alerts, `--where`, `--part`, leases | `later-shared-work` | S7 left them out; one machine does not need them |
| A place gazetteer beyond OpenStreetMap; Splink | not built | only if the measured miss rate of 3.3 shows the need |
| #171, #164 (features for the frozen pipeline), #258 (brought in by S7 task A.5), #91, #87 (stale) | close | D172; superseded |
| Mentions from text, `add`'s storage modes, the layout parser, PDFs and pages (S5 group B, S8 group B, S3 part B, S6) | after the cutover | no table the app reads comes from them (sprint 2 review, ruling 8) |
| `site_document` rows of method `extent`; `authors`, `issued`, `series`, `language`, `identifiers` of `document` | deleted in 2.7 | sprint 2 review, rulings 1 and 2 |
| `run --pin`; `land` of a whole source; `dry_run` of the two publish functions | deleted in 1.8 | no user (ruling 7) |
| A registry that joins sites in blocks; the decode keyed by what it reads | after the cutover; with the next change to the decode step | rulings 1 and 5 |
