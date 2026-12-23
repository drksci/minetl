# Sprints

The remaining work of the rebuild, S1 to S8, as four sprints. Written 2026-12-23 by the architect (Fable). The end
point is **the rebuild is live** (sprint 4's milestone). All work is in `drksci/minetl`.

**Frozen (owner, 2026-12-23):** `drksci/prospect` and every other repository, until the rebuild is live and cut
over. The cutover comes after sprint 4 and only the owner starts it.

**How a sprint runs.** Opus leads: it starts Sonnet workers from the task table, merges, and reviews at the end.
Fable then does the architecture review and adjusts the next sprint. A milestone is a command and what it prints,
never how much data has landed. Nobody watches a run: a run that needs a hand is a defect, fixed with a test.

**Rules for every sprint**

- A worker owns the files in its row and touches no others. If it needs one, it says so and stops.
- At most three workers at once (four cores). While working, a worker runs its own test files only. The fast tier
  runs once a pull request, one run at a time, on the RAM disk of [NOTES.md](NOTES.md) (108 s becomes 11 s).
- Merges that touch `catalog/`, `connectors`, `core`, `services`, `sources` or `jobs` start a live build of about
  100 minutes. They wait for the sprint's one batch and go in back to back. Everything else merges when reviewed.
- Opus reviews each pull request against its spec and runs the milestone. Fable reviews the sprint: the seams, the
  peer test (PLAN.md section 1b), what to cut, and the next sprint's tasks.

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
6. **A command that writes the documentation as JSON: out.** Nothing reads it. The facets, properties, mappings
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

## Sprint 3: what the text says about places; adding a source, complete

**Goal.** Coordinates, map sheets and place names in report text become links to sites and places, each with the
words it rests on; `add` chooses how a source is stored; and the layout parser is measured. Closes S3, S5 and S8.

**Milestone.** `run --offline` on the real store builds `mention_coordinate`, `mention_mapsheet`, `mention_place`
and `document_place`, and adds links to `site_document`; a second run calls nothing; adding one site reruns only
the join. `MEASUREMENTS.md` has both layout backends' pages a minute, memory and accuracy, and `adr/0006` the choice.

**Stop point.** The go/no-go of S3 part B is written down: a backend, or "slower than 15 s a page", which sends
decision 6 to the owner before sprint 4 starts.

| Id | What | Files owned | After | Model | Verified by | Time |
|---|---|---|---|---|---|---|
| 3.1 | `coordinates_from_text` | `producers/coordinates.py`, `runner/derived/coordinates.py`, `tests/minetl/rebuild/coordinates.tsv` | sprint 2 | Sonnet | twenty real formats, one a line | 1.5 h |
| 3.2 | `mapsheets_from_text` and the map-sheet index as a source | `producers/mapsheets.py`, `runner/derived/mapsheets.py`, its catalogue entry | sprint 2 | Sonnet | fixture expectations | 1 h |
| 3.3 | `places_from_text`, places from OpenStreetMap, ODbL on their files only | `producers/places.py`, `runner/derived/places.py`, its catalogue entry | sprint 2 | Sonnet | "Mt" and "Mount" give one place; the licence test; the miss rate measured | 1.5 h |
| 3.4 | `resolve_mentions`; required relations checked at compaction | `producers/resolve.py`, `runner/derived/links.py`, `runner/compact.py` | 3.1 to 3.3 | Sonnet | the new-site and version-bump tests | 1.5 h |
| 3.5 | `add` proposes storage mode, completion, extent and companion files (S8 group B) | `runner/add.py`, `sources/catalogue.py` (the entry's keys), `landing/**` | sprint 2 | Sonnet | S8 tasks B.1 to B.4 | 2 h |
| 3.6 | S3 part B: two layout backends on the same 20 pages, in a container | `Dockerfile`, `scripts/reader_proof.py`, `adr/0006`, `MEASUREMENTS.md` | | Sonnet runs, Opus decides | the filled table; Colima stopped after | 1.5 h and 1 to 2 h of machine time, unmeasured |
| 3.7 | Close: archive S3, S5, S8 | `openspec/**`, `README.md` | all | Opus | the milestone | 45 min |

**Parallel:** 3.1, 3.2, 3.3 together; 3.5 takes a place when one ends. 3.6 has the iMac to itself: it starts
first, writes its numbers to a file and is read when it has ended.
**The batch:** 3.2, 3.3 and 3.5 (catalogue entries and `sources`), at the end.
**Opus reviews:** coordinate patterns and scores; the storage choices `add` makes. **Fable reviews:** evidence as
one shape across mentions and links, and rewrites the S6 change from the measured numbers.

## Sprint 4: tables, figures and pages; the rebuild closed

**Goal.** Reports get their scan's pages, and tables and figures where a rule asks for them; then the rebuild is
declared finished. Closes S6. Its tasks are written at sprint 3's review, from S3's numbers; in outline:

| Id | What | After | Model | Time |
|---|---|---|---|---|
| 4.1 | PDFs of selected reports as a collection; the text-layer tier; `page` (taken over from S4) | sprint 3 | Sonnet | 2 h |
| 4.2 | The `Parser` port, the chosen backend, its contract test | 3.6 | Sonnet | 1.5 h |
| 4.3 | `parse_layout`: `block`, `table`, `figure`; OCR for pages with no usable text | 4.1, 4.2 | Sonnet | 2 h |
| 4.4 | Close: archive S6; `PLAN.md` and `README.md` say what is built; the full suite once, slow tier included | all | Opus, then Fable | 1.5 h |

**Milestone: the rebuild is live.** All of these, on the iMac, on `main`, with no step by hand between them:

| Check | Expected |
|---|---|
| `python -m minetl.runner run`, then `status` | exit 0, or 1 with only publishers' failures listed; no command but `run` has written to either dataset since sprint 1 |
| `python -m minetl.runner run` again | one watermark request a source, no commit, `calls=0` on every stage, no PDF opened |
| `python -m minetl.runner verify` and `verify <source>` | both public datasets read back with no token; every facet of S1 to S6 is in `manifest.json` with a card |
| `openspec list` and `openspec validate --all --strict` | only `later-shared-work` is open; S1 to S8 are archived |
| `uv run pytest -q -m "not live"` | passes, slow tier included; each skip is named with its reason |
| `README.md`, `PLAN.md` | say what is built; nothing is marked "specified" or "outline" except `later-shared-work` |

**Fable's final review:** the whole rebuild against PLAN.md
sections 1 and 1a, the four seams (fold back any with one user), and a list of what a peer would find odd.

## Time

Elapsed, with three workers at the peak: sprint 1 about 5 h (what is running, 1.5 h of new tasks, review, one live
build); sprint 2 about 11 h (2.0, then 1.8 and 2.5 beside 2.5 h of lanes, 2 h of review, one live build); sprint 3 about 7 h (3 h of
lanes, 3.4, review, one live build, 3.6's machine time beside them); sprint 4 about 8 h plus parser time not yet
measured. Task times are the proposals' (tasks of 5 to 15 minutes); S1 took half its plan, S7 about what it planned.
**Critical path:** 1.1 → sprint 1's batch → 2.0 → 1.8 → 2.5 → sprint 2's batch → 3.1 to 3.3 → 3.4 → 4.1 → 4.3 →
4.4. Task 3.6 gates 4.2.

## Owner decisions

| # | Needed | Decision | Recommended |
|---|---|---|---|
| 1 | sprint 1 | One live commit to a private scratch dataset, then delete it (S2 task 1.3) | Yes. It settles the last unconfirmed claim about the Hub, costs nothing and takes 15 minutes |
| 2 | end of sprint 1 | May the iMac start `run` each night by itself? | Yes, once the milestone has passed: one launchd entry, no code. Without it "runs itself" still means someone types `run` |
| 3 | sprint 2 | Embeddings (`chunk_embedding`): in the rebuild or later? | Later, with the query side that reads them (`query-embedding`). Nothing in S1 to S8 reads a vector, and D151 stands as it is |
| 4 | sprint 3 | A link from a document to an OpenStreetMap place: published under ODbL? | Yes: stamp those files ODbL, keep them apart, move on |
| 5 | sprint 3 | If Colima will not install: a paid Hugging Face job of a few cents to measure the parser | Yes, up to 1 USD, recorded in `docs/COSTS.md` |
| 6 | before sprint 4 | S6's scope if the parser is slower than 15 s a page; and whether figure crops are stored (a paid bucket) | Rows only, no crops and no bucket; a slow parser runs on rule-picked documents only |
| 7 | after sprint 4 | Starting the cutover | Not planned here. Only the owner starts it, once the rebuild is live ([CUTOVER.md](CUTOVER.md)) |

## Dropped or deferred

| What | Goes to | Why |
|---|---|---|
| `site_profile` (#255) and the other tables only the app reads | `later-shared-work` | no change from S1 to S8 specifies them |
| Embeddings and the embedder comparison (S4) | `later-shared-work`, decision 3 | no reader until there is a query path |
| PDF text layer, `page`, `files` resources, `text_of` (S4) | S6, sprint 4 | they need the PDFs, which only S6 fetches; where a Word file exists the layer adds little (`MEASUREMENTS.md`) |
| `setup`, a limits file, alerts, `--where`, `--part`, leases | `later-shared-work` | S7 left them out; one machine does not need them |
| A place gazetteer beyond OpenStreetMap; Splink | not built | only if the measured miss rate of 3.3 shows the need |
| #171, #164 (features for the frozen pipeline), #258 (brought in by S7 task A.5), #91, #87 (stale) | close | D172; superseded |
| A command that writes the documentation as JSON | not built | the `catalog_*` tables, the JSON Schemas and `--help` already say it (sprint 1 review, ruling 6) |
| `run --pin`; `land` of a whole source; `dry_run` of the two publish functions | deleted in 1.8 | no user (ruling 7) |
| A registry that joins sites in blocks; the decode keyed by what it reads | after the cutover; with the next change to the decode step | rulings 1 and 5 |
