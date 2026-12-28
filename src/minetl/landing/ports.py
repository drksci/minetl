"""The ports of landing (PLAN.md section 7): `Adapter` reads one source, `Raw` keeps what was served.

Every call that waits on a network or a disk is async; `parse` is pure CPU and sync. There is no state beside the
data: a source's memory is its latest snapshot, and `land` can always be run again. A caller that keeps a run history
may pass in what its last whole fetch saw (`LastFetch`); without it everything is fetched.
"""

from __future__ import annotations

import threading
from collections.abc import (
    AsyncGenerator,
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol, cast

import pyarrow as pa

from minetl.connectors.drive import Get, Unit, Want, walk
from minetl.connectors.kind import Kind
from minetl.connectors.ports import Page
from minetl.contracts import UnitStatus
from minetl.contracts.states import Part

# Held while bodies of a source are in memory: a page being checked, or the pages of a snapshot being packed. One source
# of the process at a time, however many publishers are asked; never while one of them is waited for.
READING = threading.Lock()


class ScratchFullError(OSError):
    """What waits to be stored passed the scratch cap (`Limits.max_scratch_bytes`); error class `resource`."""


class DamagedBodyError(OSError):
    """Bodies waiting to be stored no longer had the bytes that were received. They are removed, nothing of the snapshot
    is written, and their units are to be fetched again; error class `resource`."""


class DamagedStoreError(OSError):
    """A stored body no longer has the hash its snapshot records. `Raw` remembers it, so that it does not count as held
    and the next fetch brings it; error class `resource`."""


class FileBody:
    """A body that is already a file: the iterator of its chunks, and the path by which `Raw.put` takes the file over
    instead of writing a second copy."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._chunks = self._read()  # opens nothing until the first chunk is asked for

    def __aiter__(self) -> AsyncIterator[bytes]:
        return self

    async def __anext__(self) -> bytes:
        return await anext(self._chunks)

    async def _read(self) -> AsyncGenerator[bytes]:
        with self.path.open("rb") as file:
            while chunk := file.read(1 << 20):
                yield chunk


async def _one(body: bytes) -> AsyncGenerator[bytes]:
    yield body


def chunks_of(body: bytes | Path) -> AsyncIterator[bytes]:
    """A body as `Raw.put` takes it."""
    return FileBody(body) if isinstance(body, Path) else _one(body)


class Kept(Page):
    """A page whose body is with `Raw` already, waiting or stored."""

    sha256: str
    byte_count: int
    steps: tuple[str, ...] = ()  # as `Snapshot.answered_by`, of the requests that gave it
    etag: str | None = None  # of a file of a collection


class Patience(Protocol):
    """How long a pass over a collection goes on asking a host that fails."""

    def answered(self) -> None: ...

    def failed(self, error: Exception) -> None: ...


@dataclass(frozen=True)
class Drive:
    """How the units of a source are gone through. `go` yields what fetching each one gave, in order. `files` fetches a
    collection's next batch, of about so many bytes, and gives what became of each file it got to, in order; only a
    run fetches a collection, so the plain driver has none."""

    go: Callable[[Kind, Get, Want], Iterator[Page]]
    files: Callable[[Kind, Get, Sequence[Unit], int, Patience], list[tuple[Unit, Kept | Exception]]] | None = None
    is_resumable: bool = False  # what it fetched waits for the next attempt when this one fails
    forget: Callable[[str], Awaitable[None]] | None = None  # have a driver that resumes ask for all of a source again


PLAIN = Drive(walk)  # no engine and nothing kept: `check`, pins, the contract suite


@dataclass(frozen=True)
class Before:
    """What `land` knows of a source's last whole fetch, for a driver that resumes."""

    fetched_at: str | None = None
    is_believed: bool = True  # false when it is too old for an equal marker to say that nothing changed
    may_be_empty: bool = True  # false when it had units and nobody has accepted that they are gone


NOTHING_BEFORE = Before()


@dataclass(frozen=True)
class Watermark:
    """What a cheap request says about the publisher's data. Equal strong watermarks mean nothing changed."""

    value: str | None = None
    is_strong: bool = False
    modified_at: str | None = None


@dataclass(frozen=True)
class FetchMark:
    """What one `land` saw and asked, for the caller's run history."""

    value: str | None  # the watermark observed
    is_strong: bool
    request: str  # `Adapter.request`
    state: Mapping[str, Any]  # `Adapter.state`
    is_fetched: bool  # false when the watermark decided and nothing was fetched
    licences: Sequence[str] = ()  # the licence texts the publisher's answers stated (`landing.licence`)


@dataclass(frozen=True)
class LastFetch:
    """The last whole fetch of a source, as the caller's history has it: what `land` compares."""

    snapshot_id: str  # the whole snapshot that holds what it fetched
    fetched_at: str  # UTC, ISO 8601
    mark: FetchMark


@dataclass(frozen=True)
class FetchUnit:
    """One thing to fetch and keep: a page, a file, a tile. `unit_id` says what it covers."""

    unit_id: str
    resource: str  # the resource it belongs to (`contracts.resource_name` of the publisher's table)
    table: str  # the publisher's own name for that table or layer
    media_type: str
    part: str = Part.ROWS
    index: int = 0
    body: bytes | None = field(default=None, compare=False, repr=False)  # set when listing already fetched it
    path: Path | None = field(default=None, compare=False, repr=False)  # or the file it was downloaded to
    kept: tuple[str, int] | None = None  # or the hash and length of a body that is with `Raw` already
    # A file of a collection, listed before it is fetched:
    urls: tuple[str, ...] = ()  # where it is served, best first
    marker: str | None = None  # changes when the publisher changes the file (size, modified time)
    size_bytes: int | None = None  # as the listing declares it
    record: str | None = None  # the publisher's id of the record it belongs to, for the order of a run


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
    part: str = Part.ROWS
    index: int = 0
    pack: str | None = None  # the stem of the pack file that holds the body; None for a large body kept on its own
    marker: str | None = None  # the listing's change marker when the unit was fetched
    etag: str | None = None  # the server's own, of a file of a collection whose kind keeps it


@dataclass(frozen=True)
class Snapshot:
    """What was fetched from a source at one time, written after its last unit is stored.

    `units` is the whole listing, or with `is_delta` only what is added to or replaces the units of the parent
    chain: the source then holds the union along the chain, the later unit winning."""

    snapshot_id: str
    source: str
    parent: str | None
    watermark: Watermark
    fetched_at: str  # UTC, ISO 8601
    is_complete: bool
    params: Mapping[str, Any]
    units: tuple[UnitRecord, ...]
    is_delta: bool = False
    # table -> the publisher's columns it does not have, `<field> (<type>)`; no part of the snapshot's id
    left_out: Mapping[str, tuple[str, ...]] = field(default_factory=lambda: {})
    # the steps of the access ladder (D83) other than the plain request that answered; no part of the snapshot's id
    answered_by: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        """Unset `is_delta`, `left_out`, `answered_by`, `marker` and `etag` are left out, so a plain listing
        keeps its form."""
        out = asdict(self)
        if not self.is_delta:
            del out["is_delta"]
        if not self.left_out:
            del out["left_out"]
        if not self.answered_by:
            del out["answered_by"]
        for unit in out["units"]:
            if unit["marker"] is None:
                del unit["marker"]
            if unit["etag"] is None:
                del unit["etag"]
        return out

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
            is_delta=bool(data.get("is_delta", False)),
            answered_by=tuple(data.get("answered_by") or ()),
            left_out={t: tuple(n) for t, n in cast("Mapping[str, list[str]]", data.get("left_out") or {}).items()},
        )

    @property
    def stored(self) -> tuple[UnitRecord, ...]:
        return tuple(u for u in self.units if u.status in (UnitStatus.LANDED, UnitStatus.UNCHANGED))


class Adapter(Protocol):
    """Reads one source over one protocol. Read-only; every request goes through the shared polite HTTP client.

    `units` lists what there is to fetch, in a stable order; `fetch` yields one unit's body in chunks, exactly as
    served; `parse` turns stored bodies (their bytes, or the file of a large one) back into the source's tables
    (publisher's table name -> table, geometry as the one column `geometry_wkb`) and never touches the network.
    """

    source: str
    params: Mapping[str, Any]

    @property
    def left_out(self) -> Mapping[str, tuple[str, ...]]:
        """`Snapshot.left_out` of what `units` listed."""
        ...

    @property
    def answered_by(self) -> tuple[str, ...]:
        """`Snapshot.answered_by` of what was fetched."""
        ...

    @property
    def request(self) -> str:
        """A hash of everything that decides what is asked of the publisher; empty: always fetch."""
        ...

    @property
    def state(self) -> Mapping[str, Any]:
        """What to hand back to `recall` next time, such as an ETag."""
        ...

    def recall(self, state: Mapping[str, Any]) -> None:
        """The state of an earlier fetch of the same request, given before `probe`."""
        ...

    def download_into(self, folder: Path, max_bytes: int) -> None:
        """Where files are downloaded to from now on, none larger than `max_bytes`; the caller removes it."""
        ...

    async def probe(self) -> Watermark: ...

    def units(self, drive: Drive, before: Before = NOTHING_BEFORE) -> AsyncGenerator[FetchUnit, None]:
        """What there is to fetch, gone through by `drive`."""
        ...

    def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]: ...

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]: ...


class Raw(Protocol):
    """Unit bodies and snapshots. Add only. Bodies wait in local scratch until their snapshot is committed."""

    max_scratch_bytes: int  # what one source may have waiting

    async def put(self, source: str, chunks: AsyncIterator[bytes], ext: str) -> tuple[str, int]:
        """Keep a body as it arrives, or take over the file of a `FileBody`; return its SHA-256 and length."""
        ...

    def folder(self, source: str) -> Path:
        """The work folder of this source's fetch, which holds the two below."""
        ...

    def scratch(self, source: str) -> Path:
        """Where bodies wait for their snapshot, by hash; `clear` empties it."""
        ...

    def passing(self, source: str) -> Path:
        """Where a download under way and a decode's copies are; `discard` removes it."""
        ...

    async def missing(self, source: str, bodies: Mapping[str, str]) -> set[str]:
        """Of these bodies (hash -> extension), those that neither wait nor are stored."""
        ...

    def is_whole(self, source: str, units: Iterable[UnitRecord]) -> bool:
        """Whether none of these was found damaged in the store. Nothing is read for it."""
        ...

    async def lost(self, source: str) -> set[str]:
        """The hashes of the stored bodies that were found damaged and that no other place holds whole. No body is
        read."""
        ...

    async def look_again(self, source: str) -> None:
        """Read what was found damaged once more, since a person may have put it back."""
        ...

    async def restore(self, source: str) -> None:
        """Put back stored bodies that were found damaged, where one with their hash waits."""
        ...

    async def commit(self, snapshot: Snapshot) -> Snapshot:
        """Store the bodies and then the snapshot; `DamagedBodyError` when one is not what was received."""
        ...

    async def open(self, source: str, unit: UnitRecord) -> bytes: ...

    async def path(self, source: str, unit: UnitRecord) -> Path: ...

    async def body(self, source: str, unit: UnitRecord) -> bytes | Path: ...

    async def received(self, source: str, unit: UnitRecord) -> bytes | Path:
        """The body of a unit whose snapshot is not committed yet: it waits, or an earlier snapshot has it."""
        ...

    async def discard(self, source: str) -> None: ...

    async def clear(self, source: str, keep: Collection[str] = ()) -> None:
        """Remove the bodies that wait, but those of these hashes."""
        ...

    async def snapshot(self, source: str, *, complete: bool = True) -> Snapshot | None: ...

    async def parent(self, snapshot: Snapshot) -> Snapshot | None:
        """The snapshot this one was taken after."""
        ...

    async def chain(self, source: str, *, complete: bool = True) -> list[Snapshot]:
        """The snapshots that together hold the source now, oldest first: the latest one, and while it is a delta
        the ones before it."""
        ...

    async def units(self, source: str, *, complete: bool = True) -> dict[str, UnitRecord]:
        """Every unit the source holds now, by id: the union along the chain, the later winning."""
        ...
