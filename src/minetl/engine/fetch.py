"""Fetching as CocoIndex components: the driver that resumes (ADR 0009).

A unit is one memoised component, known by its place in the source, by what is asked and by the publisher's change
marker, so one that was finished before is not asked for again: not after a kill, and not when only another table of the
source changed. Its bodies go to `Raw`'s waiting place, undeclared; what CocoIndex tracks is one small record a unit,
the hash and size of each of its bodies. The permanent store is written afterwards, by `land`.

`<folder of the source>/state` is CocoIndex's, `files` holds the records and `bodies` what waits. They are only good
together: CocoIndex does not notice a file that went missing, so the records are checked before an update and after it,
and when one fails, all three are discarded and the source is fetched again.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from minetl.engine.app import environment  # before cocoindex: it turns the usage events off

import cocoindex as coco  # isort: skip
from cocoindex.connectors import localfs  # isort: skip

from minetl.connectors import registry
from minetl.connectors.drive import Get, Unit, Want
from minetl.connectors.kind import Kind
from minetl.connectors.pagecache import TWELVE_HOURS
from minetl.connectors.ports import Page
from minetl.contracts import jcs, sha256_hex
from minetl.landing.connector import ext_of
from minetl.landing.land import SuspiciousDropError
from minetl.landing.ports import PLAIN, Drive, Kept, Raw, chunks_of


@dataclass(frozen=True)
class _Wanted:
    """A unit to fetch, and what makes it the same one as before."""

    unit: Unit
    request: str
    version: str

    @property
    def path(self) -> tuple[str, str, str]:
        return self.unit.table, str(self.unit.part), self.unit.key

    @property
    def record(self) -> str:
        return f"{sha256_hex(jcs(list(self.path)))}.json"  # the publisher's names are no file names


def _key(wanted: _Wanted) -> object:
    return (*wanted.path, wanted.request, wanted.version)


@dataclass(frozen=True)
class _Body:
    sha256: str
    byte_count: int
    ext: str


@dataclass(frozen=True)
class _Fetcher:
    """What a component fetches with; nothing of it is part of a memo."""

    kind: Kind
    get: Get
    raw: Raw

    async def fetch(self, unit: Unit) -> list[_Body]:
        fetched = await asyncio.to_thread(self.kind.fetch, unit, self.get)
        ext, source = ext_of(unit.media_type), self.kind.spec.source_id
        return [_Body(*await self.raw.put(source, chunks_of(data), ext), ext) for data in fetched.bodies]


_FETCHER = coco.ContextKey[_Fetcher]("minetl_fetcher")
_RECORDS = coco.ContextKey[Path]("minetl_fetch_records")


# `version` with `logic_tracking="self"`: an edit to our code is not a reason to ask a publisher again. What does change
# a request is in `Want.request`.
@coco.fn(memo=True, memo_key={"wanted": _key}, logic_tracking="self", version=1)
async def _unit(wanted: _Wanted, records: localfs.DirTarget) -> None:  # pyright: ignore[reportMissingTypeArgument]
    bodies = await coco.use_context(_FETCHER).fetch(wanted.unit)
    records.declare_file(
        filename=Path(wanted.record), content=jcs([vars(body) for body in bodies]), create_parent_dirs=True
    )


@coco.fn
async def _source(units: Sequence[_Wanted]) -> None:
    records = await localfs.mount_dir_target(_RECORDS)
    for wanted in units:
        await coco.use_mount(coco.component_subpath(*wanted.path), _unit, wanted, records)


@dataclass(frozen=True)
class _Fetching:
    """One source's units by way of its records. `Drive.go` of the driver that resumes."""

    raw: Raw

    def __call__(self, kind: Kind, get: Get, want: Want) -> Iterator[Page]:
        """On a thread and an event loop of its own, so that nobody who stops waiting can cancel the update."""
        yield from asyncio.run(self._pages(kind, get, want))

    async def _pages(self, kind: Kind, get: Get, want: Want) -> list[Kept]:
        source = kind.spec.source_id
        units = [
            _Wanted(unit, want.request, unit.version or want.versions.get(unit.table, want.version))
            for unit in kind.units(get)
        ]
        if not units and not want.may_be_empty:  # to CocoIndex it would say that nothing exists any more
            raise SuspiciousDropError(f"{source}: nothing is listed, where the last whole fetch had units")
        for _ in range(2):
            if await self._is_sound(source, want):
                await self._update(units, _Fetcher(kind, get, self.raw))
                if (pages := self._read(source, units)) is not None and await self._is_sound(source, want):
                    return pages
            await self._discard(source)
        raise RuntimeError(f"{source}: the records of a fetch made just now cannot be read")

    async def _update(self, units: Sequence[_Wanted], fetcher: _Fetcher) -> None:
        source = fetcher.kind.spec.source_id
        builder = coco.EnvironmentBuilder()
        builder.provide(_FETCHER, fetcher)
        builder.provide(_RECORDS, self._records(source))
        state = self.raw.folder(source) / "state"
        env = environment(state, builder)
        if env is None:
            await self._discard(source)
            env = environment(state, builder)
        if env is None:
            raise RuntimeError(f"{source}: a new state folder cannot be read")
        try:
            settings = coco.AppConfig(name="minetl_fetch", environment=env, max_inflight_components=1)
            await coco.App(settings, _source, tuple(units)).update()
        finally:
            env.close()

    # -- the records

    def _records(self, source: str) -> Path:
        return self.raw.folder(source) / "files"

    async def _discard(self, source: str) -> None:
        for name in ("state", "files"):
            shutil.rmtree(self.raw.folder(source) / name, ignore_errors=True)
        await self.raw.clear(source)

    async def _is_sound(self, source: str, want: Want) -> bool:
        """Whether every record can be read and each body it names is waiting or stored. Under a weak marker what waits
        is used for twelve hours, as a page of the frozen pipeline's cache is."""
        found = list(self._records(source).glob("*.json"))
        if want.is_weak and any(time.time() - p.stat().st_mtime > TWELVE_HOURS for p in found):
            return False
        try:
            bodies = [body for path in found for body in _bodies(path)]
        except (ValueError, TypeError):
            return False
        return not await self.raw.missing(source, {body.sha256: body.ext for body in bodies})

    def _read(self, source: str, units: Sequence[_Wanted]) -> list[Kept] | None:
        """The bodies of the units, in order; None when a unit has no record."""
        out: list[Kept] = []
        for wanted in units:
            path, unit = self._records(source) / wanted.record, wanted.unit
            if not path.is_file():
                return None
            for body in _bodies(path):
                out.append(
                    Kept(
                        index=len(out),
                        media_type=unit.media_type,
                        table=unit.table,
                        part=unit.part,
                        sha256=body.sha256,
                        byte_count=body.byte_count,
                    )
                )
        return out


def _bodies(record: Path) -> list[_Body]:
    return [_Body(**body) for body in cast("list[dict[str, str | int]]", json.loads(record.read_bytes()))]  # pyright: ignore[reportArgumentType]


def driver(raw: Raw, kind: str) -> Drive:
    """How `run` and `land` go through a source of this kind. A kind whose bodies are not files is walked, and resumes
    by its page cache, until its pages are fetched here (`cocoindex-sources` 3.1 to 3.3)."""
    return Drive(_Fetching(raw), is_resumable=True) if registry.registered()[kind].spools else PLAIN
