"""`FilePublisher`: a dataset as a folder on this machine, for rehearsals and tests.

`HEAD` names the commit and lists its files; their bytes are in `objects/`, each under its SHA-256. A commit writes
the new objects by temporary name and rename, then replaces `HEAD`, so a reader sees all of a commit or none of it,
however it ends. A file is cloned where the file system allows and copied otherwise, never hard-linked: writing to
the file it came from, or to a fetched copy, changes nothing here.
"""

from __future__ import annotations

import ctypes
import fcntl
import hashlib
import json
import os
import shutil
import sys
import uuid
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, BinaryIO, cast

from minetl.core.remote import RemoteFile
from minetl.store.ports import Stale

_FICLONE = 0x40049409  # linux/fs.h


def _reflink(source: Path, target: Path) -> bool:
    """Clone a file if the file system can; False, with no `target`, if it cannot."""
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.clonefile(os.fsencode(source), os.fsencode(target), 0) == 0
    if sys.platform == "linux":
        try:
            with source.open("rb") as src, target.open("xb") as dst:
                fcntl.ioctl(dst.fileno(), _FICLONE, src.fileno())
            return True
        except OSError:
            target.unlink(missing_ok=True)
    return False


def clone(source: Path, target: Path, before_copy: Callable[[int], None] = lambda _: None) -> bool:
    """`target`, which must not exist, gets the bytes of `source` without sharing later writes with it: True when
    cloned, which takes no disk. Otherwise `before_copy` is told the size, may refuse by raising, and it is copied."""
    if _reflink(source, target):
        return True
    before_copy(source.stat().st_size)
    shutil.copyfile(source, target)
    return False


class FilePublisher:
    def __init__(
        self, folder: Path, repo_id: str | None = None, *, before_copy: Callable[[int], None] = lambda _: None
    ) -> None:
        """`before_copy` is told the size of each file a commit cannot clone, and refuses by raising."""
        self.folder = folder
        self.repo_id = repo_id or folder.name
        self._before_copy = before_copy

    def ensure(self) -> None:
        (self.folder / "objects").mkdir(parents=True, exist_ok=True)

    def _record(self) -> tuple[str | None, dict[str, dict[str, Any]]]:
        try:
            record = json.loads((self.folder / "HEAD").read_bytes())
        except FileNotFoundError:
            return None, {}
        return cast("str", record["commit"]), cast("dict[str, dict[str, Any]]", record["files"])

    def head(self) -> str | None:
        return self._record()[0]

    def tree(self) -> dict[str, RemoteFile]:
        return {path: RemoteFile(path, f["size"], f["blob_id"], f["sha256"]) for path, f in self._record()[1].items()}

    def _object(self, path: str) -> Path:
        found = self._record()[1].get(path)
        if found is None:
            raise FileNotFoundError(f"{self.repo_id}: no {path}")
        return self.folder / "objects" / found["sha256"]

    def read(self, path: str) -> bytes:
        return self._object(path).read_bytes()

    def open(self, path: str) -> BinaryIO:
        return self._object(path).open("rb")

    def fetch(self, path: str, folder: Path) -> Path:
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        clone(self._object(path), target)
        return target

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str:
        for path in (*add, *delete):
            if path.startswith("/") or ".." in path.split("/"):
                raise ValueError(f"{path!r} is not a path in a dataset")
        self.ensure()
        with (self.folder / ".lock").open("w") as lock:  # one commit at a time, so the parent stays the head
            fcntl.flock(lock, fcntl.LOCK_EX)
            head, files = self._record()
            if parent != head:
                raise Stale(f"{self.repo_id} is at {str(head)[:12]}, not {str(parent)[:12]}; nothing was written")
            for path in delete:
                files.pop(path, None)
            for path, source in add.items():
                files[path] = self._keep(source)
            commit = hashlib.sha1(json.dumps([parent, message, files], sort_keys=True).encode()).hexdigest()
            self._replace("HEAD", json.dumps({"commit": commit, "files": files}, sort_keys=True).encode())
            kept = {f["sha256"] for f in files.values()}
            for held in (self.folder / "objects").iterdir():  # also what a killed commit left
                if held.name not in kept:
                    held.unlink()
        return commit

    def _keep(self, source: Path) -> dict[str, Any]:
        """Store a file under its hash; return what the tree lists of it, measured from the stored bytes."""
        tmp = self.folder / "objects" / f".tmp-{uuid.uuid4().hex}"
        clone(source, tmp, self._before_copy)
        size = tmp.stat().st_size
        with tmp.open("rb") as f:
            sha256 = hashlib.file_digest(f, "sha256").hexdigest()
        with tmp.open("rb") as f:
            blob_id = hashlib.file_digest(f, lambda: hashlib.sha1(b"blob %d\0" % size)).hexdigest()
        tmp.replace(self.folder / "objects" / sha256)
        return {"size": size, "sha256": sha256, "blob_id": blob_id}

    def _replace(self, name: str, data: bytes) -> None:
        tmp = self.folder / f".tmp-{uuid.uuid4().hex}"
        tmp.write_bytes(data)
        tmp.replace(self.folder / name)
