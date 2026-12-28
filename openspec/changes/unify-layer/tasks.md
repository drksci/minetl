# Tasks

**Nothing here starts before the proposal is approved.** Each milestone can be built, shown and stopped on its own.
Each task names its check.

## 0. Before building

- [ ] 0.1 The adversarial review of design.md is answered in the design. Check: the review's file lists no open point.
- [ ] 0.2 The owner has read `docs/guide/unify.md` and answered the four questions. Check: recorded in proposal.md.
- [ ] 0.3 E1: convert the 38 mappings to rows by script; list what does not fit. Check: the list is in design section 16, and is empty or each item has a row fact.
- [ ] 0.4 E2, E3: time mapping by part, choosing one dense area, and the ordered join at 10 million records. Check: figures in design section 10.
- [ ] 0.5 E4, E5, E6: LinkML at run time, a UCUM unit library, DuckDB full-text search. Check: each claim in design is marked verified or replaced.
- [ ] 0.6 ADRs: our own matching rules; mapping rows and their query writer (if question 1 is yes); the correction of ADR 0003. Check: `openspec validate --all --strict`.
- [ ] 0.7 Close `mapping-as-built` and `errata-application` into this change; re-base `s4-document-text`, `s5-links`, `s6-document-layout` on design section 8. Check: `openspec list` shows no change that contradicts this one.
- [ ] 0.8 Ask `table-identity` for the seven things of design section 14. Check: that change's proposal lists them.

## 1. Vocabulary

- [ ] 1.1 `catalog/ontology/minetl.yaml` holds every kind, property, relation and term of today's files. Check: a test compares names and terms with the old files, then the old files are deleted.
- [ ] 1.2 `contracts` gets property and term names from the generated module. Check: the architecture test finds no bare attribute string.
- [ ] 1.3 `catalog_property` and `term` tables and `ontology_hash` are published. Check: a test reads them back from a folder lake.
- [ ] 1.4 The schema page's unify part is generated. Check: `test_guide.py`.

## 2. Mapping

- [ ] 2.1 `select_of` and `map_table` for `au_qld_minocc` and `cz_cgs_dulni_dila`. Check: golden records; counts equal design section 4.
- [ ] 2.2 Every column has a row or the load fails; an unknown key fails. Check: a test for each.
- [ ] 2.3 `mapping` is published in SSSOM's columns. Check: a test loads it with the SSSOM schema's required columns.
- [ ] 2.4 `statement` is written by table, as whole files, memoised on what the table reads. Check: a changed code row redoes one table (run row counts).

## 3. Matching

- [ ] 3.1 `link` rows by key space, stated link, place and name; the name key for any script. Check: golden pairs; the Czech names keep a key.
- [ ] 3.2 `join` and `member`; refusals as rows. Check: a property test that the result does not depend on the order of pairs.
- [ ] 3.3 Precision and recall of each method in `check`. Check: the figures are on the card.

## 4. Values, and parity

- [ ] 4.1 The choice as one generated query; the kinds' tables and `cell`. Check: the Lady Jane example of the guide as a test.
- [ ] 4.2 Computed properties; `missing` reasons. Check: a test for each reason.
- [ ] 4.3 Errata applied in `map_table`; column errata; `erratum_use`. Check: the scenarios of the `errata` delta.
- [ ] 4.4 The other 36 mappings as rows. Check: a golden record each.
- [ ] 4.5 The checks of design section 11 as rows of `check`. Check: each has a failing fixture.
- [ ] 4.6 Compare with the frozen edition. Check: `unexplained differences: 0`, and the list of wanted ones is in the repository.
- [ ] 4.7 Delete `compact.py`, the alias and conflict tables, and the old producers' wiring. Check: no import of them remains.

## 5. Adaptation, free

- [ ] 5.1 `gaps`, the four free proposers, `trial`. Check: on the curated mappings with one left out, precision and recall are printed for each proposer.
- [ ] 5.2 A row that fails its trial on a later build drops out. Check: a test changes the table's column.
- [ ] 5.3 A column erratum outranks a proposed row; the correction becomes a golden record. Check: a test.

## 6. Adaptation, by a model (needs the owner's yes to question 2)

- [ ] 6.1 E7: both models on the 38 mappings, one left out. Check: figures in `docs/COSTS.md`; under the agreed amount.
- [ ] 6.2 The question `of: column`, recorded in `inference_call`; a rebuild calls nothing. Check: a test with the network off gives the same `mapping`.
- [ ] 6.3 The second look; the caps on terms and properties a run; judgement terms refused. Check: a test for each.

## 7. Documents

- [ ] 7.1 `document` mapped by rows from the listing; `file` as SHA-256. Check: a golden record.
- [ ] 7.2 `piece` from the publisher's text, keyed by file; `chunk` becomes its `passage` kind. Check: one file in two reports is read once.
- [ ] 7.3 `site_document` and `document_extent` become `link` rows and a property. Check: the same counts by method.
- [ ] 7.4 A statement read from a document carries file, page, box and quote, and takes part in the choice. Check: a fixture report gives a depth that a register outranks.

## 8. Rules

- [ ] 8.1 `catalog/rules.yaml` and the reconciler; `attempt`. Check: a killed run is made good by the next; a second run does nothing.
- [ ] 8.2 Nothing on the reading side can write. Check: an architecture test.
- [ ] 8.3 The guide's Unify page loses its proposal banner, part by part, as each milestone is proven. Check: `test_guide.py`, and the drawings.
