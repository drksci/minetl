# Proposal: model-tiers

**Status: specified, not started.** Asked for by the owner on 2026-12-30: "should really use intelligent model tiering
for document / input inference too etc." Built after `unify-layer` 5.2, when documents are in Unify's tables, and before
anything reads them with a model (5.4, `s5-links`, `s6-document-layout`). It sets no paid route.

## Why

`model-endpoint` sends each kind of question to one model. Two things are missing:

- **Going up.** After its tries a question rests, though a stronger model may answer it. One model for all of a kind is
  then too dear for the easy questions or too weak for the hard ones.
- **Documents.** Only questions on the vocabulary have a route. A page with good text, a poor scan and a mine plan
  differ far more in what they need than two columns do.

## What Changes

- **A look has steps in place of one route:** an ordered list, cheapest first. A question starts at the first step that
  can take its input, and goes up one step only when our own check says the answer is not good enough.
- **What sends it up is measured by us, never the model's own word on how sure it is:** the answer broke its form or
  its bounds; a value it quotes is not on the page it names; the blind second look disagrees; or the reply was cut or
  refused.
- **The first step for a document is no model.** The publisher's text and the rules over it come first (D102). A model
  is asked only what they left open.
- **Kinds of input for documents:** `text` (a passage), `scan` (a page with no usable text), `table`, `drawing` (a plan,
  section or map). Which kind a page is comes from the checks that the text step already makes, not from a model.
- **The last step ends it.** What no step answers stays a gap with its reason, and rests until a route changes.
- **The figures decide the steps:** for each kind and step, how many were asked, answered and sent up, and the cost of
  an answer that was used. A step that sends up most of what it gets is shown as a waste.

A look with one route stays one step, so today's settings ask exactly as before. The caps, the ledger, the record of
each call, the bar a model must pass and the rule on addresses are `model-endpoint`'s, and hold at every step.

**Not in it:** a model that picks the model, a router service, or an agent that decides for itself how long to go on.

## How it is shown, and who builds

| Command | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/rebuild/unify/test_steps.py` | every scenario of the delta, with replayed replies | 30 s |
| `python -m minetl.runner ask --dry-run` | the steps of each kind and look, and the most that the questions waiting can cost at each | 20 s |

**Milestone:** group 5 of `unify-layer`. **Time target:** 3 agent hours. **Implementer:** Sonnet. **Reviewer:** Opus.

## Capabilities

### Modified Capabilities

- `unify`: a question goes up from a cheap model to a stronger one, by checks of ours; documents have their own kinds.

## Impact

`src/minetl/unify/{settings,names,opening,ask,calls}.py`, `catalog/unify.yaml`, `docs/guide/settings.md`,
`docs/COSTS.md`. **Owner decisions touched, none contradicted:** D102 (the publisher's text first); D180 (direct calls);
D184 (AI for this layer, a session first); no spending without the owner: **a dearer step is a paid route like any
other, and needs a yes of its own with the figures of the step below it.**
