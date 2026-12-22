"""`land`: fetch a source's units, store each body, then write the snapshot. Idempotent; a failed run is run again."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import aclosing
from datetime import UTC, datetime

from minetl.contracts import UnitStatus, snapshot_id
from minetl.core.errors import ChangedShapeError
from minetl.landing.connector import AUX, ext_of
from minetl.landing.ports import Adapter, Raw, Snapshot, UnitRecord

MAX_DROP = 0.5  # a whole fetch this much smaller than the last one is held, not published


class SuspiciousDropError(ChangedShapeError):
    """A whole fetch came back far smaller than the last one. The last snapshot stays current until someone accepts
    the drop: a publisher's outage that answers 200 with half the data must not look like half the mines closing."""


def _row_bytes(units: Sequence[UnitRecord]) -> int:
    """The bytes that carry records. Layer metadata is as large for an emptied layer as for a full one."""
    return sum(u.byte_count for u in units if u.part != AUX)


async def land(
    adapter: Adapter,
    raw: Raw,
    *,
    is_complete: bool = True,
    accept_drop: bool = False,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Snapshot:
    """Store every unit of the source and record them as one snapshot.

    Bodies are kept as they arrive, so memory holds one at a time; they enter the store with the snapshot, after the
    last one, so a run that fails part-way leaves the previous snapshot current. An unchanged source gives no new
    snapshot.
    """
    previous = await raw.snapshot(adapter.source, complete=False)
    known = {u.unit_id: u.sha256 for u in previous.units} if previous else {}
    watermark = await adapter.probe()
    records: list[UnitRecord] = []
    async with aclosing(adapter.units()) as units:  # a failure below ends the listing and its thread at once
        async for unit in units:
            chunks = [chunk async for chunk in adapter.fetch(unit)]
            body = chunks[0] if len(chunks) == 1 else b"".join(chunks)
            ext = ext_of(unit.media_type)
            digest = await raw.put(adapter.source, body, ext)
            status = UnitStatus.UNCHANGED if known.get(unit.unit_id) == digest else UnitStatus.LANDED
            records.append(
                UnitRecord(
                    unit_id=unit.unit_id,
                    sha256=digest,
                    byte_count=len(body),
                    status=status.value,
                    resource=unit.resource,
                    table=unit.table,
                    media_type=unit.media_type,
                    ext=ext,
                    part=unit.part,
                    index=unit.index,
                )
            )
    params = dict(adapter.params)
    same = previous is not None and dict(previous.params) == params and len(previous.units) == len(records)
    if (
        previous is not None
        and same
        and all((a.unit_id, a.sha256) == (b.unit_id, b.sha256) for a, b in zip(previous.units, records, strict=True))
    ):
        await raw.discard(adapter.source)
        return previous
    whole = await raw.snapshot(adapter.source) if is_complete and not accept_drop else None
    if whole is not None and dict(whole.params) == params:
        before, after = _row_bytes(whole.units), _row_bytes(records)
        if after < before * (1 - MAX_DROP):
            await raw.discard(adapter.source)
            raise SuspiciousDropError(f"{adapter.source}: {after} bytes where the last whole fetch had {before}")
    parent = previous.snapshot_id if previous else None
    snapshot = Snapshot(
        snapshot_id=snapshot_id(adapter.source, [(u.unit_id, u.sha256) for u in records], params, parent),
        source=adapter.source,
        parent=parent,
        watermark=watermark,
        fetched_at=now().astimezone(UTC).isoformat(),
        is_complete=is_complete,
        params=params,
        units=tuple(records),
    )
    return await raw.commit(snapshot)
