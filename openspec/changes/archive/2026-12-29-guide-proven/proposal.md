# Proposal: guide-proven

**Status: approved by the architect on 2026-12-29.** The owner found the guide not credible, asked why minetl is better than data lakes and
other ETL products "empirically", and asked for a page that says why, a page on how changes cascade, names of one form, an API section
of Read, Write and Cache, and a way for an application to learn the cost of a query and to authorise dearer work.

## Why

Two reviews that did not write the guide checked its claims against the code, the store and the designs. The first, of the Unify, API and
reference pages, found 39 of 226 claims false or out of date. The guide had no rule that a claim must be checkable, and said nowhere what is not
proven. The second, of the Start, Source and Operate pages, found 35 of 208 false or out of date.

## What Changes

1. **Why** states the problem with one real mine, the footprint, a comparison with other kinds of tool, what is measured, and what is not.
   **Concepts** keeps the ideas. **How** was Cases.
2. **Names:** a step is a plain verb (Pull, Read, Write, Map, Match, Polyfill, Cascade, Cache); what there are many of is plural.
   Corrections is Errata. Serve is API, with Data, Read, Write and Cache. Unify has its own Read and Write.
3. **Cascade** says how a change travels through the unify layer, and how much of that is built.
4. **`serve-layer`** (proposed, not approved to build) regains what was agreed on 22 December and lost: the budget before asking (`OPTIONS`,
   `dry_run`), completeness (`HEAD`), and grants, which are signed tokens with a budget.
5. Every claim that either review found false is corrected.
6. **Budget** is the one word and the one number for the size of work, for a rule, a grant and a gap. A polyfill works out its own.

## Capabilities

### Modified Capabilities

- `documentation`: a claim can be checked, and what is not proven is said.

## Impact

`docs/guide/**`, `site/**`, `openspec/changes/serve-layer/**`, one link in `src/minetl/runner/guide.py`, and `test_guide.py`, which now reads pages in
folders. No behaviour of a run changes.
