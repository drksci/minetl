"""`Raw` over a `Files` store, laid out by `contracts.paths`.

While a source is fetched its bodies wait in local scratch, so nothing fetched is lost and nothing half-fetched is in
the store. `commit` moves them into the store and then writes the snapshot: small bodies together in Parquet packs
(a repository of one file per page would pass a hundred thousand files within weeks), each of at most `PACK_PART_BYTES`
of bodies so that only one is ever in memory, a large body on its own under its hash. A body an earlier snapshot already
holds is not stored again; its unit points at that pack. Nothing here is ever written twice: the packs of a commit that
is replayed after a crash have the same names and bytes, and those already there are left.
"""

from __future__ import annotations

import asyncio
import io
import json
import shutil
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import cast

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import raw_pack_path, raw_path, sha256_hex, sizes, snapshot_path, snapshot_prefix
from minetl.core.arrow import parquet_bytes
from minetl.landing.ports import Snapshot, UnitRecord
from minetl.store.files import Files, FsFiles

PACK_SCHEMA = pa.schema(
    [("unit_id", pa.string()), ("sha256", pa.string()), ("ext", pa.string()), ("body", pa.binary())]
)
SOURCE_REPO = "drksci/minetl-source"  # the public dataset the raw files are published to
PACK_ROW_GROUP = 8  # a few bodies a group, so one body is read without the whole pack


@dataclass
class _OpenPack:
    """The pack last read from: its footer, where each body is, and the one row group held."""

    path: str
    file: pq.ParquetFile
    group_of: dict[str, int]
    group: int = -1
    bodies: dict[str, bytes] = field(default_factory=lambda: {})


class StoreRaw:
    def __init__(self, files: Files, scratch: Path | None = None, public: Files | None = None) -> None:
        self._files = files
        self._public = public
        self._scratch = scratch or Path(tempfile.mkdtemp(prefix="minetl-scratch-"))
        self._open: _OpenPack | None = None

    def _waiting(self, source: str, sha256: str, ext: str) -> Path:
        return self._scratch / source / f"{sha256}.{ext}"

    async def put(self, source: str, body: bytes, ext: str) -> str:
        """Keep a body in scratch under its hash until its snapshot is committed. Idempotent."""
        digest = sha256_hex(body)
        path = self._waiting(source, digest, ext)
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.tmp")
            tmp.write_bytes(body)
            tmp.replace(path)
        return digest

    async def commit(self, snapshot: Snapshot) -> Snapshot:
        """Store the snapshot's new bodies, then the snapshot; return it with each unit's place filled in.

        The snapshot file is written last: a crash before it leaves the previous snapshot current and at most packs
        nobody names yet, which the same commit finds and keeps.
        """
        source = snapshot.source
        held = await self._held(source, snapshot.parent)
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
                    await self._files.write(path, self._waiting(source, unit.sha256, unit.ext).read_bytes())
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
                await self._files.write(path, data)
        done = replace(snapshot, units=tuple(replace(u, pack=held[u.sha256]) for u in snapshot.units))
        await self._files.write(
            snapshot_path(source, snapshot.snapshot_id),
            (json.dumps(done.to_json(), indent=1, sort_keys=True) + "\n").encode(),
        )
        await self.discard(source)
        return done

    def _pack_bytes(self, source: str, snapshot_id: str, units: list[UnitRecord]) -> bytes:
        table = pa.table(
            {
                "unit_id": [u.unit_id for u in units],
                "sha256": [u.sha256 for u in units],
                "ext": [u.ext for u in units],
                "body": [self._waiting(source, u.sha256, u.ext).read_bytes() for u in units],
            },
            schema=PACK_SCHEMA,
        )
        meta = {"minetl.source": source, "minetl.snapshot": snapshot_id}
        return parquet_bytes(table, meta, row_group_size=PACK_ROW_GROUP)

    async def discard(self, source: str) -> None:
        """Drop the bodies waiting in scratch for a source (they are stored, or were not needed)."""
        shutil.rmtree(self._scratch / source, ignore_errors=True)

    async def _held(self, source: str, parent: str | None) -> dict[str, str | None]:
        """Body hash -> where the parent snapshot keeps it (a pack's stem, or None for a file of its own)."""
        if parent is None:
            return {}
        before = Snapshot.from_json(json.loads(await self._files.read(snapshot_path(source, parent))))
        return {u.sha256: u.pack for u in before.stored}

    async def _holding(self, path: str) -> Files:
        """The store to read a raw file from: this one, or the public dataset once it was cleared here."""
        if await self._files.exists(path):
            return self._files
        if self._public is None:
            self._public = FsFiles(f"hf://datasets/{SOURCE_REPO}")
        return self._public

    async def open(self, source: str, unit: UnitRecord) -> bytes:
        if unit.pack is None:
            path = raw_path(source, unit.sha256, unit.ext)
            body = await (await self._holding(path)).read(path)
        else:
            body = await self._packed(source, unit.pack, unit.sha256)
        if sha256_hex(body) != unit.sha256:
            raise ValueError(f"{unit.unit_id}: the stored body does not have the hash its snapshot records")
        return body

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
            opened.bodies = dict(zip(digests, cast("list[bytes]", table["body"].to_pylist()), strict=True))
            opened.group = group
        return opened.bodies[sha256]

    async def snapshot(self, source: str, *, complete: bool = True) -> Snapshot | None:
        """The latest snapshot of a source, its whole memory: the one no other snapshot names as its parent. With
        `complete`, a sample (a pin) is passed over for the latest whole fetch before it."""
        found: dict[str, Snapshot] = {}
        for path in await self._files.list(snapshot_prefix(source)):
            s = Snapshot.from_json(json.loads(await self._files.read(path)))
            found[s.snapshot_id] = s
        parents = {s.parent for s in found.values()}
        tips = [s for s in found.values() if s.snapshot_id not in parents]
        latest = max(tips, key=lambda s: (s.fetched_at, s.snapshot_id)) if tips else None
        while complete and latest is not None and not latest.is_complete:
            latest = found.get(latest.parent or "")
        return latest
