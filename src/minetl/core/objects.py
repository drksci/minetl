"""The object store port: a bucket of named byte strings (PLATFORM 3.8).

Holds what is not a versioned dataset: originals and renditions by SHA-256, staged inputs, requests, ledgers, leases.
Adapters: a local directory (`publish/stores.py`) and a Hub bucket (`services/hf.py`). Paths are built by
`core/paths.py` and `publish/layout.py`, never by a caller.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol


class ObjectStore(Protocol):
    """`get` returns the bytes or None; `put` stores them and, unless `overwrite`, leaves an existing file with the
    same bytes alone and raises `StoreConflictError` for different bytes (conflicts are errors, never merges);
    `list` yields the paths under a prefix, sorted."""

    def get(self, path: str) -> bytes | None: ...

    def put(self, path: str, data: bytes, *, overwrite: bool = False) -> None: ...

    def exists(self, path: str) -> bool: ...

    def list(self, prefix: str = "") -> Iterator[str]: ...
