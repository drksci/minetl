# Proposal

**State: design only. NOT approved to build.** The owner, 2026-12-25: "Please ensure the ifnerence layer is even more
egant and buaetifully designed than the conversaoit and specs we discussed around it -- you cannot proceed to buil;d it
until that verbati, / cormehepsnve siode by side review is done, acversalria;ly reviewd, , then executewd once readly".
Group 0 of `tasks.md` is that gate. No other group starts before every task of it is ticked, and nothing here is built on
a layer that is not closed.

## Why

Much of what the data needs is written in reports and plans, not in tables: how deep a shaft went, what a figure shows. Code
reads what it can. A model reads the rest, and that costs money, can be wrong, and today has no design to build from:
`PLAN.md` 16.4 is an outline, and `PARITY.md` lists the current pipeline's model port as not specified (P24, H6).

The comparison (`comparison.md`) sets the owner's words beside the plan. It found that the plan would pay twice in the
two cases the owner most wanted to avoid, a new lesson and an added field, and has no way to say "asked, and the document
does not say". This design replaces 16.4.

## What Changes

- **A question is one pass:** a kind of thing and the attributes of it wanted together. One added later is its own question,
  run once. The answer is kept by what was asked and shown, so a new lesson, wording, title or model pays for nothing again.
- **The model points, code reads.** Each answer names the thing it found and quotes the words; code finds the quote and
  reads the number from it.
- Four things: question, answer, call, rule. The work to do is one query over published tables.
- Lessons are inherited along the document's type and come into force by themselves when they measure better.
- Nothing is spent without a rule's limit and a monthly one.

## Capabilities

### New Capabilities

- `inference`: how questions are put to a model, and how answers are checked, kept, priced and reused.

## Impact

New: `src/minetl/producers/ask/`, `catalog/questions/`, the tables `answer` and `inference_call`, `lessons/lessons.csv` in
`drksci/minetl-facets`. Changed: `PLAN.md` 16.4 and 17, `NAMING.md` (the value `not_stated`, the call record),
`later-shared-work` (inference and spending move here), `docs/COSTS.md`. The frozen pipeline is not touched (D172).
One dependency, `anthropic`, when the `api` adapter is built.

**Waits for:** layer 1 closed; the mapping layer approved; document text (`s4-document-text`) approved and closed.

**Decisions:** keeps D49, D53, D77, D111, D133, D134, D176. Departs from D145 (direct calls in place of batches; tiers 2 and 3
later) and D161 (session replies are not published), and narrows D125: the owner decides, `comparison.md` C1 to C12. D112 and D136 belong to other changes.

**Not in this change:** prose written by a model, plans read into geometry, imagery, posters, research, private assessments. Each is a gap for
cutover (design, section 7).

**Reviewer:** two agents that did not write it, on different briefs (tasks 0.2, 0.3), then the architect, then the owner.

**Milestone:** M12, after M8 and the mapping and document layers. It shows depth and type of workings read from Queensland reports,
each with its quote, by an unattended run within a limit. Opus leads and reviews; Sonnet writes code; the audit is by an agent that
built none of it. The time target is set when the gate passes.

**Success:** on pinned documents, `run --dry-run` prints the calls and worst cost in under a minute; `run` publishes `answer`;
a second `run` sends 0 calls.
