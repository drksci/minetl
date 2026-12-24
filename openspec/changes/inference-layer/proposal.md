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

- **A question is what is meant; a call is only how it is sent.** The answer is kept by question and evidence, so a new
  question, lesson, prompt or model never pays again for an answer already held.
- **The model points, code reads.** An answer about text is a verbatim quote. Code finds it in the evidence and reads the
  value from it, with the parsers the procedural steps use.
- Five things and no more: question, ask, answer, lesson, rule. The work to do is one query: wanted, less answered.
- Lessons are a public list like errata, inherited along a path, and join a question only after they pass its examples.
- Nothing is spent without a limit written in a rule; every run can say the price first.

## Capabilities

### New Capabilities

- `inference`: how questions are put to a model, and how answers are checked, kept, priced and reused.

## Impact

New: `src/minetl/producers/ask/`, `catalog/questions/`, the tables `answer` and `inference_call`, `lessons/lessons.csv` in
`drksci/minetl-facets`. Changed: `PLAN.md` 16.4 and 17, `NAMING.md` (the value `not_stated`, the call record),
`later-shared-work` (inference and spending move here), `docs/COSTS.md`. The frozen pipeline is not touched (D172).
One dependency, `anthropic`, when the batch adapter is built.

**Waits for:** layer 1 closed; the mapping layer approved; document text (`s4-document-text`) approved and closed.

**Owner decisions it touches:** D49, D53, D77, D125, D134, D145, D161 kept, with one reading of D145 to confirm (design,
section 9). D86 is not touched. D176: no stored source is altered.

**Not in this change:** prose written by a model, posters, web research, chat, private assessments (design, section 8).

**Reviewer:** two agents that did not write it, on different briefs (tasks 0.2, 0.3), then the architect, then the owner.
