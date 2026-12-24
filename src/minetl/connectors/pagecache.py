"""A directory of pages already received, so an interrupted fetch resumes (PIPELINE 4.2).

A cache beside the component, not a target state. A page older than `max_age` is not used, and a page is
written whole (to a temporary name, then renamed) so a crash never leaves half of one.
"""

from __future__ import annotations

import shutil
import time
from collections.abc import Callable
from pathlib import Path

from minetl.connectors.ports import UNFINISHED_FOR_S


class DirPageCache:
    """Implements `connectors.ports.PageCache` on a local directory."""

    def __init__(self, root: Path, *, max_age: float = UNFINISHED_FOR_S, now: Callable[[], float] = time.time) -> None:
        self._root = root
        self._max_age = max_age
        self._now = now

    def get(self, key: str) -> bytes | None:
        path = self._root / key
        try:
            if self._now() - path.stat().st_mtime > self._max_age:
                return None
            return path.read_bytes()
        except FileNotFoundError:
            return None

    def put(self, key: str, body: bytes) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        tmp = self._root / f".{key}.tmp"
        tmp.write_bytes(body)
        tmp.replace(self._root / key)

    def clear(self) -> None:
        shutil.rmtree(self._root, ignore_errors=True)
