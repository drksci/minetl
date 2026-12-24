# Tasks

**Nothing after group 0 is started until every task of group 0 is ticked** (owner, 2026-12-25).

## 0. The gate

- [x] 0.1 Every quotation in `comparison.md` is in the transcripts, word for word. Verify: a script finds each; none missing.
- [x] 0.2 Completeness, by an agent that did not write this. Verify: `review.md`; none that blocks is open.
- [x] 0.3 Adversarial review, by another agent that did not write this. Verify: `review.md`; none that blocks is open.
- [ ] 0.4 The owner has seen the design, confirms what "inference layer" means, decides C1 to C12 and agrees to the bespoke part (design, section 8). Verify: the words and the date in `proposal.md`; ADR 0011.
- [ ] 0.5 The layers below are closed: sources, mapping, document text. Verify: `OPERATING.md`.

## 1. Proofs

- [ ] 1.1 The quantity parser: thousands, feet marks, fathoms, ranges, qualifiers, no unit. Verify: vectors, those of the review among them.
- [ ] 1.2 (owner: spending, under a dollar) The first three tests of design section 9. Verify: numbers in `MEASUREMENTS.md`. A failure sends the design back to group 0.
- [ ] 1.3 How many examples sources can mark. Verify: the count in `MEASUREMENTS.md`.

## 2. Asking, with no model

- [ ] 2.1 `Question`, `Rule`, the type of the reply, the ontology's mark for access and safety, and the refusals at load. Verify: each fault by name, `working_status` included.
- [ ] 2.2 The view `evidence`, the key, the recipe and the query. Verify: a test for each row of the table in design section 2, for `refresh` with one rule and with two, and for `read_by_code`.
- [ ] 2.3 The dry run and the funnel. Verify: on pinned documents, the counts and worst cost, with no request.

## 3. Answers

- [ ] 3.1 The checks and `answer`, on recorded replies. Verify: the scenarios of "An answer names its thing", "Evidence for every value", "The absence of an answer is recorded", "Evidence is data" and "Replies are kept whole".
- [ ] 3.2 The loop, the limits and the adapter `api`, against a stand-in for the provider. Verify: the scenarios of "Work is found" and "Nothing is spent without a limit", a kill included.
- [ ] 3.3 The adapter `session`. Verify: its replies are checked like others, and none is published.
- [ ] 3.4 Lessons. Verify: the scenarios of "Lessons follow the document's type"; a new lesson sends nothing.
- [ ] 3.5 The order source, derived, inferred, where the shared model is built. Verify: "A source later gives the value".

## 4. The first question

- [ ] 4.1 Test and practice sets for `workings`. Verify: `check` gives precision and recall for each model.
- [ ] 4.2 (owner: spending) The rule for the exemplar documents. Verify: `answer` published; a second run sends nothing; 50 fresh answers read by a person agree with the measured precision within its interval.
- [ ] 4.3 What words miss: 100 passages that `only` left out. Verify: the share with an answer; over one in ten, embeddings are proposed.
- [ ] 4.4 The answers already paid for land as a source. Verify: their count equals that of the private store.

## 5. Closing

- [ ] 5.1 `PLAN.md`, `NAMING.md`, `PARITY.md`, `COSTS.md`, `later-shared-work` say what is built, and each gap of design section 7 is a row. Verify: `openspec validate --all --strict`.
- [ ] 5.2 An audit by an agent that did not build it. Verify: no finding that blocks is open.
