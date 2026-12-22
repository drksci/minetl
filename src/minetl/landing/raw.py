"""`Raw` over a `Files` store, laid out by `contracts.paths`."""

from __future__ import annotations

import json

from minetl.contracts import raw_path, sha256_hex, snapshot_path, snapshot_prefix
from minetl.landing.ports import Snapshot
from minetl.store.files import Files


class StoreRaw:
    def __init__(self, files: Files) -> None:
        self._files = files

    async def has(self, source: str, sha256: str, ext: str) -> bool:
        return await self._files.exists(raw_path(source, sha256, ext))

    async def put(self, source: str, body: bytes, ext: str) -> str:
        """Store a body under its hash. Idempotent: a body already there is not written again."""
        digest = sha256_hex(body)
        path = raw_path(source, digest, ext)
        if not await self._files.exists(path):
            await self._files.write(path, body)
        return digest

    async def open(self, source: str, sha256: str, ext: str) -> bytes:
        body = await self._files.read(raw_path(source, sha256, ext))
        if sha256_hex(body) != sha256:
            raise ValueError(f"{raw_path(source, sha256, ext)} does not hold the bytes its name says")
        return body

    async def write(self, snapshot: Snapshot) -> None:
        """Record a snapshot. One with the same content already exists under the same id and is left as it is, so
        `fetched_at` stays the first time these bytes were seen."""
        path = snapshot_path(snapshot.source, snapshot.snapshot_id)
        if not await self._files.exists(path):
            data = json.dumps(snapshot.to_json(), indent=1, sort_keys=True) + "\n"
            await self._files.write(path, data.encode())

    async def snapshot(self, source: str) -> Snapshot | None:
        """The latest snapshot of a source: the source's whole memory."""
        found: list[Snapshot] = []
        for path in await self._files.list(snapshot_prefix(source)):
            found.append(Snapshot.from_json(json.loads(await self._files.read(path))))
        return max(found, key=lambda s: (s.fetched_at, s.snapshot_id)) if found else None
