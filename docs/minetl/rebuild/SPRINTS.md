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
Closes S1, S2 and S7.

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
| 1.7 | Close: tick S1 6.3 from the full run in #271, archive S1, S2, S7, bring `README.md` up to date | `openspec/**`, `README.md` | all | Opus | `openspec validate --all --strict` | 30 min |

**Parallel:** 1.1 to 1.4 now. 1.5 waits for 1.1, 1.6 for 1.3 and the owner.
**The batch:** #271, `s2-close`, `readers-2`, in that order, at the end.
**Architect's ruling on #271:** accept the 14 empty `statement` files. A file a mapped source is what records the
columns its mapping read (the column hold), and no site id moves. No code; D174 covers the replaced files.
**Opus reviews:** each pull request; the milestone. **Fable reviews:** the cycle and holds as built against the S7
design, the publisher port, and whether `status` alone would have told yesterday's agents what to do.

## Sprint 2: a source from a URL, reports as text, the publisher's links

**Goal.** Adding a source takes a URL and a licence; every stored report becomes searchable text; and reports are
tied to sites by what their publisher states. Closes S4; builds the first half of S5 and of S8.

**Milestone**
```sh
python -m minetl.runner add <url of a source the catalogue lacks> --licence CC-BY-4.0
#   prints the drafted entry, `check: ok`, and each value it could not find
python -m minetl.runner run --offline    # real store: document, chunk, document_extent, site_document are built
python -m minetl.runner run --offline    # again: calls=0 on every stage
python -m minetl.runner run --rehearse   # the new facets are published to a folder and read back
```

**Stop point.** S4 is archived. A producer is added by one module and one line; if 2.1 or 2.2 had to edit
`runner/run.py`, the seam of 2.0 is wrong and is mended before sprint 3.

| Id | What | Files owned | After | Model | Verified by | Time |
|---|---|---|---|---|---|---|
| 2.0 | Producers join `run` by declaration (S4 group 1) | `runner/derived/__init__.py`, `runner/run.py`, `runner/publish_facets.py`, `runner/facet_card.py`, `test_run.py` | sprint 1 | Sonnet; Opus reads it before 2.1 and 2.2 start | a test producer is built, published and skipped on a second run with no edit to `run.py`; one failing producer stops only those that read it | 1.5 h |
| 2.1 | `document` and `chunk` from the publisher's text (S4 groups 2 to 4) | `producers/text.py`, `producers/chunk.py`, `runner/derived/text.py`, `catalog/minetl/rebuild/document*.yaml`, `test_documents.py`, `pyproject.toml`, `uv.lock` | 2.0 | Sonnet | S4 tasks; token counts recounted; a version bump of `chunk_text` reads no `ocr_text` row | 2.5 h |
| 2.2 | Finish #246: `document_extent`, the publisher's own mine links, wired into `run` (S5 group A) | `producers/resolve.py`, `producers/extent.py`, `runner/derived/links.py`, `catalog/minetl/rebuild/site_document.yaml`, `test_resolve.py` | 2.0 | Sonnet | S5 tasks A.1 to A.4; a new site reruns only the join | 2 h |
| 2.3 | `add` (S8 group A) | `runner/add.py`, `runner/discover.py`, one command in `runner/__main__.py`, `test_add.py` | 1.4 | Sonnet | S8 tasks A.1 to A.5; the drafted entry loads and passes `check` | 2 h |
| 2.4 | Close: the milestone, numbers into `MEASUREMENTS.md`, archive S4 | `MEASUREMENTS.md`, `README.md`, `openspec/**` | all | Opus | the milestone's four commands | 45 min |

**Parallel:** 2.0 and 2.3 start together; 2.1 and 2.2 start when 2.0 is merged (it touches no live package, so it
merges at once). Each adds its one line to the list in `runner/derived/__init__.py`; the lead settles the order.
**The batch:** 2.1 and 2.2 (their `catalog/` files), together, at the end.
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
build); sprint 2 about 8 h (2.0, then 2.5 h of lanes, 2 h of review, one live build); sprint 3 about 7 h (3 h of
lanes, 3.4, review, one live build, 3.6's machine time beside them); sprint 4 about 8 h plus parser time not yet
measured. Task times are the proposals' (tasks of 5 to 15 minutes); S1 took half its plan, S7 about what it planned.
**Critical path:** 1.1 → sprint 1's batch → 2.0 → 2.1 → 3.1 to 3.3 → 3.4 → 4.1 → 4.3 → 4.4. Task 3.6 gates 4.2.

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
