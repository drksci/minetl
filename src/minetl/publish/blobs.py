"""Content-addressed public files (dossier figures, plan sheets) pushed to the blob store, once each.

The store is its own Hub dataset (`blobs` in catalog/minetl/publish.yaml), outside every edition, so no edition publish
can drop a file a consumer cites. A file is addressed by its sha256 alone (`layout.blob_path`); a push adds only what
the store lacks, in one commit, and never deletes. `verify` asks the data service for each file (HEAD), so a consumer
is never given an address that does not resolve.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, Protocol

from minetl.core.errors import MinetlError
from minetl.publish.layout import blob_path


@dataclass(frozen=True)
class Blob:
    sha256: str
    ext: str
    read: Callable[[], bytes]


class HubBlobs(Protocol):
    def list_paths(self, repo: str) -> set[str]: ...
    def add(self, repo: str, files: dict[str, bytes], message: str) -> None: ...


class HubResults(HubBlobs, Protocol):
    """What request outputs need beyond a blob push: list under a prefix and read one file."""

    def list_under(self, repo: str, prefix: str) -> set[str]: ...
    def read(self, repo: str, path: str) -> bytes: ...


@dataclass(frozen=True)
class Pushed:
    wanted: int
    added: int


def push(hub: HubBlobs, repo: str, blobs: Iterable[Blob], message: str) -> Pushed:
    wanted = {blob_path(b.sha256, b.ext): b for b in blobs}
    have = hub.list_paths(repo)
    new = {path: b.read() for path, b in sorted(wanted.items()) if path not in have}
    if new:
        hub.add(repo, new, message)
    return Pushed(wanted=len(wanted), added=len(new))


def verify(head: Callable[[str], int], base: str, blobs: Iterable[Blob]) -> list[str]:
    """The names that do not resolve through the data service (`base` + `<sha256>.<ext>`); empty when all do."""
    bad = [f"{b.sha256}.{b.ext}" for b in blobs if head(f"{base}{b.sha256}.{b.ext}") != 200]
    return sorted(bad)


class HfBlobs:
    """`HubBlobs` over huggingface_hub: a public dataset repository, created on first use."""

    def __init__(self, token: str | None) -> None:
        from huggingface_hub import HfApi

        self._api: Any = HfApi(token=token)

    def list_paths(self, repo: str) -> set[str]:
        self._api.create_repo(repo, repo_type="dataset", private=False, exist_ok=True)
        return {str(p) for p in self._api.list_repo_files(repo, repo_type="dataset") if str(p).startswith("blobs/")}

    def list_under(self, repo: str, prefix: str) -> set[str]:
        self._api.create_repo(repo, repo_type="dataset", private=False, exist_ok=True)
        return {str(p) for p in self._api.list_repo_files(repo, repo_type="dataset") if str(p).startswith(prefix)}

    def read(self, repo: str, path: str) -> bytes:
        from pathlib import Path

        return Path(self._api.hf_hub_download(repo, path, repo_type="dataset", revision="main")).read_bytes()

    def add(self, repo: str, files: dict[str, bytes], message: str) -> None:
        from huggingface_hub import CommitOperationAdd

        ops = [CommitOperationAdd(path_in_repo=p, path_or_fileobj=data) for p, data in files.items()]
        self._api.create_commit(repo, repo_type="dataset", operations=ops, commit_message=message)


def require(bad: list[str]) -> None:
    if bad:
        raise MinetlError(f"{len(bad)} blob(s) do not resolve through the data service, first {bad[0]}")
