# Proposal: key-space-order

**Status: approved by the lead, 2026-12-30.** Implementer: Sonnet; reviewer: the lead. Milestone: unify milestone 2
(the join). Time target: under an hour.

## Why

A thing's id is the id of its first record, by the order of `catalog/key_spaces.yaml`. The review of `join`
(`unify-layer` 2.6b) found two faults of the first order, and nothing has been published with its numbers:

- `au_nat_eno`'s own source is `au_nat_deposits`, which holds 4,314 of the 17,493 numbers that
  `au_nat_occurrences` holds. The other 13,179 make no thing.
- The national compiling list stood before most registers, so their sites would take its ids.

## What Changes

- The own source of `au_nat_eno` is `au_nat_occurrences`.
- `au_nat_eno` and `au_vic_mineralp` move to the end of the order, once; after them `au_sa_mindep`, the state's own
  register, which is not loaded: loading it will then change no id that exists.
- The rule that no line moves or goes holds from the first publication of the unify layer on.

## Owner decisions

None is contradicted. D73 ("a layer added never moves a published id") holds: nothing is published.

## Files

`catalog/key_spaces.yaml`, `tests/minetl/rebuild/test_unify_inputs.py` (the pinned order),
`openspec/specs/naming-and-contracts/spec.md` (by archiving).

## Success

`PYTHONPATH=src pytest tests/minetl/rebuild/test_unify_inputs.py` passes within a minute.

## What remains

A site that the national list holds before its state's register is loaded (South Australia: up to 748) keeps the
national record's id, not the state's. So does any site that a later register's record joins.
