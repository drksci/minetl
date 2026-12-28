# Proposal

## Why

The owner, 2026-12-28: "docs don't really clearly start by explaining source layer vs intermediate (maybe we can come up with
a better name for intermediate i.e. the harmonised / ontologised layer) maybe source > control or something".

"Intermediate" says where the layer sits and not what it does. **Harmonised** says it, is the owner's own word, and is what
geological surveys call the same step. "Control" also means an access control or a control panel. "Ontologised" needs explaining.

**Approved** by the architect, 2026-12-28, under the owner's request above.

## What Changes

- The intermediate layer is called the **harmonised layer**, everywhere but in quotations and finished changes.
- The start page, Concepts and the README begin with the two layers. The start page shows one mine in both.

- Where data is published is called the **lake** (the owner: "where hf shows up in here, perhaps that is abstracted as the
  'repository' or 'lake' (data lake"). "Repository" already means the code. Hugging Face is one of the options "and the one we use
  internally for the live instance" (the owner).

## What does not change

The dataset `minetl-facets`, its paths, and the word *facet* for one of its tables. The layer's design, and the gate on building it.
