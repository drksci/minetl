# Proposal

**Approved by the architect, 2026-12-28,** under the owner's delegation of 2026-12-24. Milestone M13. Implemented and
reviewed by Opus.

**The owner asked, 2026-12-28:** "can we maintain beauitufl github docs and use visual / mermaid / whatever diagrams etc to
help properly document each part of the architecture and features?" and "get the docs up first hey, inclusive of sources /
adapters / connectors".

## Why

What explains the rebuild is a design of 1,100 lines, a page of commands and the code. The front page says that a published
dataset does not exist and gives commands that are gone. No page shows how a source travels, what the connectors are or
which sources there are.

## What Changes

- `docs/guide/`: a page for each part, with Mermaid drawings, which GitHub renders with nothing to install or host.
- The connector reference and the list of sources are generated from the connector registry and the catalogue by
  `python -m minetl.runner.guide`. A test fails when a page is behind them.
- The front page is brought up to date and leads to the guide. The table of kinds moves there from the rebuild's README.
- `AGENTS.md`: a part and its page change together.

The intermediate layer gets its page when its design has passed the owner's review.

## Success

- `pytest tests/minetl/rebuild/test_guide.py tests/minetl/rebuild/test_adapter_kinds.py` passes in under a minute.
- Every drawing renders on GitHub.

## Impact

- `README.md`, `AGENTS.md`, `docs/README.md`, `docs/guide/**`, `docs/minetl/rebuild/{README,OPERATING}.md`
- `src/minetl/runner/guide.py`, `tests/minetl/rebuild/{test_guide,test_adapter_kinds}.py`
- No dependency, no behaviour of a run and nothing published changes.
