# Tasks

**Nothing after group 0 is started until every task of group 0 is ticked** (owner, 2026-12-25).

## 0. The gate

- [ ] 0.1 Every quotation in `comparison.md` is in the transcripts, word for word. Verify: a script that looks for each one prints the number found and none missing.
- [ ] 0.2 Completeness, by an agent that did not write this: from the transcripts and the specs, not from `comparison.md`, list what the owner asked for or decided about inference, then compare. Verify: every item is a row, or is added.
- [ ] 0.3 Adversarial review, by another agent that did not write this: break the keys, the money, the crash story, the framework claims, the simplicity. Verify: its findings and the ruling on each are in `review.md`; none that blocks is open.
- [ ] 0.4 The owner has seen the design, has decided C1 to C5 of `comparison.md`, and agrees to the bespoke part (design, section 9). Verify: the words and the date are in `proposal.md`; ADR 0011 is written.
- [ ] 0.5 The layers below are closed: sources, mapping, document text. Verify: `OPERATING.md`.

## 1. Proofs, before any building

- [ ] 1.1 The four tests of design section 9, with `session` where that proves the same thing. Verify: numbers in `MEASUREMENTS.md`. A failure sends the design back to group 0. The first needs a key and costs cents: the owner's approval first.

## 2. Asking, with no model

- [ ] 2.1 `Question`, `Rule` and their checks at load; the answer type made from the attribute. Verify: each fault is refused by name.
- [ ] 2.2 The two keys, in `contracts`, with conformance vectors. Verify: a test for each row of the table in design section 2.
- [ ] 2.3 The query, the packing and the dry run. Verify: on the pinned documents, the asks, calls and the most they cost, with no request.

## 3. Answers

- [ ] 3.1 Quote check, reading and `answer`, on recorded replies. Verify: the scenarios of "Evidence for every value" and "The absence of an answer is an answer".
- [ ] 3.2 The adapter `session`. Verify: a run writes the calls, a second reads the replies, a third sends nothing.
- [ ] 3.3 Lessons, read as errata are. Verify: the scenarios of "Lessons are inherited by path"; approving one sends nothing.
- [ ] 3.4 Search by words measured against marked passages. Verify: the share missed, in `MEASUREMENTS.md`; over one in ten, embeddings come back as a change.

## 4. The first questions

- [ ] 4.1 Working depth, length and type: 40 examples each, marked by a person. Verify: `check` gives precision for each model.
- [ ] 4.2 The rule for the exemplar documents, by `session`. Verify: a sample of 50 answers read by a person; the precision agrees with the stated confidence.

## 5. The provider

- [ ] 5.1 (owner: spending) The adapter `batch`, reservation, collection, recovery. Verify: the scenarios of "Nothing is spent without a limit" and "A call is never paid for twice", the kill included, against the provider with a limit of one dollar.
- [ ] 5.2 The answers already paid for land as a source. Verify: their count equals that of the private store; none is asked again where question and evidence are the same.

## 6. Closing

- [ ] 6.1 `PLAN.md`, `NAMING.md`, `PARITY.md`, `COSTS.md`, `later-shared-work` say what is built. Verify: `openspec validate --all --strict`.
- [ ] 6.2 An audit by an agent that did not build it. Verify: no finding that blocks is open.
