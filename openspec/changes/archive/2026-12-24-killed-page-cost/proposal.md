# Proposal

## Why

The landing spec says that a kill costs only the requests that were in flight. That is slightly more than is true. A page
that has arrived is finished for the next run once CocoIndex has committed it, a fraction of a second later. A kill in
between costs that page, and no earlier one.

A SIGKILL on a clone of the real store did this on 2026-12-24, and a local server repeated it: 12 of 12 kills as the
page's record appeared, and 1 of 12 kills 0.3 seconds later, asked for that one page again.

**Milestone M8** of [OPERATING.md](../../../../docs/minetl/rebuild/OPERATING.md). **Implementer and reviewer:** Opus.

## What Changes

- The requirement "A killed fetch goes on" says what is true. No code changes: closing the gap would need our own commit
  beside CocoIndex's, to save one request.

**Success:** `openspec validate --all --strict` reports no failure.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: what a kill costs.

## Impact

The spec only. **Owner decisions touched, none contradicted:** nothing twice (D79), but for that page.

## Approval

Approved by the architect, 2026-12-24.
