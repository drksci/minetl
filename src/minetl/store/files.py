"""The `Files` port and its fsspec implementation.

A store is a root URL (`file:///…` in S1, `hf://datasets/…` from S2) and store-relative POSIX paths. Every method is
async; fsspec's blocking calls run in a thread. A write is whole or absent: the bytes go to a temporary name beside
the target and are renamed.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Sequence
from typing import Any, Protocol, cast

import fsspec


class Files(Protocol):
    async def exists(self, path: str) -> bool: ...

    async def read(self, path: str) -> bytes: ...

    async def read_range(self, path: str, start: int, end: int) -> bytes: ...

    async def write(self, path: str, data: bytes) -> None: ...

    async def list(self, prefix: str) -> Sequence[str]: ...

    async def delete(self, path: str) -> None: ...

    def local_path(self, path: str) -> str | None:
        """The path on this machine when the store is a local folder, else None (a reader then uses `read`)."""
        ...


class FsFiles:
    """`Files` over any fsspec filesystem."""

    def __init__(self, url: str) -> None:
        fs, root = cast("tuple[Any, str]", fsspec.core.url_to_fs(url))
        self._fs: Any = fs
        self._root = str(root).rstrip("/")
        self._local = url.startswith("file://") or "://" not in url

    def _at(self, path: str) -> str:
        if path.startswith("/") or ".." in path.split("/"):
            raise ValueError(f"{path!r} is not a store-relative path")
        return f"{self._root}/{path}"

    def local_path(self, path: str) -> str | None:
        return self._at(path) if self._local else None

    async def exists(self, path: str) -> bool:
        return bool(await asyncio.to_thread(self._fs.exists, self._at(path)))

    async def read(self, path: str) -> bytes:
        return bytes(await asyncio.to_thread(self._fs.cat_file, self._at(path)))

    async def read_range(self, path: str, start: int, end: int) -> bytes:
        return bytes(await asyncio.to_thread(self._fs.cat_file, self._at(path), start, end))

    async def write(self, path: str, data: bytes) -> None:
        await asyncio.to_thread(self._write, self._at(path), data)

    def _write(self, target: str, data: bytes) -> None:
        folder = target.rsplit("/", 1)[0]
        self._fs.makedirs(folder, exist_ok=True)
        tmp = f"{folder}/.tmp-{uuid.uuid4().hex}"
        try:
            with self._fs.open(tmp, "wb") as f:
                f.write(data)
            self._fs.mv(tmp, target)
        except BaseException:
            if self._fs.exists(tmp):
                self._fs.rm_file(tmp)
            raise

    async def list(self, prefix: str) -> Sequence[str]:
        return await asyncio.to_thread(self._list, prefix)

    def _list(self, prefix: str) -> list[str]:
        base = self._at(prefix.rstrip("/")) if prefix else self._root
        if not self._fs.exists(base):
            return []
        found = self._fs.find(base)
        cut = len(self._root) + 1
        return sorted(str(p)[cut:] for p in found if "/.tmp-" not in str(p))

    async def delete(self, path: str) -> None:
        await asyncio.to_thread(self._fs.rm_file, self._at(path))
