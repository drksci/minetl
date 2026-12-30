# Tasks

Approved 2026-12-28. The order is the review's: what could prove the design wrong
comes first. Each group can be built, shown and stopped on its own. Each task names its check.

## 0. Paper and measures

- [x] 0.1 The owner has read `docs/guide/unify.md` and answered the three questions. Check: recorded in proposal.md.
- [x] 0.2 E1: convert the 36 real mappings to rows and shape queries by script; write the queries of `Resources`, `Explorer`, `Gen_Model` and `Det_Model`, which the review did not run. Check: the list of what does not fit is in design section 16, and is empty or each item is a shape query; no fact is added to the closed list without a change to the design.
  - Run 28 December: the closed list did not hold every mapping, and the design changed (section 4).
  - Run again 29 December with the settled form and the architect's rulings (design section 16): all accounted for.
    397 columns wait for the AI step as `not_understood`: open, not failed.
- [x] 0.3 E4, first: LinkML at run time. Check: design section 3 says which reader loads the file, with the measured time.
  - Our own loader, plain YAML and pydantic: 0.17 s and 28 MB. LinkML is not run.
- [x] 0.4 E3, E2: the ordered join with refusals at 10 million records; mapping by part; choosing one dense area. Check: figures in design section 10.
  - 28 December: figures in design section 16, a line in section 10. Choosing by area does not hold: change `choose-in-slices`.
- [x] 0.5 E8 is dropped: no local embedding model (design section 3). Check: no task, setting or dependency names one.
- [ ] 0.6 E9: the Hub adapter sends files first (`preupload_lfs_files`) and commits once. Check: a commit of 500 files on a private scratch dataset is whole; killed between the sending and the commit, a reader sees the earlier commit, and the next run sends nothing twice.
- [x] 0.7 ADRs: our own matching rules (0011); the trial and its bounds (0012); mapping blocks and their query writer (0013, with its measured size, which is the owner's to agree again); the correction of ADR 0003 (0014). Check: `openspec validate --all --strict`.
- [x] 0.8 Close `mapping-as-built` and `errata-application` into this change; re-base `s4-document-text`, `s5-links`, `s6-document-layout` and `s9-app-tables` on design sections 8 and 11. Check: `openspec list` shows no change that contradicts this one.
  - 28 December: `mapping-as-built` and `errata-application` archived without their specs; three requirements are in
    this change's `errata` delta and the 11 decisions are task 3.9.
  - 29 December: the four re-based; each proposal says what changed. Two requirements came here from `s5-links`.
- [x] 0.9 Ask the source layer for the eight things of design section 14, the catalogue for the order of key spaces, and tell the lead that P4, P6 and H2 are in no change. Check: a change's proposal lists each.
  - `unify-inputs` (what is left of the eight, and key spaces); `fetch-checks` (P4, P6, H2), a proposal only.
- [x] 0.10 Named only, not part of this change: `joined-text-words`, a small change of its own for the words broken by a space in the text published today (review R4: at least 5,118, in up to 7,407 sites). Check: the lead has opened it or ruled on it.
  - Ruled 29 December: no change of its own, and the frozen pipeline's rule stays (a space in a word is a fault, not
    live breakage, D172). The `Text` query of task 2.1 joins it right and replaces what is published.

## 1. `derive`: the model proposes

- [ ] 1.0 (built: `vocabulary`, `change`, `table` and `code`; `standard` is to come) The questions, the record, the providers `session` and `anthropic`, the settings and the command (design section 5, "Questions and answers"). Check: `tests/minetl/rebuild/unify`, with no network: an answer that breaks its schema or its checks is refused with the reason; a second run asks nothing; the SDK is pointed at a local fake; with no key or no cap left nothing is sent.
- [x] 1.0a `relations`: repeats and codes measured by a join before anything is asked (design section 5). Check: a test for each scenario of its requirement; a second run makes none; found, missed and set aside wrongly are in design section 5.
- [x] 1.0b The `vocabulary` question, version 2: record dates listed, `system` narrowed, `depends_on` and `several`, a definition for every listed property, terms with their number, places and roles. One version for all of it, with the review's findings. Check: a test that each listed property has a definition, and that no definition or term names a column of a mapped source; the answers of round one are not taken for version 2.
- [x] 1.0d After the second review: questions of version 3; codes only as declared or named, no join on a run, a blank is a difference; one ledger and one lock of the machine; what is free, a try or a stop; one place for a moved property, or a counted dispute. Check: a test for each that fails without its fix (`tests/minetl/rebuild/unify`). Versions 2 and 3 share no answer: round two is not asked again.
- [ ] 1.0c Round two: `au_nt_modat` and `au_tas_minocc` held out, the first four apart. Check: the lead's scores of both, beside round one, in the change; nobody who wrote or answered the questions opened the mappings of the held-out sources.
- [ ] 1.1 Entries for the standards as sources (INSPIRE Mineral Resources, EarthResourceML, GeoSciML, the CGI vocabularies), landed as rows of element, label, definition, parent. Check: a test reads each from a pinned copy; the licence of each is recorded as stated. Until then no `standard` question opens.
- [x] 1.2 `profile` for every stored column and coded value, memoised on the table's content hash. Check: a second run makes none; no row of data is in the table; no value of a column that names people is.
- [ ] 1.3 The recorded answers to `vocabulary`, `table`, `code` and `change` become groups and proposed changes, with today's lists, crosswalks, mappings and `proposed/global-sources.yaml` as groups a person made. Check: scored against the curated mappings, which the model is not shown; the figures are printed for each kind of question and each look.
- [ ] 1.3a Every kept source is asked about, in the session, in packs. Check: `ask --dry-run` prints `0 open` for them.
- [ ] 1.4 `align`: a match is `exact`, `close`, `broad` or `none` with the definition quoted. Check: a quote that is not in the standard's text is refused; a test; the depth of a working is not matched to the deposit's.
- [ ] 1.5 `property`, `term`, `mapping` and `change` are published from the file and the applied changes; code is generated only for the names code uses. Check: a property added by a change has its column after the next build with no file edited.
- [ ] 1.6 The golden measures as rows of `check`, and on the schema page. Check: a failing fixture for each measure; only coverage and the measures that must be none stop a change.
- [ ] 1.7 The comparison with today's list: found again, not found, new. Check: the table is in the repository, and every property of today's list that was not found has a sentence.
- [ ] 1.8 The vocabulary worked out with a tenth of the sources left out. Check: the two shares are printed.

## 1b. Folded into group 1 (the owner, 28 December)

- [ ] 1b.1 E7, when a key is set and the owner says so: both models on the curated mappings, one left out; the tokens of ten tables, thinking included. Check: figures in `docs/COSTS.md`; under the agreed amount.
- [ ] 1b.2 A rebuild with the network off gives the same `mapping` from the recorded answers; adding a term asks nothing again. Check: a test.
- [x] 1b.3 The blind second look is compared with the first, and what they disagree on waits. Check: a test.

## 2. One loop, end to end, on four sources

Built before the rest of group 1: [plan.md](plan.md) has the order, the files of each task and what can run beside it.

- [x] 2.0 The names, columns and schemas of the layer's tables in `contracts`, with `curated`, `mapping_origin`, `unknown` and `not_applicable`. Check: the scenarios of the `naming-and-contracts` delta; a conformance vector for each name and for a record's URN.
- [x] 2.1a The closed list as a pydantic model, and the loader of a source's mapping and its queries. Check: an unknown key fails and names it; a bare `of` that is no column, and `out_of_scope` on a column, are refused; `Location` of design section 4 loads as two blocks.
- [x] 2.1b `select_of`, a block at a time: a query sees the stored table with `_row` and `_ord` (the order of the file; no stored column), and gives its `item` number; the part `label`; what the writer always does (design section 4). Check: a test for each key and part; two rows that say two things have two statement ids.
- [x] 2.1c `map_table`: codes, units, and `applies`, the first that holds; each value checked by its type and by the bounds its property states. Check: a fixture for each, and a right and a wrong value for every type and bound.
- [x] 2.1d The mappings of `au_qld_minocc` and `cz_cgs_dulni_dila` as blocks. Check: their golden facts; the counts of design section 4.
- [x] 2.1e The mapping of `au_qld_minocc_db` as blocks and queries. Check: its golden facts; `OreObs` gives a statement for every value; the counts of `Text` below.
  - `Text` of `au_qld_minocc_db` is cut at 254 characters in the middle of a word, and today's rule (`text_join_v1`)
    puts a space there. Measured (review R4): of 6,202 cuts between two letters in full rows, 5,118 make a known word
    only when joined with nothing, in up to 7,407 sites; in shorter rows 1,060 need the space. The query joins with
    nothing after a piece of 254 characters or more, else a space. Check: a word cut at 254 characters is whole and a
    short piece keeps its space; over the stored table, a cut word counts as broken when the joined word stands whole
    elsewhere and a half does not, and as glued the other way round: broken falls, and glued rises by less. Counts only.
- [x] 2.2 Every stored column is set aside, has a row in a block with no query, or is read by a query; every column a query gives has a row; an unknown key fails. Check: a test for each, and one for a table of two blocks that says no column twice.
- [x] 2.3a Gaps and the bounds on a table's facts: kind, key, key space, language, country, distance (design section 5). The key bound holds only where a block's rows are its records. Check: a fixture for each bound, passing and failing; a table whose rows speak of another record is not called keyless.
- [x] 2.3c Agreed answers become proposals, and the precision of a proposer is scored on the curated mappings with the source left out and handed to the bar by its exact author. Check: a proposal for each agreed row and code, none for what differs.
- [ ] 2.3b (lead) The unseen source is named here before the run, and the four are run. Check: the first success criterion of the proposal; the unseen source is mapped by the run, or its `change` rows say why not. The unseen source is `es_igme_mine_workings` (chosen 31 December 2026, before the run).
- [x] 2.4a `change` rows are read, written and laid over the file. Check: a property added by an applied row has its column after the next build with no file edited.
- [x] 2.4b `trial` and `settle` for `map` and `add`; the baseline is the file and the applied changes. Changes to one table are tried as one, then the run's set once. Check: a rebuild from nothing, with the engine's state deleted, gives the same tables and decides no change again; two columns that each pass and contradict each other are not both applied.
- [ ] 2.5 A change that fails on a later build is undone by an `undo` row. Later changes that name what an undo takes away are tried again in the same run. Check: a test changes a column from feet to metres under a person's row and under a proposed one; a merge undone after columns were mapped to it leaves no row naming a property that is gone. The merge half is checked with 4.1b.
- [x] 2.6a Pairs as `link` rows, by erratum, statement, place and name, and place; the name key. Check: golden pairs; two names that differ by a commodity keep two keys.
- [x] 2.6b `join` with the key spaces' numbers and distance in the order, `member`; ids by the order key spaces joined. Check: the result does not depend on the order of pairs; adding a source to a built fixture ends no id; a correction joins two records of one key space.
- [x] 2.7a The choice as one generated query; `cell` with tolerance; the reasons `invalid`, `not_applicable` and `unknown` (`not_asked` comes with 2.7b, the other three with 6.1b). Check: the Lady Jane example of the guide as a test; a test for each reason.
- [x] 2.7b The kinds' tables with qualifiers and accuracy, and computed properties. Check: a property added to a fixture's vocabulary has its column with no code edited; a value said as "at least" keeps its qualifier.
- [x] 2.8a The command `unify --only`; map is a step for each table, memoised on what it reads, and `statement` is written whole. Check: a changed code row redoes one table; a second run maps none.
- [x] 2.8b Pairs, the join, the staging by area, the choice and `check` as steps; the area files are written whole. Check: a changed code row redoes one table and its areas (run row counts); a second run does nothing.
- 2.9 moved to `unify-inputs` (`catalog/key_spaces.yaml`), which task 2.6b needs.
- [ ] 2.10 A column whose profile changed (type, description, unit or codes) is a gap again, and its table keeps its last statements until the row is tried. Check: a fixture changes a column from a number to text.

## 3. Every mapped source, and parity

- [ ] 3.1 The other mappings as rows and queries, in the three parts of [plan.md](plan.md). Check: a golden fact each.
- [x] 3.1r The readers that take depth, length and width out of text, as the mappings name them ([plan.md](plan.md), row 3.1r), before 3.5 and the cutover. Check: a golden fact each.
- [ ] 3.2a Errata of a record applied in `map_table`, read from the shadow of the table's source (`errata-sources`); `erratum_use`. Check: the scenarios of the `errata` delta but "About a column".
- [ ] 3.2b An erratum about a column. Check: "About a column"; it outranks the loop's row.
- [ ] 3.3 Workings, places and their links are kept (O8, O9); a compiled source joins one site and links to the rest. Check: counts against the frozen edition; a fixture with a national list.
- [ ] 3.4 The checks of design section 11 as rows of `check`. Check: each has a failing fixture.
- [ ] 3.5 Compare with the frozen edition. Check: `unexplained differences: 0`, and the list of wanted ones is in the repository.
- [ ] 3.6 Precision and recall of each matching method and each proposer in `check`. Check: the figures are on the cards.
- [ ] 3.7 Delete `compact.py`, the alias and conflict tables, and the wiring of the old `statement` and `site` producers; those of documents stay until group 5. Check: no import of them remains.
- [ ] 3.8 A source under a licence that binds what is made from it (OpenStreetMap) has files of its own and takes no part in the choice of an area's files. Check: a fixture with such a source; no row of `cell` or of a kind's table names a statement of it; ADR 0005's check passes on the files.
- [ ] 3.9 At the cutover: the 11 decisions on documents and grouped sites become rows of the shadows of their sources (`errata-sources`), and their YAML and its reader are deleted in the same step (from `errata-application` 1.5). Check: `errata` reports them `applied`, and nothing in `src/` reads `documents` or `members` from `catalog/dossier/sites/`.

## 4. The whole change path

- [ ] 4.1 `rename`, `merge`, `split`, `restructure`, `choose`, each with its bound. Check: a fixture that passes and one that fails for each; a failed one is `waiting` with its figures.
- [ ] 4.2 `pinned`. Check: a proposal against a pinned property is recorded as blocked and changes nothing.
- [ ] 4.3 Changes of a run go live in one commit with their tables, or none does. Check: a run killed after the trial leaves the vocabulary and the tables as they were.
- [ ] 4.4 The weekly digest, the changelog of each card and the schema page's history, generated from `change`. Check: `test_guide.py`; the wording check for access and safety runs on the digest.
- [ ] 4.5 `ontology adopt`. Check: after it, a build from the file alone gives the same tables.

## 5. Documents

- [ ] 5.1 `document` mapped by rows from the listing; `file` points to a `blob_origin`. Check: a golden fact; an unfetched file has an origin and no SHA-256.
- [ ] 5.2 `piece` from the publisher's text, keyed by content; `chunk` becomes its `passage` kind. Check: one file in two reports is read once.
- [ ] 5.3 `site_document` and `document_extent` become `link` rows and a property. Check: the same counts by method.
- [ ] 5.4 A statement read from a document carries file, page, box and quote, and takes part in the choice. Check: a fixture report gives a depth that a register outranks.

## 6. Rules

- [ ] 6.1 `catalog/rules.yaml`, with no `trigger`, and the reconciler; `attempt`. Check: a killed run is made good by the next; a second run does nothing; a limit is kept.
- [ ] 6.2 Nothing on the reading side can write. Check: an architecture test.
- [ ] 6.3 The guide's Unify page loses its proposal banner, part by part, as each group is proven. Check: `test_guide.py`, and the drawings.
