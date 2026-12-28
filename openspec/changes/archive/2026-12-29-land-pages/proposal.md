# Proposal

## Why

`land <source> --units 3` promises three pages. For an entry that sets no `page_size` it took a page to be one record, and
the connector, whose own page holds thousands, then fetched one page. Found by the review of the guide, 2026-12-28.

The repository became public the same day. The owner: "imac runner shouldn't run stuff if it's the public repo i.e. we just
install / use the cli / daemon with credentails". The runner is gone; the rule that keeps it so was not written down.

**Approved** by the architect, 2026-12-28.

## What Changes

- `land` counts by the entry's page size, or its connector's own where the entry sets none.
- `AGENTS.md` says that no self-hosted runner is registered on this repository, and how scheduled work runs.
