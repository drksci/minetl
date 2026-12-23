"""`Publisher`: one remote dataset a run publishes to, changed only by commits that name their parent.

Reads are of the commit `head` last returned or `commit` last made. Adapters: `store.publisher.FilePublisher` (a
folder) and `runner.hub.HubPublisher` (the Hub).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import BinaryIO, Protocol

from minetl.core.errors import StoreConflictError
from minetl.core.remote import RemoteFile


class Stale(StoreConflictError):
    """The parent a commit named is no longer the head: nothing was written. Read the head again and re-plan."""


class Publisher(Protocol):
    repo_id: str  # the dataset's name, as its card gives it

    def ensure(self) -> None:
        """Create the dataset if it is absent."""
        ...

    def head(self) -> str | None:
        """The newest commit, or None when there is no dataset or no commit."""
        ...

    def tree(self) -> Mapping[str, RemoteFile]: ...

    def read(self, path: str) -> bytes:
        """Raises `FileNotFoundError` when the path is not there."""
        ...

    def open(self, path: str) -> BinaryIO:
        """For reading by range: only what the reader asks for is fetched."""
        ...

    def fetch(self, path: str, folder: Path) -> Path:
        """A copy of a file under `folder`, never held in memory."""
        ...

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str:
        """All of it or nothing. Raises `Stale` if `parent` is not the head."""
        ...
