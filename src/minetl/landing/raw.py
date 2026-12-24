"""`Raw` over a `Files` store, laid out by `contracts.paths`.

While a source is fetched its bodies wait in local scratch, so nothing fetched is lost and nothing half-fetched is in
the store. `commit` moves them into the store and then writes the snapshot: small bodies together in Parquet packs
(a repository of one file per page would pass a hundred thousand files within weeks), each of at most `PACK_PART_BYTES`
of bodies so that only one is ever in memory, a large body on its own under its hash. A body an earlier snapshot already
holds is not stored again; its unit points at that pack. Nothing here is ever written twice: the packs of a commit that
is replayed after a crash have the same names and bytes, and those already there are left.

The one exception is a stored body that no longer has its hash. Whoever reads it finds that out, and its place is
written down in the work folder: it does not count as held from then on, so the next fetch brings it. A large body's
file is then replaced. A pack is made again, byte for byte, when all its bodies are to hand; when one is not, the others
go into the pack of the next snapshot, and whoever asks for them by their old place is given them from there.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import shutil
import tempfile
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import NoReturn, cast

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.connectors.ports import Limits
from minetl.contracts import raw_pack_path, raw_path, sha256_hex, sizes, snapshot_path, snapshot_prefix
from minetl.contracts.metadata import META_SNAPSHOT, META_SOURCE
from minetl.core.arrow import parquet_bytes
from minetl.landing.ports import (
    READING,
    DamagedBodyError,
    DamagedStoreError,
    FileBody,
    ScratchFullError,
    Snapshot,
    UnitRecord,
)
from minetl.store.files import Files, FsFiles

PACK_SCHEMA = pa.schema(
    [("unit_id", pa.string()), ("sha256", pa.string()), ("ext", pa.string()), ("body", pa.binary())]
)
SOURCE_REPO = "drksci/minetl-source"  # the public dataset the raw files are published to
PACK_ROW_GROUP = 8  # a few bodies a group, so one body is read without the whole pack
_PIECE = 8 * 1024 * 1024  # read from a remote store at a time
DAMAGED = "damaged.json"  # in the folder of a source: the places of stored bodies that were found damaged
FETCH = "fetch"  # the folder of a work folder that a `StoreRaw` is given: a folder a source


type _Place = tuple[str, str | None]  # a body's hash, and its pack or None for a file of its own


def _is_damage(exc: Exception) -> bool:
    """Whether a pack that is on this disk could not be read for what is in it. An error of the disk or its rights has
    an `errno`, and says nothing of the bytes."""
    return isinstance(exc, (pa.ArrowException, KeyError, TypeError)) or (isinstance(exc, OSError) and exc.errno is None)


def _hash_of(path: Path) -> str:
    """Read a piece at a time."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@dataclass
class _OpenPack:
    """The pack last read from: its footer, where each body is, and the one row group held."""

    path: str
    file: pq.ParquetFile
    group_of: dict[str, int]
    group: int = -1
    bodies: dict[str, bytes | None] = field(default_factory=lambda: {})


class StoreRaw:
    def __init__(
        self,
        files: Files,
        scratch: Path | None = None,
        public: Files | None = None,
        max_scratch_bytes: int = Limits().max_scratch_bytes,
    ) -> None:
        self._files = files
        self.max_scratch_bytes = max_scratch_bytes  # a source's; a download is held to it as it arrives
        self._used: dict[str, int] = {}  # bytes waiting in scratch, by source
        self._public = public
        self._scratch = scratch or Path(tempfile.mkdtemp(prefix="minetl-scratch-"))
        self._open: _OpenPack | None = None
        self._damaged: dict[str, set[_Place]] = {}  # by source, as `DAMAGED` has it
        self._read: dict[str, Snapshot] = {}  # snapshots read or written, by path: add only, so never stale

    def folder(self, source: str) -> Path:
        return self._scratch / source

    def scratch(self, source: str) -> Path:
        return self.folder(source) / "bodies"

    def passing(self, source: str) -> Path:
        return self.scratch(source) / "passing"

    def _waiting(self, source: str, sha256: str, ext: str) -> Path:
        return self.scratch(source) / f"{sha256}.{ext}"

    def _wait(self, source: str) -> list[Path]:
        return [p for p in self.scratch(source).glob("*") if p.is_file()]

    async def put(self, source: str, chunks: AsyncIterator[bytes], ext: str) -> tuple[str, int]:
        """Keep a body in scratch under its hash until its snapshot is committed; return the hash and the length. It is
        written as it arrives, and takes its name only when whole. The file of a `FileBody` is renamed, not copied, and
        is gone afterwards however this ends. Idempotent."""
        self.passing(source).mkdir(parents=True, exist_ok=True)
        if source not in self._used:  # what an attempt before this process left waiting counts too
            self._used[source] = sum(p.stat().st_size for p in self._wait(source))
        used = self._used[source]

        def fits(size: int) -> None:
            if used + size > self.max_scratch_bytes:
                raise ScratchFullError(f"{source}: more than {self.max_scratch_bytes} bytes wait in scratch")

        tmp = chunks.path if isinstance(chunks, FileBody) else self.passing(source) / f"{uuid.uuid4().hex}.tmp"
        try:
            if isinstance(chunks, FileBody):
                size = tmp.stat().st_size
                fits(size)
                with tmp.open("rb") as file:
                    digest = await asyncio.to_thread(hashlib.file_digest, file, "sha256")
            else:
                digest, size = hashlib.sha256(), 0
                with tmp.open("wb") as file:
                    async for chunk in chunks:
                        size += len(chunk)
                        fits(size)
                        digest.update(chunk)
                        file.write(chunk)
            path = self._waiting(source, digest.hexdigest(), ext)
            before = path.stat().st_size if path.is_file() else 0
            shutil.move(tmp, path)  # a rename on one disk; in place of one that waits, whose bytes nobody has checked
            self._used[source] = used + size - before
        finally:
            tmp.unlink(missing_ok=True)
        return digest.hexdigest(), size

    async def commit(self, snapshot: Snapshot) -> Snapshot:
        """Store the snapshot's new bodies, then the snapshot; return it with each unit's place filled in.

        The snapshot file is written last: a crash before it leaves the previous snapshot current and at most packs
        nobody names yet, which the same commit finds and keeps. Each body is hashed as it is stored: one that a disk or
        a hand has changed since it was received would else be kept under its old hash for good.
        """
        source = snapshot.source
        await self.restore(source)
        held = await self._held(source, snapshot.parent, {u.sha256 for u in snapshot.units})
        new: dict[str, UnitRecord] = {}  # hash -> the first unit by id that has it: the same however units are listed
        for unit in sorted(snapshot.units, key=lambda u: u.unit_id):
            if unit.sha256 not in held:
                new.setdefault(unit.sha256, unit)
        parts: list[list[UnitRecord]] = []
        size = 0
        for unit in new.values():
            if unit.byte_count >= sizes.TARGET_UNIT_BYTES:
                held[unit.sha256] = None
                path = raw_path(source, unit.sha256, unit.ext)
                if not await self._files.exists(path):
                    waiting = self._waiting(source, unit.sha256, unit.ext)
                    if await asyncio.to_thread(_hash_of, waiting) != unit.sha256:
                        await self._refuse_damage(source)
                    await self._files.put_file(path, waiting)
                continue
            if not parts or size + unit.byte_count > sizes.PACK_PART_BYTES:
                parts.append([])
                size = 0
            parts[-1].append(unit)
            size += unit.byte_count
        for n, part in enumerate(parts):
            path = raw_pack_path(source, snapshot.snapshot_id, n)
            held.update({u.sha256: PurePosixPath(path).stem for u in part})
            if not await self._files.exists(path):
                data = await asyncio.to_thread(self._pack_bytes, source, snapshot.snapshot_id, part)
                if data is None:
                    await self._refuse_damage(source)
                await self._files.write(path, data)
        done = replace(snapshot, units=tuple(replace(u, pack=held[u.sha256]) for u in snapshot.units))
        path = snapshot_path(source, snapshot.snapshot_id)
        await self._files.write(path, (json.dumps(done.to_json(), indent=1, sort_keys=True) + "\n").encode())
        self._read[path] = done
        await self.discard(source)
        await self.clear(source)
        return done

    async def _refuse_damage(self, source: str) -> NoReturn:
        """Remove every waiting body that is not what its name says, so that one more attempt is enough."""

        def damaged() -> list[Path]:
            return [path for path in self._wait(source) if _hash_of(path) != path.stem]

        found = await asyncio.to_thread(damaged)
        for path in found:
            path.unlink(missing_ok=True)
        self._used.pop(source, None)
        raise DamagedBodyError(f"{source}: {len(found)} bodies changed on this disk while they waited to be stored")

    def _pack_bytes(self, source: str, snapshot_id: str, units: list[UnitRecord]) -> bytes | None:
        """The pack; None when a body is damaged."""
        with READING:
            bodies = [self._waiting(source, u.sha256, u.ext).read_bytes() for u in units]
            if any(sha256_hex(body) != u.sha256 for body, u in zip(bodies, units, strict=True)):
                return None
            return self._pack_of(source, snapshot_id, units, bodies)

    @staticmethod
    def _pack_of(source: str, snapshot_id: str, units: Sequence[UnitRecord], bodies: Sequence[bytes]) -> bytes:
        table = pa.table(
            {
                "unit_id": [u.unit_id for u in units],
                "sha256": [u.sha256 for u in units],
                "ext": [u.ext for u in units],
                "body": bodies,
            },
            schema=PACK_SCHEMA,
        )
        meta = {META_SOURCE: source, META_SNAPSHOT: snapshot_id}
        return parquet_bytes(table, meta, row_group_size=PACK_ROW_GROUP)

    async def discard(self, source: str) -> None:
        """Drop what was only passing through: an unfinished download, a decode's copies."""
        shutil.rmtree(self.passing(source), ignore_errors=True)
        self._remove_empty(source)

    async def clear(self, source: str, keep: Collection[str] = ()) -> None:
        """Drop the bodies waiting for a source (they are stored, or are not wanted any more), but those in `keep`."""
        for path in self._wait(source):
            if path.stem not in keep:
                path.unlink(missing_ok=True)
        self._used.pop(source, None)
        self._remove_empty(source)

    def _remove_empty(self, source: str) -> None:
        with contextlib.suppress(OSError):  # not there, or something else is still in it
            self.scratch(source).rmdir()

    async def missing(self, source: str, bodies: Mapping[str, str]) -> set[str]:
        left = {sha256 for sha256, ext in bodies.items() if not self._waiting(source, sha256, ext).is_file()}
        latest = await self.snapshot(source, complete=False) if left else None
        return left - (await self._held(source, latest.snapshot_id, left)).keys() if latest else left

    async def _held(self, source: str, parent: str | None, wanted: set[str]) -> dict[str, str | None]:
        """Body hash -> where an earlier snapshot keeps it (a pack's stem, or None for a file of its own), looking back
        until every one `wanted` is found. A quarantined body is stored like any other, and a readable one kept beside
        it may be named last by a snapshot before the parent."""
        held: dict[str, str | None] = {}
        next_id = parent
        while next_id is not None and not wanted <= held.keys():
            before = await self._snapshot_at(snapshot_path(source, next_id))
            for unit in before.units:
                if self.is_whole(source, [unit]):
                    held.setdefault(unit.sha256, unit.pack)
            next_id = before.parent
        return held

    async def _holding(self, path: str) -> Files:
        """The store to read a raw file from: this one, or the public dataset once it was cleared here."""
        if await self._files.exists(path):
            return self._files
        if self._public is None:
            self._public = FsFiles(f"hf://datasets/{SOURCE_REPO}")
        return self._public

    # -- stored bodies that were found damaged

    def _damage(self, source: str) -> set[_Place]:
        if source not in self._damaged:
            try:
                said = json.loads((self.folder(source) / DAMAGED).read_bytes())
                self._damaged[source] = {(str(sha), pack) for sha, pack in said}
            except (OSError, ValueError, TypeError):  # none, or cut short: whoever reads the body finds it again
                self._damaged[source] = set()
        return self._damaged[source]

    def _note(self, source: str, damaged: set[_Place]) -> None:
        self._damaged[source] = damaged
        file = self.folder(source) / DAMAGED
        if damaged:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(sorted(damaged, key=str)))
        else:
            file.unlink(missing_ok=True)

    def is_whole(self, source: str, units: Iterable[UnitRecord]) -> bool:
        damaged = self._damage(source)
        return not damaged or not any((u.sha256, u.pack) in damaged for u in units)

    async def _in_pack(self, source: str, pack: str) -> list[UnitRecord]:
        """The units whose bodies are the rows of a pack, in their order."""
        snapshot = await self._snapshot_at(snapshot_path(source, pack.rpartition("-")[0]))
        found: dict[str, UnitRecord] = {}
        for unit in sorted(snapshot.units, key=lambda u: u.unit_id):
            if unit.pack == pack:
                found.setdefault(unit.sha256, unit)
        return list(found.values())

    def _whole_in(self, source: str, pack: str) -> dict[str, bytes]:
        """The bodies of a pack in this store that can be read and have their hash."""
        snapshot_id, _, part = pack.rpartition("-")
        local = self._files.local_path(raw_pack_path(source, snapshot_id, int(part)))
        found: dict[str, bytes] = {}
        if local is None:
            return found
        damage = (pa.ArrowException, KeyError, TypeError, OSError)
        with contextlib.suppress(*damage), READING:
            file = pq.ParquetFile(local)
            for group in range(file.num_row_groups):
                with contextlib.suppress(*damage):
                    bodies = cast("list[bytes]", file.read_row_group(group, columns=["body"])["body"].to_pylist())
                    found.update((sha256_hex(body), body) for body in bodies)
        return found

    async def _notice(self, source: str, unit: UnitRecord) -> None:
        """Write down that the place of `unit` is damaged; of a pack, each body that is, so that one fetch is enough."""
        found: set[_Place] = {(unit.sha256, unit.pack)}
        if unit.pack is not None:
            whole = await asyncio.to_thread(self._whole_in, source, unit.pack)
            found |= {(u.sha256, u.pack) for u in await self._in_pack(source, unit.pack) if u.sha256 not in whole}
        self._note(source, self._damage(source) | found)

    async def _undamaged[T](self, source: str, unit: UnitRecord, read: Callable[[UnitRecord], Awaitable[T]]) -> T:
        """Read a body where its snapshot says, or, when it is damaged there, where a later one keeps it."""
        if self.is_whole(source, [unit]):
            try:
                return await read(unit)
            except DamagedStoreError:
                await self._notice(source, unit)
        latest = await self.snapshot(source, complete=False)
        place = await self._held(source, latest.snapshot_id if latest else None, {unit.sha256})
        if unit.sha256 not in place:
            raise DamagedStoreError(f"{unit.unit_id}: the stored body does not have the hash its snapshot records")
        return await self._undamaged(source, replace(unit, pack=place[unit.sha256]), read)  # each place once

    async def lost(self, source: str) -> set[str]:
        wanted = {sha256 for sha256, _ in self._damage(source)}
        latest = await self.snapshot(source, complete=False) if wanted else None
        return wanted - (await self._held(source, latest.snapshot_id, wanted)).keys() if latest else wanted

    async def look_again(self, source: str) -> None:
        damaged = self._damage(source)
        if not damaged:
            return
        self._open = None  # it may be of the file that was replaced
        whole: set[_Place] = set()
        for unit in [u for s in await self.chain(source, complete=False) for u in s.units]:
            if (place := (unit.sha256, unit.pack)) in damaged - whole:
                with contextlib.suppress(OSError, ValueError):  # as damaged as before, or not to be had now
                    await (self._path if unit.pack is None else self._opened)(source, unit)
                    whole.add(place)
        if whole:
            self._note(source, damaged - whole)

    async def restore(self, source: str) -> None:
        damaged = self._damage(source)
        if not damaged:
            return
        mended: set[_Place] = set()
        waiting = {p.stem: p for p in self._wait(source)}

        async def is_good(sha256: str) -> bool:
            return sha256 in waiting and await asyncio.to_thread(_hash_of, waiting[sha256]) == sha256

        for sha256, pack in damaged:
            if pack is None and await is_good(sha256):
                ext = waiting[sha256].suffix.removeprefix(".")
                await self._files.put_file(raw_path(source, sha256, ext), waiting[sha256])
                mended.add((sha256, None))
        for pack in sorted({pack for _, pack in damaged if pack is not None}):
            units = await self._in_pack(source, pack)
            bodies = await asyncio.to_thread(self._whole_in, source, pack)
            for unit in units:
                if unit.sha256 not in bodies and await is_good(unit.sha256):
                    bodies[unit.sha256] = waiting[unit.sha256].read_bytes()
            if all(unit.sha256 in bodies for unit in units):
                snapshot_id, _, part = pack.rpartition("-")
                data = self._pack_of(source, snapshot_id, units, [bodies[u.sha256] for u in units])
                await self._files.write(raw_pack_path(source, snapshot_id, int(part)), data)
                mended |= {place for place in damaged if place[1] == pack}
        if mended:
            self._open = None  # it may be of the file that was replaced
            self._note(source, damaged - mended)

    async def open(self, source: str, unit: UnitRecord) -> bytes:
        return await self._undamaged(source, unit, lambda place: self._opened(source, place))

    async def _opened(self, source: str, unit: UnitRecord) -> bytes:
        if unit.pack is None:
            path = raw_path(source, unit.sha256, unit.ext)
            body = await (await self._holding(path)).read(path)
        else:
            snapshot_id, _, part = unit.pack.rpartition("-")
            path = raw_pack_path(source, snapshot_id, int(part))
            try:
                body = await self._packed(source, unit.pack, unit.sha256)
            except (pa.ArrowException, KeyError, TypeError, OSError) as exc:
                if not _is_damage(exc) or not await self._files.exists(path):
                    raise
                body = b""
        if sha256_hex(body) != unit.sha256:
            await self._refuse_stored(unit, path)
        return body

    async def _refuse_stored(self, unit: UnitRecord, path: str) -> NoReturn:
        """Only what this store holds can be mended here: the public copy is another matter."""
        error = DamagedStoreError if await self._files.exists(path) else ValueError
        raise error(f"{unit.unit_id}: the stored body does not have the hash its snapshot records")

    async def path(self, source: str, unit: UnitRecord) -> Path:
        """A large body (kept on its own) as a file: where a local store has it, else copied into scratch a piece at a
        time."""
        return await self._undamaged(source, unit, lambda place: self._path(source, place))

    async def _path(self, source: str, unit: UnitRecord) -> Path:
        stored = raw_path(source, unit.sha256, unit.ext)
        files = await self._holding(stored)
        local = files.local_path(stored)
        target = Path(local) if local else self.passing(source) / f"{unit.sha256}.{unit.ext}"
        if not target.is_file():
            if unit.byte_count > self.max_scratch_bytes:
                raise ScratchFullError(f"{unit.unit_id}: {unit.byte_count} bytes are over the scratch cap")
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f".{target.name}.tmp")
            with tmp.open("wb") as file:
                for start in range(0, unit.byte_count, _PIECE):
                    end = min(start + _PIECE, unit.byte_count)
                    file.write(await files.read_range(stored, start, end))
            tmp.replace(target)
        if await asyncio.to_thread(_hash_of, target) != unit.sha256:
            await self._refuse_stored(unit, stored)
        return target

    async def body(self, source: str, unit: UnitRecord) -> bytes | Path:
        """What a parse is given: the bytes of a small body, the file of a large one."""
        return await (self.path(source, unit) if unit.pack is None else self.open(source, unit))

    async def received(self, source: str, unit: UnitRecord) -> bytes | Path:
        waiting = self._waiting(source, unit.sha256, unit.ext)
        if waiting.is_file():
            return waiting
        latest = await self.snapshot(source, complete=False)
        held = await self._held(source, latest.snapshot_id if latest else None, {unit.sha256})
        return await self.body(source, replace(unit, pack=held[unit.sha256]))

    async def _packed(self, source: str, pack: str, sha256: str) -> bytes:
        """One body of a pack, reading only its row group from a local store."""
        snapshot_id, _, part = pack.rpartition("-")
        path = raw_pack_path(source, snapshot_id, int(part))
        if self._open is None or self._open.path != path:
            files = await self._holding(path)
            local = files.local_path(path)
            file = pq.ParquetFile(local or io.BytesIO(await files.read(path)))
            group_of: dict[str, int] = {}
            for g in range(file.num_row_groups):
                for digest in cast("list[str]", file.read_row_group(g, columns=["sha256"])["sha256"].to_pylist()):
                    group_of[digest] = g
            self._open = _OpenPack(path, file, group_of)
        opened = self._open
        group = opened.group_of[sha256]
        if opened.group != group:
            table = opened.file.read_row_group(group, columns=["sha256", "body"])
            digests = cast("list[str]", table["sha256"].to_pylist())
            opened.bodies = dict(zip(digests, cast("list[bytes | None]", table["body"].to_pylist()), strict=True))
            opened.group = group
        return opened.bodies[sha256] or b""  # a null is damage too, and is refused by its hash

    async def snapshot(self, source: str, *, complete: bool = True) -> Snapshot | None:
        """The latest snapshot of a source, its whole memory: the one no other snapshot names as its parent. With
        `complete`, a sample (a pin) is passed over for the latest whole fetch before it."""
        return self._latest(await self._snapshots(source), complete)

    async def parent(self, snapshot: Snapshot) -> Snapshot | None:
        """The snapshot this one was taken after."""
        if snapshot.parent is None:
            return None
        return await self._snapshot_at(snapshot_path(snapshot.source, snapshot.parent))

    async def chain(self, source: str, *, complete: bool = True) -> list[Snapshot]:
        found = await self._snapshots(source)
        out: list[Snapshot] = []
        at = self._latest(found, complete)
        while at is not None:
            out.append(at)
            at = found[at.parent] if at.is_delta and at.parent else None
        return out[::-1]

    async def units(self, source: str, *, complete: bool = True) -> dict[str, UnitRecord]:
        return {u.unit_id: u for s in await self.chain(source, complete=complete) for u in s.units}

    async def _snapshots(self, source: str) -> dict[str, Snapshot]:
        found: dict[str, Snapshot] = {}
        for path in await self._files.list(snapshot_prefix(source)):
            s = await self._snapshot_at(path)
            found[s.snapshot_id] = s
        return found

    async def _snapshot_at(self, path: str) -> Snapshot:
        if path not in self._read:
            self._read[path] = Snapshot.from_json(json.loads(await self._files.read(path)))
        return self._read[path]

    @staticmethod
    def _latest(found: dict[str, Snapshot], complete: bool) -> Snapshot | None:
        parents = {s.parent for s in found.values()}
        tips = [s for s in found.values() if s.snapshot_id not in parents]
        latest = max(tips, key=lambda s: (s.fetched_at, s.snapshot_id)) if tips else None
        while complete and latest is not None and not latest.is_complete:
            latest = found.get(latest.parent or "")
        return latest
