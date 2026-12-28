# Proposal

## Why

The owner, 2026-12-28: "docs don't really clearly start by explaining source layer vs intermediate (maybe we can come up with
a better name for intermediate i.e. the harmonised / ontologised layer) maybe source > control or something".

The owner then asked, the same day: "let's rename the harmonise layer to something shorter and mor euntiitive", and then: "yeah, call it source > unify".

"Intermediate" says where the layer sits and not what it does. **Unify** says it in one
short word: many sources, one record. "Harmonised", the first choice, is longer and a specialist's word. "Common" and "Shared" don't
say that records are joined, and "Core" is a package of the code. "Control" also means an access control or a control panel. "Ontologised" needs explaining.

**Approved** by the architect, 2026-12-28, under the owner's request above.

## What Changes

- The intermediate layer is called the **unify layer**, everywhere but in quotations and finished changes.
- The start page, Concepts and the README begin with the two layers. The start page shows one mine in both.
- Where data is published is called the **lake** (the owner: "where hf shows up in here, perhaps that is abstracted as the
  'repository' or 'lake' (data lake"). "Repository" already means the code. Hugging Face is one of the options "and the one we use
  internally for the live instance" (the owner).

## What does not change

The dataset `minetl-facets`, its paths, and the word *facet* for one of its tables. The layer's design, and the gate on building it.
