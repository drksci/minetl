"""The ports of landing (PLAN.md section 7): `Adapter` reads one source, `Raw` keeps what was served.

Every call that waits on a network or a disk is async; `parse` is pure CPU and sync. There is no state beside the
data: a source's memory is its latest snapshot, and `land` can always be run again.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

import pyarrow as pa

from minetl.contracts import UnitStatus


@dataclass(frozen=True)
class Watermark:
    """What a cheap request says about the publisher's data. Equal strong watermarks mean nothing changed."""

    value: str | None = None
    is_strong: bool = False
    modified_at: str | None = None


@dataclass(frozen=True)
class FetchUnit:
    """One thing to fetch and keep: a page, a file, a tile. `unit_id` says what it covers."""

    unit_id: str
    resource: str  # the resource it belongs to (`contracts.resource_name` of the publisher's table)
    table: str  # the publisher's own name for that table or layer
    media_type: str
    part: str = "rows"
    index: int = 0
    body: bytes | None = field(default=None, compare=False, repr=False)  # set when listing already fetched it


@dataclass(frozen=True)
class UnitRecord:
    """A unit as a snapshot records it."""

    unit_id: str
    sha256: str
    byte_count: int
    status: str
    resource: str
    table: str
    media_type: str
    ext: str
    part: str = "rows"
    index: int = 0
    pack: str | None = None  # the stem of the pack file that holds the body; None for a large body kept on its own


@dataclass(frozen=True)
class Snapshot:
    """Everything fetched from a source at one time: the only record of it, written after the last unit is stored."""

    snapshot_id: str
    source: str
    parent: str | None
    watermark: Watermark
    fetched_at: str  # UTC, ISO 8601
    is_complete: bool
    params: Mapping[str, Any]
    units: tuple[UnitRecord, ...]

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_json(data: Mapping[str, Any]) -> Snapshot:
        return Snapshot(
            snapshot_id=data["snapshot_id"],
            source=data["source"],
            parent=data.get("parent"),
            watermark=Watermark(**data["watermark"]),
            fetched_at=data["fetched_at"],
            is_complete=bool(data["is_complete"]),
            params=dict(data.get("params") or {}),
            units=tuple(UnitRecord(**u) for u in data["units"]),
        )

    @property
    def stored(self) -> tuple[UnitRecord, ...]:
        return tuple(u for u in self.units if u.status in (UnitStatus.LANDED, UnitStatus.UNCHANGED))


class Adapter(Protocol):
    """Reads one source over one protocol. Read-only; every request goes through the shared polite HTTP client.

    `units` lists what there is to fetch, in a stable order; `fetch` yields one unit's body in chunks, exactly as
    served; `parse` turns stored bodies back into the source's tables (publisher's table name -> table, geometry as
    the one column `geometry_wkb`) and never touches the network.
    """

    source: str
    params: Mapping[str, Any]

    async def probe(self) -> Watermark: ...

    def units(self) -> AsyncGenerator[FetchUnit, None]: ...

    def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]: ...

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes]]) -> Mapping[str, pa.Table]: ...


class Raw(Protocol):
    """Unit bodies and snapshots. Add only. Bodies wait in local scratch until their snapshot is committed."""

    async def put(self, source: str, body: bytes, ext: str) -> str: ...

    async def commit(self, snapshot: Snapshot) -> Snapshot: ...

    async def open(self, source: str, unit: UnitRecord) -> bytes: ...

    async def discard(self, source: str) -> None: ...

    async def snapshot(self, source: str, *, complete: bool = True) -> Snapshot | None: ...
