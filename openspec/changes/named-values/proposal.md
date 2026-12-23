# Proposal

## Why

Run statuses, row kinds, stages and error classes were compared as bare strings, 82 of them counted on 2026-12-24. A
misspelling was not caught and a rename was many edits. The owner asked for the rule that day.

**Milestone M6**, with `source-metadata` ([OPERATING.md](../../../docs/minetl/rebuild/OPERATING.md)). Written on 2026-12-24, after the work: the task stood in `s1-first-table`,
and the requirement is new here. No time target was set. **Implementer:** Sonnet. **Reviewer:** Opus, who merged it; the architect's drift check (Fable) is still to do.

## What Changes

- Each such value is a member of an enumeration or a constant, and code refers to the name.
- A connector class declares what `runner` needs to know of its kind, so `runner` names no kind.
- A fast test reads the packages' syntax trees and fails on a bare string that has a name.
- No published value changes.

**Out of scope:** column names, facet names and option keys. The rule in `AGENTS.md` names them too, and they are not
converted; the frozen pipeline's packages.

**Left before the milestone passes:** the architect's drift check. The task is ticked.

**Success criteria** (iMac):

| Command | Expected | Limit |
|---|---|---|
| `uv run pytest -q tests/minetl/rebuild/test_named_values.py` | all pass | 30 s |

## Capabilities

### New Capabilities

- `naming-and-contracts`: a value with a meaning has one name. The capability is introduced by `s1-first-table`; no
  main spec exists yet.

### Modified Capabilities

None.

## Impact

- **Files touched:** `src/minetl/{contracts,engine,harness,landing,producers,runner}/**`,
  `src/minetl/connectors/**`, `tests/minetl/rebuild/test_named_values.py`. Pull request #320.
- **Owner decisions touched, none contradicted:** every name comes from `minetl.contracts`; PLAN.md section 17, "Names:
  one clean pass, worked example, rules enforced".
