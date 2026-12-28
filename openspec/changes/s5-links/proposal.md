# Proposal

**On hold.** No task of it is to be started until the architect writes the approval and its date here.

**Re-based 2026-12-29** on `unify-layer` (design sections 8 and 11): what it still promises stays; what `unify-layer`
now does is dropped. `design.md` is as first written; where it differs, this file and the specs hold.

## Why

A document becomes useful when what it says about places is tied to rows. Reading and tying are separate: a text is
read once, and tying is a join that can be run again without touching a document. Group A, the links from what the
publisher states, is built (#246 and after). Step S5.

## What Changes

- **Group A (built):** a report is linked to sites from its title, tenements, stated extent and the publisher's own
  report-to-mine field. A publisher's stated extent is kept as stated.
- **Group B (after `unify-layer` task 5.2):** readers over passages give coordinates, map sheets and place names, each
  with the words it was read from; a separate producer ties them to sites and places.
- Reference inputs as ordinary sources: the map-sheet index, and places from OpenStreetMap.

| Changed | Why |
|---|---|
| `site_document` and `document_extent` are not facets to keep | they become `link` rows of relation `about` and the property `extent` (`unify-layer` task 5.3), with the same methods, scores and evidence |
| the three mention tables are gone | what is read from a text is a statement or a link with its file, page and place |
| "evidence on every mention and link" is dropped | `unify`: "A statement leads back", "Documents are in the same tables" |
| "a link to nothing is left out" is dropped | it contradicts design section 6: the link is kept with no target and a reason. Now a requirement of `unify` |
| OpenStreetMap rows in files of their own is dropped here | design section 10 and task 3.8; now a requirement of `unify` |
| task A.5 (summaries of two facets) is dropped | the facets go |

## How it is shown, and who builds

`pytest tests/minetl/rebuild/test_resolve.py` (group A) and `test_mentions.py` (group B), 10 s each.
**Implementer:** Sonnet. **Reviewer:** Opus.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `documents`: adds what is read from text, and the links from what the publisher states.

## Impact

`src/minetl/producers/{resolve,extent,coordinates,mapsheets,places}.py`, `src/minetl/runner/derived/**`,
`catalog/sources/*.yaml` (the two reference sources), tests. `splink` only if names need it.
