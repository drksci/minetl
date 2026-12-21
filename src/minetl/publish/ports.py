from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol

from minetl.core.ids import Urn


class Store(Protocol):
    """Reads and writes bytes by URN; a URN is the only address (there is no second location scheme).

    Contract: `read` returns the bytes, `write` stores them and returns their SHA-256, `list` yields
    the URNs under a prefix, `hash` returns the SHA-256 or None when absent. Invariants:
    content-addressed; a writer owns its paths; one lease per edition. Errors: writing different bytes
    to an address that already holds some raises `StoreConflictError`; there is no merge. Versioning:
    the layout version is recorded in the edition manifest.
    """

    def read(self, urn: Urn) -> bytes: ...

    def write(self, urn: Urn, data: bytes) -> str: ...

    def list(self, prefix: Urn) -> Iterator[Urn]: ...

    def hash(self, urn: Urn) -> str | None: ...
