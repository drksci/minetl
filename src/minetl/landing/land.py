"""`land`: fetch a source's units, store each body, then write the snapshot. Idempotent; a failed run is run again."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from minetl.contracts import UnitStatus, snapshot_id
from minetl.landing.connector import ext_of
from minetl.landing.ports import Adapter, Raw, Snapshot, UnitRecord


async def land(
    adapter: Adapter,
    raw: Raw,
    *,
    is_complete: bool = True,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Snapshot:
    """Store every unit of the source and record them as one snapshot.

    Bodies are stored as they arrive, so nothing fetched is lost; the snapshot is written only after the last one, so
    a run that fails part-way leaves the previous snapshot current. An unchanged source gives the same snapshot id
    and writes nothing new.
    """
    previous = await raw.snapshot(adapter.source)
    known = {u.unit_id: u.sha256 for u in previous.units} if previous else {}
    watermark = await adapter.probe()
    records: list[UnitRecord] = []
    async for unit in adapter.units():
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
    sid = snapshot_id(adapter.source, [(u.unit_id, u.sha256) for u in records], params)
    if previous is not None and previous.snapshot_id == sid:
        return previous
    snapshot = Snapshot(
        snapshot_id=sid,
        source=adapter.source,
        parent=previous.snapshot_id if previous else None,
        watermark=watermark,
        fetched_at=now().astimezone(UTC).isoformat(),
        is_complete=is_complete,
        params=params,
        units=tuple(records),
    )
    await raw.write(snapshot)
    return snapshot
