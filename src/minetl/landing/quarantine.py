"""Quarantine: a stored body that cannot be read is set aside, and the last readable body of its unit stays current.

Nothing is fetched. It is called when a decode fails, not as bodies arrive, so a source that reads is parsed once. A
quarantined unit has two records in its snapshot, the body as served (`quarantined`) and after it the last readable
one, where there is one; readers take `Snapshot.stored`, and `Raw.units` the later of the two. `land` carries the
pair forward while the publisher serves the same bytes, and a reader that is mended takes them back from the store.

A body of rows is judged alone, with the requests its decode needs again (`aux`). A body of any other part, such as a
window of geometry, is judged with the readable rows. A collection has no use for this: its `parse` records an
unreadable file as a row that says so.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from minetl.contracts import ErrorClass, UnitStatus, snapshot_id
from minetl.contracts.states import Part
from minetl.core.errors import NotStagedError, OptionsError
from minetl.landing.check import classify
from minetl.landing.connector import AUX
from minetl.landing.ports import Adapter, Raw, Snapshot, UnitRecord

Body = tuple[UnitRecord, bytes | Path]


def is_of_the_body(exc: BaseException) -> bool:
    """Whether a failed decode may be the bodies' own: not a limit of this machine, a missing input or a bad entry."""
    return classify(exc) is not ErrorClass.RESOURCE and not isinstance(exc, (NotStagedError, OptionsError))


def quarantined_count(snapshot: Snapshot) -> int:
    return sum(u.status == UnitStatus.QUARANTINED for u in snapshot.units)


def is_unreadable(snapshot: Snapshot) -> bool:
    """Whether no body of rows the publisher now serves can be read. What was kept is then all there is, and the
    source has failed."""
    served = {u.unit_id for u in snapshot.units if u.part == Part.ROWS}
    return bool(served) and served <= {u.unit_id for u in snapshot.units if u.status == UnitStatus.QUARANTINED}


async def why_unreadable(adapter: Adapter, raw: Raw, snapshot: Snapshot) -> Exception | None:
    """What the reader says of the bodies set aside, for a source that has no other."""
    served = [u for u in snapshot.units if u.status == UnitStatus.QUARANTINED]
    try:
        await asyncio.to_thread(adapter.parse, await _bodies(raw, snapshot.source, served))
    except Exception as exc:
        return exc
    return None


async def _bodies(raw: Raw, source: str, units: Sequence[UnitRecord]) -> list[Body]:
    return [(u, await raw.body(source, u)) for u in units]


async def _is_read(adapter: Adapter, bodies: list[Body]) -> bool:
    try:
        await asyncio.to_thread(adapter.parse, bodies)
    except Exception as exc:
        if not is_of_the_body(exc):
            raise
        return False
    return True


async def _last_readable(
    adapter: Adapter, raw: Raw, snapshot: Snapshot, unit: UnitRecord, rows: list[Body]
) -> tuple[UnitRecord | None, bool]:
    """The newest earlier body of this unit that reads, with the `aux` of its own time, and whether there was an
    earlier body at all. A snapshot can hold one nobody has judged (a run that was killed), so each is read before it
    is kept."""
    tried = {unit.sha256}
    is_held_before = False
    before = await raw.parent(snapshot)
    while before is not None:
        if before.is_complete and before.params == snapshot.params:
            for old in before.stored:
                if old.unit_id != unit.unit_id:
                    continue
                is_held_before = True
                if old.sha256 not in tried:
                    tried.add(old.sha256)
                    aux = [u for u in before.stored if u.part == AUX]
                    held = await _bodies(raw, snapshot.source, [*aux, old])
                    if await _is_read(adapter, [*rows, *held]):
                        return replace(old, status=UnitStatus.UNCHANGED.value), True
        before = await raw.parent(before)
    return None, is_held_before


async def quarantine(adapter: Adapter, raw: Raw, snapshot: Snapshot, *, only_quarantined: bool = False) -> Snapshot:
    """Judge each unit's newest body and record what cannot be read: a child of `snapshot`, or `snapshot` itself when
    nothing is judged differently. `only_quarantined` looks again at those already set aside, and no others.

    Also `snapshot` itself when a unit that was held before now has no body that reads, old or new: that is a fault to
    be seen (most likely ours), and setting it aside would drop rows already published behind a good run."""
    source = snapshot.source
    bad = {u.unit_id: u for u in snapshot.units if u.status == UnitStatus.QUARANTINED}
    kept = {u.unit_id: u for u in snapshot.stored}
    newest = {u.unit_id: bad.get(u.unit_id, u) for u in snapshot.units}
    aux = await _bodies(raw, source, [u for u in kept.values() if u.part == AUX])
    judged: dict[str, tuple[UnitRecord, ...]] = {}
    rows: list[Body] = []  # one readable body of rows a unit, for judging the other parts: kept only when there are any
    is_beside = any(u.part not in (Part.ROWS, AUX) for u in newest.values())
    for unit in sorted(newest.values(), key=lambda u: u.part != Part.ROWS):  # rows first
        uid = unit.unit_id
        if unit.part == AUX:
            continue
        if only_quarantined and uid not in bad:
            if unit.part == Part.ROWS and any(u.part != Part.ROWS for u in bad.values()):
                rows += await _bodies(raw, source, [unit])
            continue
        beside = [] if unit.part == Part.ROWS else rows
        body = await _bodies(raw, source, [unit])
        if await _is_read(adapter, [*beside, *aux, *body]):
            status = UnitStatus.LANDED.value if uid in bad else unit.status
            judged[uid] = (replace(unit, status=status),)
            readable = body
        else:
            if uid in bad:
                old = kept.get(uid)
            else:
                old, is_held_before = await _last_readable(adapter, raw, snapshot, unit, beside)
                if old is None and is_held_before:
                    return snapshot
            judged[uid] = (replace(unit, status=UnitStatus.QUARANTINED.value), *([old] if old else []))
            readable = await _bodies(raw, source, [old]) if old and unit.part == Part.ROWS else []
        if unit.part == Part.ROWS and is_beside:
            rows += readable
    as_is: dict[str, list[UnitRecord]] = {}
    for unit in snapshot.units:
        as_is.setdefault(unit.unit_id, []).append(unit)
    units = tuple(u for uid, records in as_is.items() for u in judged.get(uid, records))
    if units == snapshot.units:
        return snapshot
    identity = snapshot_id(source, [(u.unit_id, u.sha256) for u in units], dict(snapshot.params), snapshot.snapshot_id)
    return await raw.commit(replace(snapshot, snapshot_id=identity, parent=snapshot.snapshot_id, units=units))
