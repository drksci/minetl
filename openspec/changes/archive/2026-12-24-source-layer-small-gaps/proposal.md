# Proposal

## Why

Three small things keep the source layer from being closed: a hold that the code has and no spec states, a promise of the
spec that two commands did not keep, and one catalogue entry whose service does not answer.

**Milestones M1, M4 and M5** of [OPERATING.md](../../../../docs/minetl/rebuild/OPERATING.md). **Implementer and reviewer:** Opus.

## What Changes

- The landing spec states the hold on a fetch far smaller than the last. The code and its tests already do it.
- `add` and `discover` record how a host answered the check of a draft, in the record that `probe`, `check` and `land` use,
  and do not check a draft on a host that is being left alone.
- `no_ngu_m4eu_wfs` is checked once more. Its answer closes `source-fixes` 1.6, and `source-fixes` is archived.

**Out of scope:** any change to when a fetch is held; `ca_on_mineral_inventory` (`kml-network-links`).

**Success:** the tests named in `tasks.md` pass with no request to a publisher, and `openspec validate --all --strict`
reports no failure.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `landing`: the hold is stated; what counts as a host's failure in the check of a draft.

## Impact

`src/minetl/runner/{probe,discover,add,__main__}.py`, `tests/minetl/rebuild/{test_discover,test_add,test_adapter_wfs}.py`,
`catalog/sources/no.yaml`, `docs/minetl/rebuild/OPERATING.md`, `openspec/changes/source-fixes`. The frozen pipeline (D172)
is not touched. **Owner decisions touched, none contradicted:** nothing twice (D79); no block is recorded (D65, D175).

## Approval

Approved by the architect, 2026-12-24.
