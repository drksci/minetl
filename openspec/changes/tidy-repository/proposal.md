# Proposal

## Why

The repository is public since 2026-12-28 and still shows how it was built: task briefs for a removed product, a frozen
backlog, friction notes, studies of one day, screenshots nobody looks at. The owner: "can we clean up / housekeep /
professionalise the repo too"; "project layout etc etc -- no slop / vibe stuff".

**Approved** by the architect, 2026-12-28, under the owner's request above.

## What Changes

- Documents that no longer guide anything are removed. The history keeps them, and what still cites one links there.
- What was still true in the friction notes moves to the page it is about.
- Screenshots that a script makes again (6 MB) are no longer kept in git.
- Branches whose commits are all in `main` are deleted.

## What does not change

- **The layout of `src/minetl`.** Two pipelines share it. The current one is frozen (D172) and is deleted whole at the
  cutover, which leaves the rebuild's packages alone there. Moving them now would touch the frozen one for a layout
  that lasts until then.
- `docs/ontology-proposed`, `docs/attributes-proposed` and `catalog/ontology/proposed`: the page of the live site and
  its mappings cite them, so they go at the cutover.
- `SPRINTS.md`: the open changes `s2` to `s9` cite its rulings. It goes when those changes are redone or closed.
- `DECISIONS.md`: rows are added, not rewritten.
