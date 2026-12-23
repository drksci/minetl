# Proposal

## Why

The access ladder (D83) tries an ordinary headless browser when a plain request is refused. The current pipeline does;
the rebuild's client was built without that step, so a refused source was never tried.

**Milestone M5** ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md)): a refused source is tried in a browser,
with one session for each host, and each blocked source is tested once. Written on 2026-12-24, after the work: the tasks and requirements stood in `s1-first-table`. No time target was set. **Implementer:** Sonnet. **Reviewer:** Opus, who merged it; the architect's drift check (Fable) is still to do.

## What Changes

- `check`, `land`, `run`, `add` and `discover` ask a headless browser when the plain request is refused.
- One browser for a command, with one in-memory session for each host. Cookies never leave it.
- The snapshot names the step that answered, when it was not the plain request.
- `probe --compare` is run once on each refused or blocked source, and its catalogue entry says what was found.

**Out of scope:** solving a CAPTCHA, logging in, or credentials; the current pipeline's own browser step; a source that
both clients are refused on, which stays blocked (D175).

**Left before the milestone passes:** `run.sh` on the iMac gives the run node and playwright-core (#314 has the line);
the architect's drift check. All three tasks are ticked.

**Success criteria** (iMac):

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild/test_browser_step.py`, with node, playwright-core and Chrome on the machine | all pass and none skipped | 60 s |

## Capabilities

### New Capabilities

- `landing`: the browser step, its session and what is recorded of it. The capability is introduced by
  `s1-first-table`; no main spec exists yet.

### Modified Capabilities

None.

## Impact

- **Files touched:** `scripts/browser_session.mjs`, `src/minetl/services/{browser,http}.py`,
  `src/minetl/landing/{collection,connector,land,ports,transport}.py`, `src/minetl/runner/__main__.py`,
  `tests/minetl/rebuild/test_browser_step.py`, `catalog/sources/**` (the notes), `docs/minetl/PLATFORM.md`,
  `docs/minetl/rebuild/PLAN.md`. Pull request #314.
- **Owner decisions touched, none contradicted:** the access ladder of D83 and the block that stands (D175); bodies are
  kept as served (D176); only landing touches a publisher; PLAN.md section 17, "D83 ladder", which said landing reuses
  `services/http` unchanged: the new parts there are opt-in and the current pipeline does not use them.
