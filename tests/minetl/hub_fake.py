"""An in-memory stand-in for the parts of `huggingface_hub.HfApi` that `minetl.services.hf.HfRepo` calls.

Ported from AMA's `claude/hf-store` (295ee70). It behaves like the Hub where the tests depend on it: a commit
names its parent and is refused with a real `HfHubHTTPError` of status 412 when the branch head has moved,
files carry git blob ids, tags and branches point at commits. No network.
"""

from __future__ import annotations

import dataclasses
import hashlib
import io
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
from huggingface_hub.errors import EntryNotFoundError, HfHubHTTPError, RevisionNotFoundError


def blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _error(cls: type[HfHubHTTPError], status: int, message: str) -> HfHubHTTPError:
    response = httpx2.Response(status, request=httpx2.Request("POST", "https://huggingface.co/api/fake"))
    return cls(message, response=response)


@dataclasses.dataclass
class Add:
    path_in_repo: str
    path_or_fileobj: bytes


@dataclasses.dataclass
class Delete:
    path_in_repo: str


class Repo:
    def __init__(self, private: bool) -> None:
        self.private = private
        self.commits: dict[str, dict[str, bytes]] = {}
        self.branches: dict[str, str] = {}
        self.tags: dict[str, str] = {}
        self.branches["main"] = self.new({}, "init")

    def new(self, files: dict[str, bytes], salt: str) -> str:
        oid = hashlib.sha1(f"{len(self.commits)}{salt}".encode()).hexdigest()
        self.commits[oid] = dict(files)
        return oid

    def resolve(self, rev: str | None) -> str:
        rev = rev or "main"
        found = self.branches.get(rev) or self.tags.get(rev) or (rev if rev in self.commits else None)
        if found is None:
            raise _error(RevisionNotFoundError, 404, f"revision {rev} not found")
        return found


class FakeHub:
    def __init__(self) -> None:
        self.repos: dict[str, Repo] = {}
        self.calls: list[tuple[Any, ...]] = []
        # A hook a test can use to move a branch under the publisher: called as before_commit(hub, repo_id).
        self.before_commit: Callable[[FakeHub, str], None] | None = None

    # repositories
    def create_repo(
        self, repo_id: str, *, repo_type: str | None = None, private: bool | None = None, exist_ok: bool = False
    ) -> None:
        self.calls.append(("create_repo", repo_id, private))
        if repo_id not in self.repos:
            self.repos[repo_id] = Repo(bool(private))
        elif not exist_ok:
            raise FileExistsError(repo_id)

    def dataset_info(self, repo_id: str, *, revision: str | None = None) -> Any:
        repo = self.repos[repo_id]
        return types.SimpleNamespace(sha=repo.resolve(revision), private=repo.private)

    def list_repo_tree(
        self, repo_id: str, *, recursive: bool = False, revision: str | None = None, repo_type: str | None = None
    ) -> Any:
        repo = self.repos[repo_id]
        for path, data in sorted(repo.commits[repo.resolve(revision)].items()):
            yield types.SimpleNamespace(path=path, blob_id=blob_id(data), lfs=None, size=len(data))

    def list_repo_refs(self, repo_id: str, *, repo_type: str | None = None) -> Any:
        repo = self.repos[repo_id]
        return types.SimpleNamespace(
            branches=[types.SimpleNamespace(name=n, target_commit=c) for n, c in repo.branches.items()],
            tags=[types.SimpleNamespace(name=n, target_commit=c) for n, c in repo.tags.items()],
        )

    def create_branch(
        self,
        repo_id: str,
        *,
        branch: str,
        revision: str | None = None,
        repo_type: str | None = None,
        exist_ok: bool = False,
    ) -> None:
        repo = self.repos[repo_id]
        if branch in repo.branches and not exist_ok:
            raise FileExistsError(branch)
        repo.branches.setdefault(branch, repo.resolve(revision))

    def create_tag(
        self,
        repo_id: str,
        *,
        tag: str,
        revision: str | None = None,
        repo_type: str | None = None,
        exist_ok: bool = False,
    ) -> None:
        repo = self.repos[repo_id]
        if tag in repo.tags and not exist_ok:
            raise FileExistsError(tag)
        repo.tags.setdefault(tag, repo.resolve(revision))

    def create_commit(
        self,
        repo_id: str,
        operations: list[Any],
        *,
        commit_message: str,
        repo_type: str | None = None,
        revision: str | None = None,
        parent_commit: str | None = None,
    ) -> Any:
        if self.before_commit:
            self.before_commit(self, repo_id)
        repo = self.repos[repo_id]
        branch = revision or "main"
        if parent_commit is not None and repo.branches[branch] != parent_commit:
            raise _error(HfHubHTTPError, 412, f"412: {repo_id}@{branch} is not at {parent_commit[:8]}")
        files = dict(repo.commits[repo.branches[branch]])
        for op in operations:
            if isinstance(op, Add):
                files[op.path_in_repo] = op.path_or_fileobj
            else:
                files.pop(op.path_in_repo)
        oid = repo.new(files, commit_message)
        repo.branches[branch] = oid
        self.calls.append(("create_commit", repo_id, branch, len(operations)))
        return types.SimpleNamespace(oid=oid)

    def hf_hub_download(
        self,
        repo_id: str,
        filename: str,
        *,
        repo_type: str | None = None,
        revision: str | None = None,
        local_dir: str | None = None,
    ) -> str:
        repo = self.repos[repo_id]
        files = repo.commits[repo.resolve(revision)]
        if filename not in files:
            raise EntryNotFoundError(filename)
        out = Path(str(local_dir)) / filename
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(files[filename])
        return str(out)

    # helpers for tests
    def commit_count(self, repo_id: str) -> int:
        return sum(1 for c in self.calls if c[0] == "create_commit" and c[1] == repo_id)

    def files(self, repo_id: str, rev: str = "main") -> dict[str, bytes]:
        repo = self.repos[repo_id]
        return repo.commits[repo.resolve(rev)]


class Hub(FakeHub):
    """The shared fake, plus what publishing needs: paths as content, LFS hashes for Parquet, a record of order."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[list[str]] = []
        self.messages: list[str] = []
        self.fail_commit: int | None = None

    def repo_exists(self, repo_id: str, *, repo_type: str | None = None) -> bool:
        return repo_id in self.repos

    def list_repo_tree(self, repo_id: str, **kw: Any) -> Any:
        for f in super().list_repo_tree(repo_id, **kw):
            if f.path.endswith(".parquet"):
                data = self.repos[repo_id].commits[self.repos[repo_id].resolve(kw.get("revision"))][f.path]
                f.lfs = types.SimpleNamespace(sha256=hashlib.sha256(data).hexdigest())
                f.blob_id = "pointer"
            yield f

    def open(self, path: str, mode: str, *, block_size: int) -> io.BytesIO:
        """The `HfFileSystem` side of the Hub: `datasets/<owner>/<name>@<revision>/<path>`."""
        owner, rest = path.removeprefix("datasets/").split("/", 1)
        name, rest = rest.split("@", 1)
        revision, file = rest.split("/", 1)
        return io.BytesIO(self.files(f"{owner}/{name}", revision)[file])

    def create_commit(self, repo_id: str, operations: list[Any], **kw: Any) -> Any:
        if self.fail_commit == len(self.sent) + 1:
            self.fail_commit = None
            raise ConnectionError("cut")
        for op in operations:
            if isinstance(op, Add) and isinstance(op.path_or_fileobj, Path):
                op.path_or_fileobj = op.path_or_fileobj.read_bytes()
        made = super().create_commit(repo_id, operations, **kw)
        self.sent.append([op.path_in_repo for op in operations])
        self.messages.append(kw["commit_message"])
        return made
