# Proposal

## Why

The owner, 2026-12-28, of the Policies page: "this was meant to be the rules / configs / routing / policies that automatically
figure out backfill / on-demand / review previous design docs and notes -- that thing".

The page held rules of conduct instead. What the owner asked for was designed on 2026-12-22, in these words of the owner's:
"I thought we used a rules engine on the actual data side not remote connector, to determine routing i.e. rules for
polyfilling etc."; "allow it to happen upfront, latent, or ..."; "maybe only one type of requyest query triggers the backfill, or
only those meeting a subquery criteria". What was agreed then: reading and filling are separate; a rule has a trigger, a
scope that is a query, fields, a mode and a limit; a run compares what is wanted with what is there, and keeps no queue.

What became of it: the level of the source is built (`cadence`, `storage`, `select`, order, limits). The level of the record is an
outline in `later-shared-work`, under "Spending", and was absent from the comparison made for the harmonised layer.

**Approved** by the architect, 2026-12-28, under the owner's request above.

## What Changes

- **Policies** says what decides loading, at both levels, and marks the second as not built.
- The rules of conduct move to a page of their own, **Principles**.
- The rules for records join the design of the harmonised layer, whose tables they query. Nothing of them is built by this change.
