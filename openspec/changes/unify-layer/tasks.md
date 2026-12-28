# Tasks

Approved 2026-12-28. The order is the review's: what could prove the design wrong
comes first. Each group can be built, shown and stopped on its own. Each task names its check.

## 0. Paper and measures

- [x] 0.1 The owner has read `docs/guide/unify.md` and answered the three questions. Check: recorded in proposal.md.
- [ ] 0.2 E1: convert the 36 real mappings to rows and shape queries by script; write the queries of `Resources`, `Explorer`, `Gen_Model` and `Det_Model`, which the review did not run. Check: the list of what does not fit is in design section 16, and is empty or each item is a shape query; no fact is added to the closed list without a change to the design.
  - Run 28 December; figures in design section 16. **Not ticked: the check fails.** The list is not empty and not every item
    is a shape query, so it needs a change to the design.
  - **Design changed 28 December** (section 4, "After milestone 0"): blocks, one part and one reason added, each misfit
    settled. Converted again on paper only. **To tick:** run the script with the final list; the list is empty.
  - Run again 29 December with the settled form (design section 16). **Not ticked:** four things are left over: 397
    columns today's mapping never names, 6 staged tables with no true reason, 1 other register's key, and words whose
    code row names no term.
- [ ] 0.3 E4, first: LinkML at run time. Check: design section 3 says which reader loads the file, with the measured time.
  - Measured 28 December; figures in design section 16. Section 3 is amended on another branch.
- [x] 0.4 E3, E2: the ordered join with refusals at 10 million records; mapping by part; choosing one dense area. Check: figures in design section 10.
  - 28 December: figures in design section 16, a line in section 10. Choosing by area does not hold: change `choose-in-slices`.
- [ ] 0.5 E8: the free form's embedding model, as the review measured it (10.4): `onnxruntime` 1.23.2 and `paraphrase-multilingual-MiniLM-L12-v2`, quantised, about 140 MB together. **Downloaded only after the owner's yes.** Check: its score at grouping the stored columns is in design section 3; `docs/COSTS.md` says it costs nothing.
- [ ] 0.6 E9: the Hub adapter sends files first (`preupload_lfs_files`) and commits once. Check: a commit of 500 files on a private scratch dataset is whole; killed between the sending and the commit, a reader sees the earlier commit, and the next run sends nothing twice.
- [x] 0.7 ADRs: our own matching rules (0011); the trial and its bounds (0012); mapping blocks and their query writer (0013, with its measured size, which is the owner's to agree again); the correction of ADR 0003 (0014). Check: `openspec validate --all --strict`.
- [ ] 0.8 Close `mapping-as-built` and `errata-application` into this change; re-base `s4-document-text`, `s5-links`, `s6-document-layout` and `s9-app-tables` on design sections 8 and 11. Check: `openspec list` shows no change that contradicts this one.
  - **Read 28 December, for the architect to decide.** Decided the same day: `mapping-as-built` and
    `errata-application` are archived without their specs; the three requirements are in this change's `errata` delta
    and the 11 decisions are task 3.9; a conflict of two errata holds the table (design section 7), not the source;
    `exclude_keys_in` is answered in design section 6. **Still to do before the tick:** the re-basing of the four
    changes below, which is the lead's with each change's owner.
  - `mapping-as-built` (7 of 8): 2.1 is answered by the approval. None of its seven requirements was true as written,
    and "Cell state" (a cell has a value or a missing reason) contradicts design section 7, where `cell` holds values
    and a kind's table holds the reasons. Needs: archive **without** syncing its specs. One of its known faults is in no
    design section: `exclude_keys_in`, which says which records become sites, is read by no code.
  - `errata-application` (0 of 5): `unify-layer`'s `errata` delta has only "one shape" and "applied when a table is
    mapped". Needs: move over "every use is published", "only what an erratum touches is rebuilt", "nothing is published
    half corrected", and its task 1.5 (the 11 decisions on documents and grouped sites), which no task here has; then
    archive without syncing. One difference to rule on: it holds a source's facets on a conflict, design section 7 a
    table's partition.
  - `s4-document-text` (17 of 20; 4.1, 4.2, 5.6 open): what is built stays until milestone 5. Its two other deltas
    (batches and bodies in `landing`; producers by declaration in `facets`) are not Unify's and can be archived as built.
    Needs re-basing: `chunk` becomes `piece` of kind passage, keyed by content and not by document; `document` is mapped
    by rows, so its removal of authors and issued date (5.2) is reversed by design section 8.
  - `s5-links` (6 of 12): group A is built; `site_document` becomes `link` rows and `document_extent` a property
    (unify 5.3). Contradiction: it leaves out a row whose required relation points nowhere; design section 6 keeps the
    link with an empty `to_id`. Group B writes three mention tables that the design has not: rewrite as readers over
    `piece`. Its rule that OpenStreetMap rows stay in files of their own licence has no counterpart in the design, whose
    kinds' tables are by area: **a gap**.
  - `s6-document-layout` (0 of 12): its elements are kinds of `piece`, whose id is by content, page and ordinal, not by
    document. Needs: that change of id and of tables, and its selection rule in `catalog/rules.yaml`. Keep on hold.
  - `s9-app-tables` (0 of 10): it calls today's rules unchanged over `site`, `site_member` and `statement`, whose
    columns and names this design changes, so "unchanged" cannot hold. Needs: hold until milestone 3, or a view of the
    new tables in the old shape. The architect's choice; it decides what the cutover waits for.
- [ ] 0.9 Ask the source layer for the eight things of design section 14, the catalogue for the order of key spaces, and tell the lead that P4, P6 and H2 are in no change. Check: a change's proposal lists each.
  - **Read 28 December.** `table-identity` lists the eight: 1 to 4 and 6 it does; 8 is not needed; **5 (types that do
    not drift) it hands to Unify, and no task here has it**; 7 (`blob`, `blob_origin`) is to be a change of its own,
    which is not opened and which milestone 5 needs.
  - **In no change:** the number of a key space (catalogue), which milestone 2 needs; P4, P6 and H2 (the checks on a
    fetch, the hold on rows lost, the limits in the source entries).
- [ ] 0.10 Named only, not part of this change: `joined-text-words`, a small change of its own for the words broken by a space in the text published today (review R4: at least 5,118, in up to 7,407 sites). Check: the lead has opened it or ruled on it.

## 1. `derive`, free

- [ ] 1.1 Entries for the standards as sources (INSPIRE Mineral Resources, EarthResourceML, GeoSciML, the CGI vocabularies), landed as rows of element, label, definition, parent. Check: a test reads each from a pinned copy; the licence of each is recorded as stated.
- [ ] 1.2 `profile` for every stored column and coded value, memoised on the table's content hash. Check: a second run makes none; no row of data is in the table.
- [ ] 1.3 `group`, with today's lists, crosswalks, mappings and `proposed/global-sources.yaml` as groups a person made. Check: scored against the curated mappings with one source left out; the figures are printed for each kind of evidence.
- [ ] 1.4 `align`: a match is `exact`, `close`, `broad` or `none` with the definition quoted; the free form never says `exact`. Check: a test; the depth of a working is not matched to the deposit's.
- [ ] 1.5 `property`, `term`, `mapping` and `change` are published from the file and the applied changes; code is generated only for the names code uses. Check: a property added by a change has its column after the next build with no file edited.
- [ ] 1.6 The golden measures as rows of `check`, and on the schema page. Check: a failing fixture for each measure; only coverage and the measures that must be none stop a change.
- [ ] 1.7 The comparison with today's list: found again, not found, new. Check: the table is in the repository, and every property of today's list that was not found has a sentence.
- [ ] 1.8 The vocabulary worked out with a tenth of the sources left out. Check: the two shares are printed.

## 1b. `derive` with a model (needs the owner's yes to question 1)

- [ ] 1b.1 E7: both models on the curated mappings, one left out; the tokens of ten tables, thinking included. Check: figures in `docs/COSTS.md`; under the agreed amount.
- [ ] 1b.2 The model as one more proposer, under a cap that is checked before each call; each call recorded in `inference_call`, keyed by the question's version and the column's profile. Check: a rebuild with the network off gives the same `mapping`; adding a term asks nothing again.
- [ ] 1b.3 The blind second look; judgement terms refused. Check: a test for each.

## 2. One loop, end to end, on four sources

- [ ] 2.1 `select_of` and `map_table`, a block at a time; queries with `_row` and their `item` number; the part `label`; what the writer always does (design section 4); `applies`, the first that holds. Check: golden facts for `au_qld_minocc`, `au_qld_minocc_db` and `cz_cgs_dulni_dila`; the counts of design section 4; `OreObs` gives a statement for every value.
- [ ] 2.2 Every stored column is set aside, has a row in a block with no query, or is read by a query; every column a query gives has a row; an unknown key fails. Check: a test for each, and one for a table of two blocks that says no column twice.
- [ ] 2.3 A table gap: kind, key, key space, language, country, distance, with the bounds of design section 5. Check: the unseen source is mapped by the run, or its `change` rows say why not.
- [ ] 2.4 `trial` and `settle` for `map` and `add`; the baseline is the file and the applied changes. Changes to one table are tried as one, then the run's set once. Check: a rebuild from nothing, with the engine's state deleted, gives the same tables and decides no change again; two columns that each pass and contradict each other are not both applied.
- [ ] 2.5 A change that fails on a later build is undone by an `undo` row. Later changes that name what an undo takes away are tried again in the same run. Check: a test changes a column from feet to metres under a person's row and under a proposed one; a merge undone after columns were mapped to it leaves no row naming a property that is gone.
- [ ] 2.6 `link` rows, `join` with the key spaces' numbers and distance in the order, `member`; ids by the order key spaces joined. Check: golden pairs; the result does not depend on the order of pairs; adding a source to a built fixture ends no id; a correction joins two records of one key space.
- [ ] 2.7 The choice as one generated query; the kinds' tables with qualifiers and accuracy; `cell` with tolerance; the seven reasons. Check: the Lady Jane example of the guide as a test; a test for each reason.
- [ ] 2.8 `statement` and the area files are written whole, memoised on what each step reads. Check: a changed code row redoes one table and its areas (run row counts); a second run does nothing.
- [ ] 2.9 `catalog/key_spaces.yaml`: one line a key space with its own source, in the order they joined. Check: adding a source to a built fixture adds one line at the end and ends no id; a block of another source that names a key space makes no thing.
- [ ] 2.10 A column whose type changed is a gap again, and its table keeps its last statements until the row is tried. Check: a fixture changes a column from a number to text.

## 3. Every mapped source, and parity

- [ ] 3.1 The other mappings as rows and queries. Check: a golden fact each.
- [ ] 3.2 Errata applied in `map_table`; column errata; `erratum_use`. Check: the scenarios of the `errata` delta.
- [ ] 3.3 Workings, places and their links are kept (O8, O9); a compiled source joins one site and links to the rest. Check: counts against the frozen edition; a fixture with a national list.
- [ ] 3.4 The checks of design section 11 as rows of `check`. Check: each has a failing fixture.
- [ ] 3.5 Compare with the frozen edition. Check: `unexplained differences: 0`, and the list of wanted ones is in the repository.
- [ ] 3.6 Precision and recall of each matching method and each proposer in `check`. Check: the figures are on the cards.
- [ ] 3.7 Delete `compact.py`, the alias and conflict tables, and the old producers' wiring. Check: no import of them remains.
- [ ] 3.8 A source under a licence that binds what is made from it (OpenStreetMap) has files of its own and takes no part in the choice of an area's files. Check: a fixture with such a source; no row of `cell` or of a kind's table names a statement of it; ADR 0005's check passes on the files.
- [ ] 3.9 At the cutover: the 11 decisions on documents and grouped sites become rows of the errata list, and their YAML and its reader are deleted in the same step (from `errata-application` 1.5). Check: `errata` reports them `applied`, and nothing in `src/` reads `documents` or `members` from `catalog/dossier/sites/`.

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

- [ ] 6.1 `catalog/rules.yaml` and the reconciler; `attempt`. Check: a killed run is made good by the next; a second run does nothing; a limit is kept.
- [ ] 6.2 Nothing on the reading side can write. Check: an architecture test.
- [ ] 6.3 The guide's Unify page loses its proposal banner, part by part, as each group is proven. Check: `test_guide.py`, and the drawings.
