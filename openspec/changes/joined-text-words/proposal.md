# Proposal: joined-text-words

**Proposed**, not approved. It changes code the current pipeline runs, so D172 is in question (below).

## Why

`au_qld_minocc_db.Text` cuts a long text across rows, in the middle of a word. `text_join` (`core/rules.py`, rule
`text_join_v1`, called by `sources/harmonise.py`) puts the pieces together with a space, so the word is broken. The
review of `unify-layer` (R4) measured the stored table: of 6,202 cuts between two letters in full rows, 5,118 make a
known word only when joined with nothing, in up to 7,407 sites. In shorter rows, 1,060 need the space.

## What Changes

`text_join_v2`: nothing after a piece of 254 characters or more, else one space; then whitespace is collapsed as now.
This is the join `unify-layer`'s `Text` query already has. The publisher's table is not changed.

**D172.** The current pipeline and the rebuild's statement producer both call this rule. Is a broken word "live
breakage"? Recommended: yes, as one rule of a few lines; no edition runs until the owner loads the job again. If not,
this change is closed and the fix arrives with `unify-layer` milestone 3.

**Time target:** 1 agent hour. **Implementer:** Sonnet. **Reviewer:** Opus.

## How it is shown

| Command | Expected | Limit |
|---|---|---|
| `pytest tests/minetl/test_harmonise_rules.py` | a word cut at 254 characters is whole; a short piece keeps its space | 10 s |
| a count over the stored `Text` table, old rule and new, printed in the pull request | a cut word counts as broken when the joined word stands whole elsewhere in the table and a half does not; as glued the other way round. Broken falls; glued does not rise by more than broken falls; counts only | 5 min |

## Capabilities

### New Capabilities

- `statements`: how a text cut across rows is put together.

### Modified Capabilities

None.

## Impact

`src/minetl/core/rules.py`, `src/minetl/sources/harmonise.py` (the rule's name and version),
`catalog/model/rules.yaml`, `tests/minetl/test_harmonise_rules.py`. Owner decisions touched: D172 (above); D176 kept.
