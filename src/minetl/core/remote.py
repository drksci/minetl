"""What any versioned remote repository tells us about its files, and how to compare it with local bytes."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import NamedTuple


class RemoteFile(NamedTuple):
    """A file as a remote lists it: git blob id always, LFS SHA-256 for large files."""

    path: str
    size: int
    blob_id: str | None
    lfs_sha256: str | None


class Refs(NamedTuple):
    branches: dict[str, str]  # name -> commit
    tags: dict[str, str]


def git_blob_id(data: bytes | Path) -> str:
    """Git's id of a blob holding these bytes, or this file's, which is read in pieces."""
    size = data.stat().st_size if isinstance(data, Path) else len(data)
    blob = hashlib.sha1(b"blob %d\0" % size)
    if isinstance(data, Path):
        with data.open("rb") as file:
            hashlib.file_digest(file, lambda: blob)
    else:
        blob.update(data)
    return blob.hexdigest()


def same_content(remote: RemoteFile | None, data: bytes) -> bool:
    """Whether the remote already holds exactly these bytes at this path (LFS files compare by SHA-256)."""
    if remote is None:
        return False
    if remote.lfs_sha256:
        return remote.lfs_sha256 == hashlib.sha256(data).hexdigest()
    return remote.blob_id == git_blob_id(data)
