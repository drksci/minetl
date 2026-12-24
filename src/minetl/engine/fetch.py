"""Fetching as CocoIndex components: the driver that resumes (ADR 0009).

A unit is one memoised component, known by its place in the source, by what is asked and by the publisher's change
marker, so one that was finished before is not asked for again: not after a kill, and not when only another table of the
source changed. A page returns the unit that follows it, so a table is a chain of components, one after another. The
files of a collection stand alone, and are mounted a batch at a time.

The bodies of a unit go to `Raw`'s waiting place, undeclared; what CocoIndex tracks is one small record a unit, the hash
and size of each of its bodies. The permanent store is written afterwards, by `land`.

`<folder of the source>/state` is CocoIndex's, `files` holds the records and `bodies` what waits. They are only good
together: CocoIndex does not notice a file that went missing. A record that cannot be read costs its own unit. When a
body is gone, or a record is too old, all three are discarded and the source is fetched again.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import warnings
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from minetl.engine.app import environment  # before cocoindex: it turns the usage events off

import cocoindex as coco  # isort: skip
from cocoindex.connectors import localfs  # isort: skip

from minetl.connectors.drive import Ask, Get, Held, Params, Part, Unit, Want
from minetl.connectors.kind import Kind
from minetl.connectors.ports import UNFINISHED_FOR_S, Page
from minetl.contracts import jcs, sha256_hex
from minetl.core.errors import RefusedError, TransientError, UpstreamError
from minetl.core.http import HttpResponse, Validators
from minetl.landing.connector import ext_of
from minetl.landing.land import MAX_UNCHANGED, SuspiciousDropError
from minetl.landing.ports import READING, Drive, Kept, Patience, Raw, chunks_of
from minetl.landing.transport import NotAskedError

# The most files of one batch, however small they are: one that is mounted and not asked for, because the host was given
# up on, still costs CocoIndex 0.13 s on a spinning disk.
BATCH_FILES = 512
UNSIZED_BYTES = 1024**2  # what a file counts for when its listing gives no size

RECORDS = "files"  # in the folder of a source, beside its bodies
STATE = "state"

# What CocoIndex keeps of a page is the unit that follows it. `Kind.at_types` is registered with the kind.
with warnings.catch_warnings():  # that a dataclass inside another is not pickled; a next unit is returned on its own
    warnings.simplefilter("ignore", UserWarning)
    coco.serialize_by_pickle(Unit)
for _type in (Unit, Ask, Params, Part, Validators):
    coco.unpickle_safe(_type)


class _NextBatchError(Exception):
    """A file that was not asked for, because the batch had enough."""


@dataclass(frozen=True)
class _Wanted:
    """A unit to fetch, and what makes it the same one as before."""

    unit: Unit
    request: str
    version: str
    records: Path  # the folder of the source's records
    turn: int = 0  # of a place that comes again in one pass, as a gappy layer's windows do while they narrow

    @property
    def place(self) -> tuple[str, str, str]:
        return self.unit.table, str(self.unit.part), self.unit.key

    @property
    def path(self) -> tuple[str, ...]:
        return (*self.place, str(self.turn))

    @property
    def record(self) -> str:
        return f"{sha256_hex(jcs(list(self.path)))}.json"  # the publisher's names are no file names

    def then(self, unit: Unit) -> _Wanted:
        return replace(self, unit=unit, version=unit.version or self.version, turn=0)

    def __coco_memo_key__(self) -> object:
        return (*self.path, self.request, self.version, self.unit.at)  # `at` says which listing a chain follows

    def __coco_memo_state__(self, before: object) -> coco.MemoStateOutcome:
        """CocoIndex asks this before it takes a unit for finished: it is not when its record cannot be read, and then
        that unit alone is fetched again."""
        return coco.MemoStateOutcome(state=None, memo_valid=_Record.read(self.records / self.record) is not None)


@dataclass(frozen=True)
class _Record:
    """What is written of a finished unit."""

    version: str
    fetched_at: str
    bodies: tuple[tuple[str, int, str], ...]  # the hash, the length and the extension of each

    def to_bytes(self) -> bytes:
        said = {"version": self.version, "fetched_at": self.fetched_at, "bodies": [list(b) for b in self.bodies]}
        return jcs(said)

    @staticmethod
    def read(path: Path) -> _Record | None:
        """None: there is none, or it cannot be read."""
        try:
            data = json.loads(path.read_bytes())
            bodies = tuple((str(sha), int(size), str(ext)) for sha, size, ext in data["bodies"])
            return _Record(str(data["version"]), str(data["fetched_at"]), bodies)
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def is_good(self, now: datetime, weak: frozenset[str]) -> bool:
        """What was received under a weak marker is good for `UNFINISHED_FOR_S` (once the fetch is whole the marker is
        another), and under any marker for as long as `land` believes an equal one."""
        limit = timedelta(seconds=UNFINISHED_FOR_S) if self.version in weak else MAX_UNCHANGED
        return now - datetime.fromisoformat(self.fetched_at) <= limit


class _OneInMemory:
    """`Get` for one unit: a page is received into a file and read only when no other source's is in memory. It is held
    until the unit is written, or asks again; never while a publisher is waited for."""

    def __init__(self, get: Get, folder: Path) -> None:
        self._get, self._folder, self._is_reading = get, folder, False

    def __call__(self, ask: Ask, to: Path | None = None, *, fresh: bool = False) -> HttpResponse:
        self.let_go()
        if to is not None or ask.hold or ask.byte_range is not None:  # a file of the kind's own, or a small answer
            return self._get(ask, to, fresh=fresh)
        path = self._folder / uuid4().hex
        try:
            reply = self._get(ask, path, fresh=fresh)
            READING.acquire()
            self._is_reading = True
            return reply._replace(body=path.read_bytes()) if path.is_file() else reply
        finally:
            path.unlink(missing_ok=True)

    def spool(self, name: str) -> Path | None:
        return self._get.spool(name)

    def held(self, ask: Ask) -> Held | None:
        return self._get.held(ask)

    def let_go(self) -> None:
        if self._is_reading:
            self._is_reading = False
            READING.release()


@dataclass
class _Fetcher:
    """What a component fetches with; nothing of it is part of a memo."""

    kind: Kind
    get: Get
    raw: Raw
    now: Callable[[], datetime]
    patience: Patience | None = None  # of a collection
    room: int | None = None  # the bytes a batch still takes

    async def fetch(self, wanted: _Wanted) -> tuple[_Record, Unit | None]:
        if self.room is not None and self.room <= 0:
            raise _NextBatchError
        try:
            bodies, following = await self._fetched(wanted.unit)
        except NotAskedError:
            raise
        except Exception as exc:
            if self.patience is not None:  # here and not in the handler, which may hear of it after the next file began
                self.patience.failed(exc)
            raise
        if self.patience is not None:
            self.patience.answered()
        if self.room is not None:
            self.room -= sum(size for _, size, _ in bodies)
        return _Record(wanted.version, self.now().astimezone(UTC).isoformat(), bodies), following

    async def _fetched(self, unit: Unit) -> tuple[tuple[tuple[str, int, str], ...], Unit | None]:
        ext, source = ext_of(unit.media_type), self.kind.spec.source_id
        get = _OneInMemory(self.get, self.raw.passing(source))
        try:
            fetched = await asyncio.to_thread(self.kind.fetch, unit, get)
            bodies = [(*await self.raw.put(source, chunks_of(data), ext), ext) for data in fetched.bodies]
            return tuple(bodies), fetched.next
        finally:
            get.let_go()


_FETCHER = coco.ContextKey[_Fetcher]("minetl_fetcher")
_RECORDS = coco.ContextKey[Path]("minetl_fetch_records")


# `version` with `logic_tracking="self"`: an edit to our code is not a reason to ask a publisher again. What does change
# a request is in `Want.request`.
@coco.fn(memo=True, logic_tracking="self", version=1)
async def _unit(wanted: _Wanted, records: localfs.DirTarget[Any]) -> Unit | None:
    record, following = await coco.use_context(_FETCHER).fetch(wanted)
    records.declare_file(filename=Path(wanted.record), content=record.to_bytes(), create_parent_dirs=True)
    return following


@coco.fn
async def _source(units: Sequence[_Wanted], cap: int | None) -> list[_Wanted]:
    """Every unit of the source, each table's chain to its end. `cap` is a sample's: as many bodies of each table and
    part."""
    folder, records = coco.use_context(_RECORDS), await localfs.mount_dir_target(_RECORDS)
    done: list[_Wanted] = []
    turns: Counter[tuple[str, str, str]] = Counter()
    held: Counter[tuple[str, str]] = Counter()  # bodies of a table and part
    for first in units:
        wanted: _Wanted | None = first
        while wanted is not None and (cap is None or held[wanted.place[:2]] < cap):
            wanted = replace(wanted, turn=turns[wanted.place])
            turns[wanted.place] += 1
            following = await coco.use_mount(coco.component_subpath(*wanted.path), _unit, wanted, records)
            done.append(wanted)
            if cap is not None and (record := _Record.read(folder / wanted.record)):
                held[wanted.place[:2]] += len(record.bodies)
            wanted = wanted.then(following) if following is not None else None
    return done


@coco.fn
async def _batch(units: Sequence[_Wanted]) -> None:
    """Files of a collection. One that fails is told to the environment's handler, and the others go on."""
    records = await localfs.mount_dir_target(_RECORDS)
    await coco.mount_each(coco.component_subpath("batch"), _unit, [(w.record, w) for w in units], records)


@dataclass(frozen=True)
class _Fetching:
    """One source's units by way of its records. Each pass runs on a thread and an event loop of its own, so that nobody
    who stops waiting can cancel an update."""

    raw: Raw
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))

    def pages(self, kind: Kind, get: Get, want: Want) -> Iterator[Page]:
        yield from asyncio.run(self._pages(kind, get, want))

    def files(
        self, kind: Kind, get: Get, units: Sequence[Unit], batch_bytes: int, patience: Patience
    ) -> list[tuple[Unit, Kept | Exception]]:
        return asyncio.run(self._files(kind, get, units, batch_bytes, patience))

    async def _pages(self, kind: Kind, get: Get, want: Want) -> list[Kept]:
        source = kind.spec.source_id
        for cls in kind.at_types:
            coco.unpickle_safe(cls)
        units = tuple(
            _Wanted(
                unit, want.request, unit.version or want.versions.get(unit.table, want.version), self._records(source)
            )
            for unit in kind.units(get)
        )
        if not units and not want.may_be_empty:  # to CocoIndex it would say that nothing exists any more
            raise SuspiciousDropError(f"{source}: nothing is listed, where the last whole fetch had units")
        for _ in range(2):
            if await self._is_sound(source, want.weak):
                done = await self._update(
                    lambda config: coco.App(config, _source, units, want.cap), _Fetcher(kind, get, self.raw, self.now)
                )
                records = [_Record.read(self._records(source) / wanted.record) for wanted in done]
                if None not in records and await self._is_sound(source, want.weak):
                    found = [(w.unit, r) for w, r in zip(done, records, strict=True) if r is not None]
                    return _kept(found, want.cap)
            await self._discard(source)
        raise RuntimeError(f"{source}: the records of a fetch made just now cannot be read")

    async def _files(
        self, kind: Kind, get: Get, units: Sequence[Unit], batch_bytes: int, patience: Patience
    ) -> list[tuple[Unit, Kept | Exception]]:
        source = kind.spec.source_id
        for _ in range(2):
            if await self._is_sound(source):
                picked, held = self._picked(source, units, batch_bytes)
                failed: dict[str, Exception] = {}

                async def told(error: BaseException, context: coco.ExceptionContext, to: dict[str, Exception] = failed):
                    if not isinstance(error, Exception):
                        raise error
                    to[context.stable_path.rpartition("/")[2].strip('"')] = error  # the key `_batch` mounted it under

                fetcher = _Fetcher(kind, get, self.raw, self.now, patience, batch_bytes - held)
                await self._update(lambda config, picked=picked: coco.App(config, _batch, picked), fetcher, told)
                if await self._is_sound(source) and (done := self._settled(source, picked, failed)) is not None:
                    return done
            await self._discard(source)
        raise RuntimeError(f"{source}: the records of a fetch made just now cannot be read")

    def _picked(self, source: str, units: Sequence[Unit], batch_bytes: int) -> tuple[tuple[_Wanted, ...], int]:
        """The next files, about `batch_bytes` of them, and the bytes of those that a killed run had finished."""
        picked: list[_Wanted] = []
        size = held = 0
        for unit in units:
            if picked and (size >= batch_bytes or len(picked) == BATCH_FILES):
                break
            wanted = _Wanted(unit, "", unit.version or "", self._records(source))
            record = _Record.read(self._records(source) / wanted.record)
            if record is not None and record.version == wanted.version:
                known = sum(length for _, length, _ in record.bodies)
                held += known
            else:
                known = UNSIZED_BYTES if unit.size_bytes is None else unit.size_bytes
            size += known
            picked.append(wanted)
        return tuple(picked), held

    def _settled(
        self, source: str, picked: Sequence[_Wanted], failed: dict[str, Exception]
    ) -> list[tuple[Unit, Kept | Exception]] | None:
        """What became of each file that was got to; None when one that did not fail has no record."""
        out: list[tuple[Unit, Kept | Exception]] = []
        for wanted in picked:
            error = failed.get(wanted.record)
            if isinstance(error, NotAskedError | _NextBatchError):
                continue
            if isinstance(error, RefusedError | TransientError | UpstreamError):
                out.append((wanted.unit, error))
            elif error is not None:  # ours, not the publisher's answer to one file
                raise error
            elif (record := _Record.read(self._records(source) / wanted.record)) is None:
                return None
            else:
                (page,) = _kept([(wanted.unit, record)], None)
                out.append((wanted.unit, page))
        return out

    async def _update[R](
        self,
        app: Callable[[coco.AppConfig], coco.App[..., R]],
        fetcher: _Fetcher,
        told: Callable[..., Awaitable[None]] | None = None,
    ) -> R:
        source = fetcher.kind.spec.source_id
        builder = coco.EnvironmentBuilder()
        builder.provide(_FETCHER, fetcher)
        builder.provide(_RECORDS, self._records(source))
        self.raw.passing(source).mkdir(parents=True, exist_ok=True)
        state = self.raw.folder(source) / STATE
        env = environment(state, builder, told)
        if env is None:
            await self._discard(source)
            env = environment(state, builder, told)
        if env is None:
            raise RuntimeError(f"{source}: a new state folder cannot be read")
        try:
            settings = coco.AppConfig(name="minetl_fetch", environment=env, max_inflight_components=1)
            return await app(settings).update()
        finally:
            env.close()

    # -- the records

    def _records(self, source: str) -> Path:
        return self.raw.folder(source) / RECORDS

    async def _discard(self, source: str) -> None:
        await forget(self.raw, source)

    async def _is_sound(self, source: str, weak: frozenset[str] = frozenset()) -> bool:
        """Whether no record is too old, and each body they name is waiting or stored. One that cannot be read says
        nothing here: a kill leaves the record of the unit in flight half-written, and that unit is asked for again.
        `_Wanted` tells CocoIndex so. Whoever reads the records after the update checks once more."""
        found = [_Record.read(path) for path in self._records(source).glob("*.json")]
        records = [record for record in found if record is not None]
        if not all(r.is_good(self.now(), weak) for r in records):
            return False
        return not await self.raw.missing(source, {sha: ext for r in records for sha, _, ext in r.bodies})


def _kept(found: Sequence[tuple[Unit, _Record]], cap: int | None) -> list[Kept]:
    """The bodies of the units, in order, and no more than `cap` of a table and part."""
    out: list[Kept] = []
    seen: Counter[tuple[str, str]] = Counter()
    for unit, record in found:
        for sha256, byte_count, _ in record.bodies:
            seen[unit.table, unit.part] += 1
            if cap is None or seen[unit.table, unit.part] <= cap:
                said = Page(index=len(out), body=b"", media_type=unit.media_type, table=unit.table, part=unit.part)
                out.append(Kept(**dict(said), sha256=sha256, byte_count=byte_count))
    return out


async def forget(raw: Raw, source: str) -> None:
    """Discard what is kept of a source's fetch, so that the next one asks for everything."""
    for name in (STATE, RECORDS):
        shutil.rmtree(raw.folder(source) / name, ignore_errors=True)
    await raw.clear(source)


def last_received(raw: Raw, source: str) -> int:
    """When the newest unit of a source was finished, to tell a fetch that is coming in from one that is stuck; 0: none
    was. A count would not do: a unit fetched again replaces its record."""
    return max((path.stat().st_mtime_ns for path in (raw.folder(source) / RECORDS).glob("*.json")), default=0)


def driver(raw: Raw, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> Drive:
    """How `run` and `land` go through a source, of any kind."""
    fetching = _Fetching(raw, now)
    return Drive(fetching.pages, fetching.files, is_resumable=True)
