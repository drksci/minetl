from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Protocol

from minetl.core.ids import Urn
from minetl.core.remote import Refs, RemoteFile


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


class Repository(Protocol):
    """One versioned repository (a Hub dataset): the commit-level operations an edition needs.

    Contract: `commit` writes the additions and deletions as one commit on `revision` only if that branch
    still points at `parent`, and returns the new commit; otherwise it raises `StoreConflictError` and
    writes nothing. `tag` is idempotent for the same commit. Invariants: a read names a revision, so a
    reader never sees a half-written edition. Adapter: `services.hf.HfRepo`; tests use the Hub fake.
    """

    repo_id: str

    def head(self, revision: str = "main") -> str | None: ...

    def refs(self) -> Refs: ...

    def tree(self, revision: str) -> dict[str, RemoteFile]: ...

    def read(self, path: str, revision: str) -> bytes | None: ...

    def create_branch(self, name: str, at: str) -> None: ...

    def commit(
        self, *, add: Mapping[str, bytes], delete: Sequence[str], message: str, parent: str, revision: str = "main"
    ) -> str: ...

    def tag(self, name: str, at: str) -> None: ...
