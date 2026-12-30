# Handover plan

One planning pass over what is left of Unify, 2026-12-30, for the lead to hand out. It adds no requirement: the
requirements are the specs, the design is [design.md](design.md), and the ticks are in [tasks.md](tasks.md). Written
against `main` at `c64df9a4` and the branch `unify-ai` at `55eb9547`, which merges first; `unify-inputs` at `b9968f61`.

A row is one worker and one pull request. **Files** are all it may touch besides its tests
(`tests/minetl/rebuild/unify/test_<module>.py`) and the documents its task names. **Beside** names rows that share no
file with it and can run at the same time. New modules are in `src/minetl/unify/`.

## 1. What was found

| Found | Effect on the plan |
|---|---|
| Task 0.5 is dropped on `unify-ai`: no local embedding model, no download | nothing waits for it. `main` still names it in `tasks.md`, the proposal's milestone 0 and design sections 3, 5, 8, 12 and 16: `unify-ai` rewrites each, and this branch edits none of them |
| The runner of milestone 0, the 36 mappings as blocks and the 65 queries are in no branch. They lie uncommitted on the iMac: `/Volumes/minetl/unify-key/` (`unify_map.py`, `rows-final/`) and `/Volumes/minetl/tmp/unify-m0/` (the converter and the comparison), a folder for temporary files | 2.1a to 2.1e and 3.1 start from them and bring them into the repository in its layout, each part checked by its task. No converter is written again. **The lead keeps a copy outside `tmp` today** |
| `unify-inputs` is built on its branch, all five tasks ticked there, 7 commits, not merged. It conflicts with `main` in four documents (`docs/guide/plugins.md`, `NAMING.md`, and `schema.md` and `GLOSSARY.md`, which `main` deleted) | one row, L1. Its code and tests were not reviewed or run here |
| `unify-ai` conflicts with `main` in `design.md`, `tasks.md` and `docs/guide/unify.md` | its agent resolves them. This branch adds this file, and changes `tasks.md` from group 2 on only |
| CocoIndex 1.4.0 has what section 10 uses: `memo=True`, `mount_each`, `use_mount`, `localfs.declare_file`, context values with `detect_change` (its skill, and `cocoindex.io/docs/programming_guide/function`, read 2026-12-30). It documents no way to run a step in a process of its own but for the GPU runner | `choose-in-slices` starts each slice as a child process itself: a few lines, and the pull request says so |
| Design section 4 has `Text.sql` read `_ord`, and section 14 asks the source layer for the order "as a column of ours". The source layer keeps the order in the file and adds no column (`table-identity`; `unify-inputs` 1.3) | the query writer gives every query the stored table as a view with `_row` (`minetl_row_hash`) and `_ord` (the row's number in file order). No stored column. Task 2.1b; DuckDB's `file_row_number` is from memory, to be tried there |
| The `errata` delta of this change says that no table is mapped when "no list of errata has been landed". With shadows (D188) there is no list | corrected in `specs/errata/spec.md`: a source with no shadow is mapped from the publisher's values |
| Task 3.9 said "rows of the errata list" | they are rows of the shadows of their sources. The task is the cutover's and stays open until then |
| Task 1.8 was written for the free form. Answers are recorded for packs of columns of any sources, so a vocabulary "with a tenth left out" cannot be read out of them | ruled here: 1.3a asks nine tenths of the kept sources first and `derive` runs; then the tenth is asked and `derive` runs again. The two shares are counted between the two |
| "The schema page" (tasks 1.6, 4.4) no longer exists: `docs/guide/schema.md` is gone | it is the page Model of the guide, written by `runner/guide.py`, and the live page |
| 1b.2 says again what 2.4 checks, and 1b.3 what `unify-ai` built (`opening.py`: a dispute is counted and not used) | 1b.2 is proven with 1.3 in one pull request. The lead ticks 1b.3 from `test_ask.py` or names what is missing |
| 1.2 is built on `unify-ai` (`profile.py`, `test_profile.py`) and not ticked there | the lead ticks it after the merge, or names what is missing: publishing `profile` with a card is 1.5b |

## 2. The order, and why it is not the tasks' order

The tasks have `derive` (group 1) before the loop (group 2). **The first loop comes soonest when the spine of group 2 is
built first:** map, join and choose read a vocabulary file and three mappings written by a person, and nothing that
`derive` gives. What `derive` proposes cannot be used before the trial (2.4) exists, and the trial needs map and choose.
So group 1 goes on beside the spine, in files of its own, and meets it at 2.3 and 2.4. Nothing is dropped from group 1.

```text
unify-ai merged ─┬─ 2.0 ── 2.1a ─┬─ 2.1b ── 2.1c ─┬─ 2.8a ─┐
L1 unify-inputs ─┤               ├─ 2.1d, 2.1e ───┘        ├─ 2.8b ── 2.4b ── 2.5 ── first loop
                 ├─ 1.5a ────────┤                         │            ▲
                 ├─ 2.6a ── 2.6b ┼─────────────────────────┤            │
                 └─ 2.7a ── 2.7b ┴─ slices 1.1, 1.2 ───────┘   1.0t ── 2.3a ── 2.3b (the unseen source)
```

**First batch, today, before `unify-ai` merges** (none touches a file of it): L1, 2.0, 1.5a.
**Second batch, once `unify-ai` and 2.0 are merged:** 2.1a, 2.6a, 2.7a.

## 3. The critical path

| | Task | Files | Needs | Check | Beside |
|---|---|---|---|---|---|
| L1 | `unify-inputs`, landed: its branch brought onto `main`, the four documents settled (what it added to `schema.md` and `GLOSSARY.md` goes to `docs/guide/data.md` and `glossary.md`), gated, merged, archived | that branch | nothing | `test_unify_inputs.py`; the gate; `run --offline` twice on the pinned sample writes no `blob` row the second time | all |
| 2.0 | The tables' names, columns and schemas: `statement`, `link`, `member`, `cell`, `change`, `check`, `mapping`, `property`, `term`; `origin` gains `curated`; `mapping_origin`; `missing` gains `unknown` and `not_applicable`; the record URN | `contracts/**`, its vectors, `NAMING.md` | nothing | the scenarios of the `naming-and-contracts` delta; a conformance vector for each name and for the URN | L1, 1.5a, 0.6 |
| 1.5a | `catalog/unify/minetl.yaml` in LinkML's shape, made once by a script from today's lists (with includes), and its loader: plain YAML, a pydantic model, the five annotations | `unify/model.py`, `catalog/unify/minetl.yaml` | nothing | a range that names no enum is refused; every property and term of today's lists is in the file; loaded in under a second | L1, 2.0, 0.6 |
| 2.1a | The closed list as a pydantic model, and the loader of a source's mapping and its queries under `catalog/mappings/<source>/`. Today's `catalog/mappings/<source>.yaml` stay for the frozen pipeline | `unify/mapping.py`, `unify/names.py` | `unify-ai`, 2.0 | an unknown key fails and names it; a bare `of` that is no column is refused; `out_of_scope` on a column is refused; `Location` of section 4 loads as two blocks; `test_mappings.py` passes unchanged | 2.6a, 2.7a, 1.1 |
| 2.1b | `select_of`: the query of a block, with the view `_row` and `_ord`, `item`, and what the writer always does | `unify/select.py` | 2.1a | a test for each key and part of the list; two rows that say two things have two statement ids (`Host_Rock`); a key served as a decimal is the whole number | 2.2, 2.1d, 2.6b, 2.7b |
| 2.2 | Every stored column is set aside, has a row, or is read by a query; every column a query gives has a row | `unify/mapping.py` | 2.1a | a test for each, and for a table of two blocks that says no column twice | 2.1b, 2.1d |
| 2.1c | `map_table`: codes joined, units, `applies` among several `is`; it takes errata as an argument and applies none yet (3.2). It owns the statement schema in `contracts` and deletes the copy in `choose.py`; it never states empty text, always writes the unit, writes -0 as 0, and marks a non-finite number and an empty geometry invalid. It keeps a judged word (the `Production` commodity is lost today), marks a value invalid when what follows its number (`rest`) is no unit, and refuses two rows with one statement id. **Each value is checked by its type and its property:** a term is in its list, a date or a year is one, a position is on the globe and, where the mapping names a `country`, in it; and a number, a year or a text keeps to the property's `minimum_value`, `maximum_value` and `pattern`, LinkML's own words, written in the vocabulary (no depth below 0, no year after the fetch's). What fails is kept as stated and marked `is_invalid`, never dropped or mended (D176). A geometry is reprojected from the CRS that the stored table's own metadata states (`cz_cgs_dulni_dila` serves EPSG:5514). First the two mapped tables are decoded again: both are of decoder version 1 and state no `minetl.crs` (Queensland is EPSG:4283). It adds the column key `codes: <file stem>` (`unify/mapping.py`), which reaches SSSOM files in the mapping's folder and in `catalog/crosswalks/`; one column may name two. Then `cz_cgs_dulni_dila` gets `working_type` on `druh_dila` and `legal_category`, `working_status` on `kategorie_dila`, and `au_qld_minocc` its files of `catalog/crosswalks/`. The golden facts assert a depth against a length by property (`measures`), and each fact gives exactly one statement | `unify/map.py` | 2.1b, 1.5a | on fixtures: the first `is` that applies, a judged word kept as text, a unit converted with the publisher's text in `said`. A right and a wrong value for every value type and every bound | 2.1e, 2.6b, 2.7b |
| 2.1d | The mappings of `au_qld_minocc` and `cz_cgs_dulni_dila` as blocks, from `rows-final`, with their golden facts. A working's site is `site_link`, the vocabulary's one name for what those rows call `site_working` | `catalog/mappings/{au_qld_minocc,cz_cgs_dulni_dila}/`, `tests/…/unify/golden/` | 2.1a | both load; after 2.1c, the golden facts and the counts of section 4 | 2.1b, 2.2 |
| 2.1e | The 19 tables of `au_qld_minocc_db` as blocks and queries, from `rows-final`; `Text` joined as task 2.1 says; `Location` alone sets `lists: true` (the other tables name 487 keys that are no sites today). `orientation` gives way to `dip`, `dip_azimuth`, `strike` and `plunge`, each `choose: every` and `of` the structure it was measured on (`OrebodyOrient`, `Structural Type`: a list of our own terms, the publisher's word kept where none fits), so an angle says both what it is and of what. A unit column needs code files (`T`, `KG`, `G/T`, even `%`); `Workings` needs `item` (21,866 repeated ids); `<0.5 TONNES` needs a query. In a `names` table a value is read by the type of the property it names, not by its own row's. The kept mapping puts ore in m³ on `ore_amount` (t). `dip` and `plunge` are bound to -90 to 90, azimuth and strike to 0 to 360. The mappings of `au_nat_occurrences` and `au_nat_mineview` name no `country`: both lists are worldwide | `catalog/mappings/au_qld_minocc_db/`, its golden facts | 2.1d, 2.1c | golden facts; `OreObs` gives a statement for every value; the counts of broken and glued words | 2.8a |
| 2.6a | Pairs as `link` rows: `erratum`, `stated`, `place_name`, `place`; the name key and `name_noise` | `unify/link.py`, `catalog/unify/name_noise.yaml` | 2.0 | golden pairs; "Lady Jane Gold" and "Lady Jane Copper" keep two keys; a Czech name keeps a key unless it names nothing (noise or digits alone, or said to be unnamed) | 2.1a to 2.1e, 2.7a |
| 2.6b | The ordered join, `member`, ids by the order of key spaces; a compiled record joins one site | `unify/join.py` | 2.6a, L1 | the result does not depend on the order of pairs; adding a source to a built fixture ends no id; a correction joins two records of one key space; an `unlink` is never out-ordered | 2.1b, 2.1c, 2.7b |
| 2.7a | The choice as one generated query, and `cell` with tolerance | `unify/choose.py` | 2.0, 1.5a | the Lady Jane example of the guide; 36.6 m and 36.58 m are one value; a test for `invalid`, `not_applicable` and `unknown` (`not_asked` is 2.7b's; `pending`, `error` and `not_fillable` are 6.1b's) | 2.1a to 2.1e, 2.6a |
| 2.7b | The kinds' tables: a column for each property, `_missing`, `_qualifier`, `position_accuracy_m`, computed properties after the choice; a plain gap is `not_asked`; the reasons of a computed property that it fills are dropped | `unify/choose.py` | 2.7a | a property added to the fixture's vocabulary has its column with no code edited; "at least 5 m" keeps its qualifier | 2.1b, 2.1c, 2.6b |
| S1 | `choose-in-slices` 1.1 and 1.2 | `unify/choose.py` | 2.7b | the same rows in one slice and in three; files byte for byte those of one slice. Skipping a value that its column cannot hold (2.7b's review) changes `cells`; `targets` stays whole | 2.8a |
| 2.8a | The command `unify --only`, and map as a component for each table, memoised on what it reads; `statement/<source>` written whole. Every source is decoded again before the first build: `engine/app.py` adds `minetl_row_hash` on decoding and no stored table has it yet. It passes DuckDB `memory_limit`, `temp_directory` and a time limit, and sorts what it writes. It gives DuckDB a `memory_limit` of 1 GB and 2 threads: a table of 1.28 million statements then peaked at 2.3 GB in 89 s, and with no limit passed 3 GB | `unify/steps.py`, `runner/__main__.py`, `runner/run.py` | 2.1c, 2.2 | a changed code row redoes one table; a second run prints `0 tables mapped` | S1, 2.6b |
| 2.8b | pairs by area, the join awaited, bucket, choose by area, `check`; `memory_limit` and a spill folder on every DuckDB step (`choose-in-slices` 1.3, 1.4). It passes `choose.py` its `targets`, file paths, a memory limit and a spill folder; `site_conflict` leaves out the properties of `choose: every`; each pair is given once across the margins of areas, and a memory limit is set. Properties fed by other kinds (`working_types`, `document_count`) stay `not_asked` until they are; it stamps `source` and `licence` for things of several sources and adds `sources`, which the guide's rule reads; it reserves the names of the box and H3 columns. Before an expression is adopted: computed values get a `cell` row: `statement_id` empty, origin `derived`, the lowest confidence of the inputs, and `property` names them through the vocabulary. Every area goes through `slices.together`, one of a single slice too, so that its bytes follow from its rows alone; an area's slices are made by one version of DuckDB; large files are written as a stream (`parquet_bytes` holds the whole table). The run's row that the spec asks for, with counts, peaks and failed tables, is 2.8b's. The shape: `statement` is read through `layer_files`, never the store, withdrawn sources left out; pairs by area, on its positions and names with `distance_m`, `copied_m` and `lang`; one join, awaited, on the hashes of the links and the order of the key spaces; buckets by source, on `META_CONTENT` and its own members; the choice by area or slice, on the hashes of its buckets and the properties used; `check` last. A record of `production_item` repeats the period of its row's event, and the totals repeat both: the three are never counted or summed together. Records of `Resources` have no `event_type` | `unify/steps.py` | 2.8a, 2.6b, S1 | a changed code row redoes its table and its areas only (run row counts); a second run does nothing; the architecture test; each step's peak is in the run's row, under 3 GB | 1.0t, 2.4a |
| 2.4a | `change` rows: read, written, and laid over the file as the baseline | `unify/changes.py` | 2.0, 1.5a | a property added by an applied row has its column after the next build with no file edited (half of 1.5) | 2.1a to 2.8b |
| 2.4b | `trial` and `settle` for `map` and `add`: a build to one side, `lost`, `moved`, `shown`, the bounds. It refuses `judgement` and `pinned` in a model's row (both load now). It checks wording and length there, not in `lay`, where a new pattern would undo old rows: the wording check of `test_model.py` moves to `src` and covers names (`_` read as a space), titles, descriptions, aliases and `reason`; a model gets no "The publisher records" exemption | `unify/trial.py` | 2.4a, 2.8b | task 2.4's check | 2.3a |
| 2.5 | `undo`, and what was built on an undone change is tried again in the same run. Undoing the first of two rows of one name must not revive the refused second: refused rows are settled as `waiting`. No model's row goes live before 2.4b's wording check exists. It wires `gaps`, `meant` and `precision` into the run; a draft with wrong units passes its checks | `unify/trial.py` | 2.4b | task 2.5's check | 2.3a, 2.10 |
| 1.0t | The questions `table` and `code` (what is left of 1.0, but for `standard`) | `unify/questions.py`, `opening.py`, `catalog/unify.yaml` | `unify-ai`, 2.1a | an answer whose rows do not load as a mapping, or whose query does not run on an empty table, is refused with the reason; a second run asks nothing | 2.1b to 2.8b |
| 2.3a | Gaps: a table with no facts, a column with no row, a code with no term; the bounds on a table's facts. The key bound holds only where a block's rows are its records (milestone 0). It opens `code` from built statements that have no term, the words of query results and of `names` columns included; it opens `not_understood` columns again when a property is added, since the table's key does not change; it bounds a key space that is not listed | `unify/gaps.py` | 1.0t, 2.4a | a fixture for each bound, passing and failing; a table whose rows speak of another record is not called keyless | 2.4b, 2.5 |
| 2.3c | Agreed answers become proposals (`mapped` and `coded` to `trial.Proposal`), and the precision of a proposer is scored on the curated mappings with the source left out and handed to the bar by its exact author | `unify/` | 2.3a | a proposal for each agreed row and code and none for what differs; a proposer's score is never of the source that it is scored on | 2.5, 2.10 |
| 2.3b | (lead, in a session) The unseen source is named in `tasks.md` before the run, its questions are answered by the session, and `unify --only` is run on the four (`distance_m` in a draft is a guess that nothing shown supports) | no code | 2.3a, 2.3c, 2.5, 2.1e | the first success criterion of the proposal; the unseen source is mapped, or its `change` rows say why not | |
| 2.10 | A column whose profile changed (type, description, unit or codes) is a gap again, and its table keeps its last statements | `unify/gaps.py` | 2.3a | task 2.10's check | 2.5 |

**Names in the mappings to come** (row 2.1e, and 3.1), where the kept mappings of `rows-final` say otherwise:

| In the kept mappings | Written as |
|---|---|
| event `activity_period` | `period` |
| working `name`; `site_working`, `site_native_ref` | `working_name`; `site_link`, with `to: {kind: site, key_space: au_qld_minocc}` |
| site `text`, `work_extent` | `narrative` (`work_extent` of `text_kind.WORK_EXTENT`) |
| site `authors`, `title`, `year`, `citation_source` | properties of a document, in a block of its own |
| place `albers_area_m2`, `sqkm` | `area_m2`, with the column's unit |
| place `map_scale`; `mapping_series`; `station_url`; `location` | `scale_denominator`; `series`; `web_link`; `locality` |
| place `code`, `aus_hydro_id`, `con_cat_id`, `basin_number`, `sub_number` | `identifier` |
| place `link_level`, working `coord_crs_src` | no row |
| working `notified`; `authority_seat`; `source_dataset` | `notified_year`; `mining_authority`; `source_reference` |
| place `publication_date`; `year`; `perennial`; `next_down_id` | `publication_year`; `survey_year`; `is_perennial` (boolean); `next_stream` (a relation) |
| working `condition_raw` | `condition` for Western Australia's `CONDITION` only; Queensland's repeats `remediation_status`: no row; Victoria's `recl_meth` is `rehabilitation_method` |
| working `depth_band_raw` | `depth_min_m`, `depth_max_m`, by a query; ">10 m" has no maximum |
| working `edge_stability_raw`; `feature_group_raw` | `edge_condition`; `feature_type` |
| `sheet_100_name` | points at `sheet_100_no_key`, within that query |
| `Production.End Year` | no row: the query of the dates reads it |
| a table's name | its stored name (`layer_12`, `location`) |
| `Text` | orders by `_ord` |

In a query a number is never cast to text. `rehab_yr` holds years of one digit.

### Before any model's row goes live

| Task | What it must bring |
|---|---|
| 2.3a | the bounds on a table's facts, the proposer's bar, and the second look, of the wording too |
| 2.8b | the real `members`, and the bounds on membership and on things joined and split |
| 1.6 | the other golden measures; `check` has no golden rows yet |
| 2.5 | `undo`, trial again, and refusing a baseline that another run has moved; `members_of` is handed to `Inputs.join` |
| 4.2 | a model may not map onto a pinned property |
| 4.3 | one commit |

## 4. Beside the path

Group 1, in the files of `unify-ai`. None is needed for the first loop but 1.0t above.

| | Task | Files | Needs | Check | Beside |
|---|---|---|---|---|---|
| 1.0c | (lead) Round two scored | this folder | `unify-ai` | as the task says | all |
| 1.1a | For each of the four standards: the official distribution that a kind we have reads, by `check` through our client, and its licence as stated. **Not verified here that one exists for each**; where none does, the row says so and stops | `catalog/sources/xx.yaml` | nothing | `check` passes on each entry; each licence is recorded as stated, or as not stated | all |
| 1.1b | The standards as rows of element, label, definition, parent, with a pin for each | `catalog/sources/**`, `tests/pins/**`, a reader only if 1.1a found none | 1.1a | a test reads each from its pin | all |
| 1.0s | The question `standard` | `unify/questions.py`, `opening.py` | 1.1b, 1.0t | no `standard` question opens for a standard that is not landed; a quote that is not in the standard's text is refused | the spine |
| 1.3 | `derive`: the recorded answers become groups and proposed `change` rows, with today's lists, crosswalks, mappings and `proposed/global-sources.yaml` as groups a person made; scored. With it 1b.2 | `unify/derive.py`, `runner/__main__.py` | 2.4a, 1.0t | the figures for each kind of question and each look; with the network off the same rows; adding a term asks nothing again; a second run prints `0 changes proposed` | the spine |
| 1.3a | (lead, in sessions) Every kept source is asked about, nine tenths first (section 1) | no code | 1.0c, 1.0t | `ask --dry-run` prints `0 open` | all |
| 1.4 | `align` | `unify/derive.py` | 1.0s, 1.3 | as the task says | the spine |
| 1.5b | `property`, `term`, `mapping` (SSSOM's columns), `change` and `profile` published, each with a card | `unify/steps.py`, `runner/cards.py`, `catalog/minetl/rebuild/facets.yaml` | 2.8b, 2.4a | the cards' test; a second run uploads nothing | 2.5, 1.3 |
| 1.5c | Code generated for the names code uses, and for no other | `contracts/**`, the generator | 1.5a | a property added by a change needs no generated file | the spine |
| 1.6 | The golden measures as rows of `check`, and on the page Model | `unify/checks.py`, `runner/guide.py` | 2.8b, 1.3 | as the task says | 3.x |
| 1.7 | The comparison with today's list | `unify/derive.py`, a table in this folder | 1.3a, 1.3 | as the task says | all |
| 1.8 | The tenth left out, as section 1 rules | `unify/derive.py` | 1.3a | the two shares are printed | all |
| 1b.1 | E7, only with a key and the owner's word. Before the first paid run a retry carries the stored `Call.reason` as an escaped block of its own, never to the second look. Estimated cost of all 522 tables at both looks on Haiku 5.5: 4 to 8 dollars, most of it thinking | `docs/COSTS.md` | the owner | as the task says. **Nothing waits for it** | |

Group 0, and the two changes built with this one.

| | Task | Files | Needs | Check | Beside |
|---|---|---|---|---|---|
| 0.6 | The Hub adapter sends files first and commits once | `services/hf.py`, `store/publisher.py`, `runner/hub.py` | a private scratch dataset (section 6) | as the task says. Needed before the first live publish of these tables, not before the loop on the pinned store | all |
| E1 | `errata-sources` 1 | `contracts/paths.py`, `runner/catalogue.py` | L1 (it changes `runner/catalogue.py`) | its `tasks.md` | the spine |
| E2 to E5 | `errata-sources` 2 to 5, in that order; 4 beside 2 | its `tasks.md` | E1 | its `tasks.md` | the spine |

## 5. After the first loop

| | Task | Files | Needs | Check | Beside |
|---|---|---|---|---|---|
| 3.1a | The format-2 mappings that need no query, from `rows-final` | `catalog/mappings/<source>/`, golden facts | 2.1d, 2.1c | a golden fact each | 3.1b, 3.1c |
| 3.1b | The mappings that need queries, a pull request for each country | the same, other folders | 2.1e | a golden fact each | 3.1a, 3.1c |
| 3.1c | The three format-1 mappings, which no producer reads today | the same, other folders | 2.1c | a golden fact each; nothing to compare with | 3.1a, 3.1b |
| 3.1r | A Sonnet worker: the `readers` that take depth, length and width out of text (`WORK_EXTENT` and the like), 29,829 values of this source; parity fails without it, so before 3.5 and the cutover. Two mappings name `readers`: `au_qld_minocc` (`dimensions_v1`) and `au_qld_minocc_db` (`dimensions_v1`, `depth_phrase_v1`, `location_note_v1`, `mining_field_v1`, `old_tenure_v1`, `url_v1`) | `unify/readers.py`, `unify/map.py` | 2.1e | the golden facts marked `by_reader` hold, one statement each | 3.1, 3.3 |
| 3.2a | Errata of a record laid over the table in `map_table`, read from the shadow of its source; `erratum_use`; an `unlink` holds for the whole group. Until then `map_table` takes `errata` and applies none | `unify/map.py`, `unify/steps.py`, `runner/errata.py` | 2.8a, E3 | the scenarios of the `errata` delta but "About a column" | 3.1, 3.3 |
| 3.2b | An erratum about a column is a `change` of origin `curated` | `unify/changes.py` | 3.2a, 2.4b | "About a column"; it outranks the loop's row | 3.1 |
| 3.3 | Workings, places and their links kept; a compiled source; `compiles` on the three Geoscience Australia sources and on `au_vic_mineralp` | `unify/link.py`, `unify/join.py`, mappings | 3.1 | as the task says | 3.2, 3.4 |
| 3.4 | The checks of section 11 as rows of `check`, the guard on lost records among them | `unify/checks.py` | 2.8b | a failing fixture each | 3.1 to 3.3 |
| 3.5 | `unify --compare-edition 13`, and the list of wanted differences. 3,926 tenure keys differ from the frozen ones by design (they are the publisher's codes, under `au_qld_tenure`) | `unify/compare.py`, `PARITY.md` | 3.1 to 3.4, 3.1r | `unexplained differences: 0` | 3.6 |
| 3.6 | Precision and recall of each matching method and each proposer in `check`, and on the cards | `unify/checks.py`, `runner/cards.py` | 3.4, 1.3 | as the task says | 3.5 |
| 3.7 | Delete `runner/compact.py`, the alias and conflict tables, `producers/{statement,site,resolve}.py` and their wiring. The document producers stay until group 5. **See section 6** | those, `runner/{run,cycle}.py`, `facets.yaml` | 3.5 | no import of them remains. A row is written at the start of a run, and only a finished run is published, since a killed one leaves files of two runs; the published files have the common row columns | |
| 3.8 | A source under a binding licence | `unify/steps.py`, `unify/choose.py` | 2.8b | as the task says | 3.1 to 3.4 |
| 3.9 | Held for the cutover | | the owner | | |
| 4.1a to 4.1e | `rename`, `merge`, `split`, `restructure`, `choose`: one pull request each, in that order. `rename` also rewrites `range`, `of`, `from`, SQL and mappings, and needs an order within a run | `unify/trial.py` | 2.5 | a fixture that passes and one that fails | group 5 |
| 4.2 | `pinned` | `unify/trial.py`, `unify/model.py` | 4.1a | as the task says | group 5 |
| 4.3 | Whole or not at all | `unify/steps.py`, `runner/publish_facets.py` | 0.6, 2.8b | a run killed after the trial leaves both as they were | 4.1 |
| 4.4 | The digest, the changelog of each card, the history on the page Model | `unify/digest.py`, `runner/{cards,guide}.py` | 2.4b | `test_guide.py`; the wording check runs on the digest | 4.1 |
| 4.5 | `ontology adopt`; lists live in `minetl/terms.yaml` | `unify/changes.py`, `runner/__main__.py` | 4.1 | as the task says | 4.4 |
| 5.1 | `document` mapped by rows; `file` points to a `blob_origin` | `catalog/mappings/<source>/`, `unify/map.py` | L1, 3.1 | as the task says | group 4 |
| 5.2 | `piece`; `chunk` becomes its kind `passage` | `unify/piece.py`, `producers/{chunk,text}.py` | 5.1 | as the task says | group 4 |
| 5.3 | `site_document` and `document_extent` become `link` rows and a property | `unify/link.py`, `producers/{resolve,extent}.py` | 5.2 | the same counts by method | 5.4 |
| 5.4 | A statement read from a document. Whatever asks a model goes by the steps of the change `model-tiers`, built first | `unify/map.py`, `unify/choose.py` | 5.2 | as the task says | 5.3 |
| 6.1a | `catalog/rules.yaml` and its loader: scope, fields, mode, budget; no `trigger` | `unify/rules.py`, `catalog/rules.yaml` | 2.0 | a rule with `trigger` is refused | anything |
| 6.1b | The reconciler and `attempt`; a plain gap may then be `pending`, `error` or `not_fillable` | `unify/rules.py`, `unify/steps.py` | 6.1a, 2.8b | as the task says | group 5 |
| 6.2 | Nothing on the reading side can write | an architecture test | 6.1b | the test | |
| 6.3 | The guide's banners go, part by part | `docs/guide/**` | each group | `test_guide.py` | |

## 6. For the owner

Not decided here.

1. **`errata-sources` 3 removes the source `xx_minetl_errata` from the public store**, with its snapshots, its table and
   its card. That is a deletion of published data and its history, which needs a yes each time.
2. **Task 3.7 takes the tables `site_alias`, `site_conflict`, `site_member` and today's `statement` and `site` out of the
   public facets dataset**, replaced by `member`, `cell` and the new tables. D174 allows a rebuild that replaces; whether
   tables that go for good need a yes is the owner's reading of the same rule.
3. **Task 0.6 needs a private scratch dataset on the Hub**, free, allowed once before. Deleting it afterwards is again a
   deletion; it can also be left.
4. **`s9-app-tables` asks, and nobody has answered:** the app reads `site_profile`, `vocabulary`, `site_geography` and
   `places`, and no change builds tables of those names. Views a consumer makes, or tables built here, is a question of
   the cutover.
5. **E7 (1b.1)** stays a paid test that only the owner starts.

## 7. The other open changes

| Change | Open | Ruling | Reason, and where each open task goes |
|---|---|---|---|
| `choose-in-slices` | 0 of 4 | **keep**, built with group 2 | it is one piece of work with its own requirement. 1.1 and 1.2 are row S1; 1.3 and 1.4 are checked in 2.8b |
| `unify-inputs` | built, unmerged | **keep**, land first (L1) | 2.6b needs its key spaces, 5.1 its `blob_origin` |
| `errata-sources` | 0 of 5 | **keep**, beside the spine | 3.2a reads shadows. Its tasks now name files and checks |
| `fetch-checks` | proposal only | **keep**, a change of the source layer | P4, P6 and H2 judge a fetch, and parity needs them before the cutover. Not Unify's |
| `later-shared-work` | no tasks | **keep as an outline, corrected** | its lines on spending and inference contradicted what is decided (a `trigger`, claims through a service that stays up) and what is built. Struck there, with where each went |
| `s2-first-publish` | 2.2, 5.1, 5.2 | **close by archiving**, the lead's | 2.2: fetching and decoding are held by `test_cycle.py` (slow tier); the half about the old `site` build goes with that build, and its promise is `choose-in-slices` 1.3 and 1.4. 5.1 and 5.2 are its closing check. Its `publish` requirements are in no spec in force, so its folder is not to be deleted before it is checked against the code and archived |
| `s3-reader-proof` | part B, 9 tasks | **keep on hold** | it measures a layout parser; only `s6` needs it. It installs tools, so it follows the rule on declared versions when taken up |
| `s4-document-text` | 4.1, 4.2 | **keep on hold** until group 5 | both describe `chunk`, which 5.2 turns into `piece`. They are done or ruled out with 5.2 |
| `s5-links` | B.1 to B.5 | **keep on hold** until 5.2 to 5.4 | readers over passages give statements and links in Unify's tables. A change of its own above group 5 |
| `s6-document-layout` | 0 of 12 | **keep on hold** | needs `s3`, and the rules of 6.1 |
| `s7-live-self-healing` | E.7 | **keep; the lead does E.7 and archives it** | a measurement on the real store, which depends on nothing here. Its facets stage is replaced by 2.8 and 3.7: its `operations` delta is checked against the code then |
| `s8-add-source` | A.5, A.6, B.1 to B.5 | **keep on hold, one part folded** | drafting a mapping from names and types is dropped from it: a new source starts by itself (2.3), and names alone score 0.58. The entry, storage, extent and the text beside a document are the source layer's. B.1 may be built already (`test_storage_modes.py`): the lead checks |
| `s9-app-tables` | 0 of 6 | **keep on hold** until 3.5 | the cutover's tables, over views of Unify's. Question 4 above |
| `model-endpoint` | 0 of 11 | **approved by the owner, 2026-12-30, on condition that its task 1.0 passes** | built after `unify-ai` is merged; nothing here waits for it |

**Dropped, so that nothing goes silently:** from `s8-add-source`, "a draft mapping with column-to-property suggestions
from names and types"; from `later-shared-work`, a rule's `trigger`, claims taken in through a Worker writing D1, lanes
with budgets, and embeddings by a local model. Nothing else.

**Proposed and not done:** no folder is deleted and no change is archived by this branch.
