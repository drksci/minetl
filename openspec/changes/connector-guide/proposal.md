# Proposal

**Approved by the architect, 2026-12-28,** under the owner's delegation of 2026-12-24.

**The owner asked, 2026-12-28:** "you haven't really documented the connector plugin details how to configure / the base class / boikerplate
etc?, config files examples", and "need this level of detail"; "doesn't seem to document the cli and how to work in / use that with it where relevant,
etc.;  section naming is werid and verbose too -- try to use single words (No hyphens or compounds, for pages etc just like our taxonomy
etc) single intuiutive pages / section / whatever"; "start page an dconcepts are way too detaield too, doesn't start with the high level view
and use diagrams / figures etc".

## Why

The guide lists the connectors and their options. It does not say how to write one, what the base class asks for, or show an entry beyond one
short example.

## What Changes

- A page, `plugins.md`: a whole connector of each of the three shapes, every member of the base class, the data it gives and is
  given, the options it can build on, the errors it raises and how it is tested.
- The examples are code in `tests/minetl/rebuild/examples`, run by the contract suite and copied into the page by the guide's generator.
- Each connector's part of the guide shows a real entry that uses it.
- Adding a source: a least entry, a full one, three common ones, and which file holds which setting.
- A page on the CLI: installing it, first steps, a table of tasks, the environment and the exit codes, with the reference below. Pages about
  something that can be run have a `CLI` section.
- Pages, menu groups and headings are single words. Old addresses are not kept (D174).
- The start page and Concepts open with one picture and the main ideas. The word list is a page of its own, Glossary.
- A test loads every YAML example of the guide as the program would.

No connector and no behaviour of the program changes.

## Impact

`docs/guide`, `runner/guide.py`, tests, the menu of the website.
