"""`Raw` over a `Files` store, laid out by `contracts.paths`.

While a source is fetched its bodies wait in local scratch, so nothing fetched is lost and nothing half-fetched is in
the store. `commit` moves them into the store and then writes the snapshot: small bodies together in one Parquet pack
per snapshot (a repository of one file per page would pass a hundred thousand files within weeks), a large body on its
own under its hash. A body an earlier snapshot already holds is not stored again; its unit points at that pack.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import raw_pack_path, raw_path, sha256_hex, snapshot_path, snapshot_prefix
from minetl.contracts.sizes import TARGET_UNIT_BYTES
from minetl.core.arrow import parquet_bytes
from minetl.landing.ports import Snapshot, UnitRecord
from minetl.store.files import Files

PACK_SCHEMA = pa.schema(
    [("unit_id", pa.string()), ("sha256", pa.string()), ("ext", pa.string()), ("body", pa.binary())]
)
PACK_ROW_GROUP = 8  # a few bodies a group, so one body is read without the whole pack


class StoreRaw:
    def __init__(self, files: Files, scratch: Path | None = None) -> None:
        self._files = files
        self._scratch = scratch or Path(tempfile.mkdtemp(prefix="minetl-scratch-"))
        self._pack: tuple[str, dict[str, bytes]] | None = None  # the last pack read, by path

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

        The snapshot file is written last: a crash before it leaves the
        previous snapshot current and at most a pack nobody names, which the same run writes again identically.
        """
        source = snapshot.source
        path = snapshot_path(source, snapshot.snapshot_id)
        held = await self._held(source, snapshot.parent)
        units: list[UnitRecord] = []
        packed: dict[str, list[object]] = {name: [] for name in PACK_SCHEMA.names}
        seen: set[str] = set()
        for unit in snapshot.units:
            if unit.sha256 in held:
                units.append(replace(unit, pack=held[unit.sha256]))
                continue
            small = unit.byte_count < TARGET_UNIT_BYTES
            units.append(replace(unit, pack=snapshot.snapshot_id if small else None))
            if unit.sha256 in seen:
                continue
            seen.add(unit.sha256)
            body = self._waiting(source, unit.sha256, unit.ext).read_bytes()
            if small:
                for name, value in zip(PACK_SCHEMA.names, (unit.unit_id, unit.sha256, unit.ext, body), strict=True):
                    packed[name].append(value)
            elif not await self._files.exists(raw_path(source, unit.sha256, unit.ext)):
                await self._files.write(raw_path(source, unit.sha256, unit.ext), body)
        if packed["sha256"]:
            table = pa.table(packed, schema=PACK_SCHEMA)
            meta = {"minetl.source": source, "minetl.snapshot": snapshot.snapshot_id}
            await self._files.write(
                raw_pack_path(source, snapshot.snapshot_id), parquet_bytes(table, meta, row_group_size=PACK_ROW_GROUP)
            )
        done = replace(snapshot, units=tuple(units))
        await self._files.write(path, (json.dumps(done.to_json(), indent=1, sort_keys=True) + "\n").encode())
        await self.discard(source)
        return done

    async def discard(self, source: str) -> None:
        """Drop the bodies waiting in scratch for a source (they are stored, or were not needed)."""
        shutil.rmtree(self._scratch / source, ignore_errors=True)

    async def _held(self, source: str, parent: str | None) -> dict[str, str | None]:
        """Body hash -> where the parent snapshot keeps it (a pack's snapshot id, or None for a file of its own)."""
        if parent is None:
            return {}
        before = Snapshot.from_json(json.loads(await self._files.read(snapshot_path(source, parent))))
        return {u.sha256: u.pack for u in before.stored}

    async def open(self, source: str, unit: UnitRecord) -> bytes:
        if unit.pack is None:
            body = await self._files.read(raw_path(source, unit.sha256, unit.ext))
        else:
            path = raw_pack_path(source, unit.pack)
            if self._pack is None or self._pack[0] != path:
                table = pq.read_table(io.BytesIO(await self._files.read(path)), columns=["sha256", "body"])
                self._pack = (path, dict(zip(table["sha256"].to_pylist(), table["body"].to_pylist(), strict=True)))
            body = self._pack[1][unit.sha256]
        if sha256_hex(body) != unit.sha256:
            raise ValueError(f"{unit.unit_id}: the stored body does not have the hash its snapshot records")
        return body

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
