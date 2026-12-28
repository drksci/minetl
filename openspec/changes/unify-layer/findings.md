# Findings

For the reviewer of the intermediate layer and for whoever designs it. Not a design. Rows are those of
[comparison.md](comparison.md), whose header says where words, counts and code come from.

## 1. The seven requirements of `mapping-as-built`, checked again

The change says that none is true as written (24 December). Checked against `f709f42b` by reading the code, and requirement 4
also on the store. No test was run.

| # | Requirement | Then | Now | Evidence |
|---|---|---|---|---|
| 1 | Cell state | untrue | **untrue** | No `Cell` type. `Missing` exists and only the report text producers use it |
| 2 | Producers are plain functions | partly | **holds for the import rule; its finding is out of date** | `tests/minetl/test_minetl_architecture.py:81-92` fails when a producer imports CocoIndex. I found no test of the other half, no network use |
| 3 | No work for unchanged inputs | stale | **behaviour holds, scenario stale** | `test_run.py:84` covers it. `run --pin` does not exist |
| 4 | A row that left is not published | partly | **partly** | `runner/run.py:315-336` gives no `unit_id`. It is empty on all 2,484,972 rows of the store, so the scenario can prove nothing |
| 5 | Reuse from published rows | stale | **behaviour holds, word stale** | `test_run.py:120` covers it. The cost is `metered`, not `paid` |
| 6 | Base facets follow the ontology | partly | **untrue in its first half** | No producer reads either `attributes.yaml`; only `add` and the catalogue's labels do. Columns are listed in `registry/sites.py:46-62`. The comparison is skipped unless `MINETL_BASELINE` is set |
| 7 | Deterministic compaction | stale | **untrue** | `runner/compact.py:50-56` joins files. No sort, no box column, no licence in the file's metadata |

None should be carried into the new specs as it stands. The behaviours of 3 and 5 should.

## 2. Defects of the layer as built

Worst first.

1. **Workings, places and links are computed and thrown away.** `producers/statement.py:107-116` returns the statements only.
   24 of 38 mapped sources end as an empty file. Rows 14, 25.
2. **There are three lists of attributes, and the producers use the one in Python.** The spec says the ontology is the
   schema. Rows 13, 20.
3. **It cannot join the names of most countries.** `name_key` returns nothing for a name in Cyrillic or Japanese and splits
   Czech and Portuguese words at each accent (run on five sample names). Its noise words are English. Row 16.
4. **`site` is one step over everything.** Any changed statement rebuilds all sites, and memory sets a hard ceiling.
   Rows 33, 37.
5. **One crosswalk change maps every source again.** `shared_sha256`, `runner/catalogue.py:209-213`, hashes the ontology and
   all crosswalks as one. Known on 24 December, still true. Row 33.
6. **44 of 62 stated attributes are not in `site`**: 1,145,298 rows. A few feed `site_member` and `site_document`; for the
   rest a reader has only `statement`. Row 15.
7. **The coverage report is dropped.** Unmapped words and set-aside columns are counted, then lost in the same place as
   defect 1. Nobody can see that a mapping misses something. Rows 9, 28.
8. **Settings that nothing reads.** The three known ones are confirmed: the rule `depth_consistency_v1`, `check` on
   `date_recorded` in `au_qld_miningresources`, and `exclude_keys_in` on a Queensland source. A fourth: `survivorship` in
   `catalog/ontology/attributes.yaml`. Rows 30, 31.
9. **None of the 12 checks after mapping is called.** Row 32.
10. **Site ids move** when a source's rank or its best record changes, and the build depends on its own last output to
    repair that. Row 18.
11. **Two texts say a failed source stops the sites; a run does not do that.** `run()` returns early when its caller asks for both
    stages at once (`runner/run.py:546-549`), and a comment at `runner/cycle.py:539` says the sites wait for every
    mapping. The run itself calls the stages apart, so the sites are built. Make the code say one thing. Row 36.
12. **`CUTOVER.md:40` claims more than was shown.** `site` was equal to a re-derived copy of the old edition. We told the
    owner on 23 December that 11 site ids differ from the list then public. I did not measure this again.
13. **The US and Czech sources have mappings and stored tables, and no statement file.** I did not find out why. Row 16.

## 3. What is decided, and the one question for the owner

The owner delegated "I want you do do everything except spending and deploys" (23 Dec 20:35), in answer to a list whose first item was
approving a new layer. The architect decides these, and records the third in an ADR:

1. **A new layer on CocoIndex, not the old interpreter wrapped.** Keep the mappings, crosswalks and ontology, which are data,
   and small tested functions for values, such as units and dates. Replace the interpreter, the registry step and the copy step,
   and delete the old ones at the cutover.
2. **The unit of work is a source's table, or a bounded partition of a large one.** Not a row (row 33).
3. **Our own rules decide that two records are one site.** Shared keys, stated links, then place and name give the same answer
   each time and can be explained row by row. No framework feature does this: `resolve_entities` compares names alone, with no
   place for coordinates or keys (review, F4). Splink, which we once proposed, gives probabilities; it may propose pairs and
   never decides an id.
4. **Places come from OpenStreetMap; population stays a separate, credited value from Wikidata.** Nothing is lost, and there is no
   conflict (row 24). The table belongs to `s9-app-tables`.
5. **Site ids may change at the cutover, with no table from old to new.** D174 answers it. D118 is marked superseded, and the
   cutover states how many change. `site_member` already leads from a publisher's record to its site.

**The one question, to be asked once and with numbers: may we keep a small mapping reader of our own?** It is custom code where
the framework offers plain functions and we proposed SQL on 22 December, so the owner has to agree. First one real source is
written both ways and counted: lines, what each can check before it runs, what each can say it left out, and whether a change of
a mapping needs a release. Only then is it asked, with a recommendation.

**Already answered, so not asked:** publish raw and intermediate with a card each (28 December); corrections belong to this
layer (23 December); the ontology is the schema (22 December); no migrations (23 December); source data is never altered
(D176); build after this review (24 and 28 December).

## 4. Principles that follow from the owner's words

1. **One description, everything generated.** The ontology says what exists; a mapping says how a source states it. Columns,
   types, ranking, checks and cards come from those two. (Rows 8, 13, 41)
2. **CocoIndex does the work, not only the scheduling.** Its unit is a source's table or a bounded partition of one,
   compared row by row inside, so that an unchanged result stops there. Anything of
   ours beside it needs a reason and the owner's agreement. (5, 6, 7)
3. **Nothing disappears silently.** Every column, word and row of a source is mapped, set aside with a reason, or listed as
   not understood. (9, 14, 15, 28)
4. **The source is never touched.** A correction or an inference is a separate row that points at what it is about. (4, 28, 29)
5. **Disagreement is data.** Keep every value and its origin; choose one only in the view, by a declared rule. (19, 20)
6. **Every kind is a facet of the same form.** Sites, workings, places, documents and links are declared alike. (10, 14, 21, 26)
7. **An id depends on what the publisher says, not on our settings or our last run.** (18)
8. **A change costs what it touches.** One crosswalk or correction redoes only the partitions that read it. (33, 34, 37)
9. **Layout is declared by each facet for its readers**: partition, sort, and stored unless a view has a reason. (38, 39, 53)
10. **A wrong setting stops the load.** One valid configuration, no unread key. (30, 31)
11. **It works outside Australia and outside English**, proven before it is called done. (16, 24)
12. **Fewer parts than today**, and each step names the old code it deletes. (11, 45)
13. **Proof is a comparison**: a pinned record per mapping in seconds, the frozen edition once, and a list of wanted
    differences. (44, 46)
14. **A made value names what it was made from**, and is made again when that changes. (34, 49)
15. **Better than what was discussed**, and the design says where. (57)

## 5. For the lead, no owner needed

- `OPERATING.md` lines 45 and 192, and `mapping-as-built`, still say the layer waits for a decision. They should quote the
  owner's words of 24 and 28 December and name this review as the gate.
- `errata-application` has to be designed with this layer, not after it.
- `mapping-as-built` should be closed by the change that replaces it, not archived as a spec in force.

## 6. Not checked

- No test was run, and `openspec validate` was not run: this folder has no proposal or specs yet, on purpose.
- CocoIndex at full size: the figures of row 33 are extrapolated from at most 200,000 synthetic rows (review, F2).
- The frozen edition was not compared again, and the public datasets were not read.
- The transcripts read are the three main sessions of 21 to 28 December. Other agents' sessions are not the owner's words
  and were left out.
