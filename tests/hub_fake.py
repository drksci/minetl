"""An in-memory stand-in for the parts of `huggingface_hub.HfApi` that publish.py and job.py call.

It behaves like the Hub where the tests depend on it: a commit names its parent and is refused when
the branch head has moved (the Hub answers HTTP 412), files carry git blob ids, tags and branches point
at commits. No network.
"""
from __future__ import annotations

import dataclasses
import hashlib
import pathlib
import types


def blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class StaleParent(Exception):
    """What the Hub's HTTP 412 becomes here."""


class EntryNotFoundError(Exception):
    pass


@dataclasses.dataclass
class Add:
    path_in_repo: str
    path_or_fileobj: object

    def bytes(self) -> bytes:
        v = self.path_or_fileobj
        return v if isinstance(v, bytes) else pathlib.Path(v).read_bytes()


@dataclasses.dataclass
class Delete:
    path_in_repo: str


class Repo:
    def __init__(self, private: bool):
        self.private = private
        self.commits: dict[str, dict[str, bytes]] = {}
        self.branches: dict[str, str] = {}
        self.tags: dict[str, str] = {}
        root = self._new({}, "init")
        self.branches["main"] = root

    def _new(self, files: dict[str, bytes], salt: str) -> str:
        oid = hashlib.sha1(f"{len(self.commits)}{salt}".encode()).hexdigest()
        self.commits[oid] = dict(files)
        return oid

    def resolve(self, rev: str | None) -> str:
        rev = rev or "main"
        return self.branches.get(rev) or self.tags.get(rev) or rev


class FakeHub:
    def __init__(self):
        self.repos: dict[str, Repo] = {}
        self.bucket: dict[str, bytes] = {}
        self.calls: list[tuple] = []
        self.before_commit = None  # a hook a test can use to move a branch under the publisher

    # repositories
    def create_repo(self, repo_id, *, repo_type=None, private=None, exist_ok=False):
        self.calls.append(("create_repo", repo_id, private))
        if repo_id not in self.repos:
            self.repos[repo_id] = Repo(bool(private))
        elif not exist_ok:
            raise FileExistsError(repo_id)

    def update_repo_settings(self, repo_id, *, private=None, repo_type=None):
        self.repos[repo_id].private = bool(private)

    def dataset_info(self, repo_id, revision=None):
        r = self.repos[repo_id]
        return types.SimpleNamespace(sha=r.resolve(revision), private=r.private)

    def list_repo_tree(self, repo_id, *, recursive=False, revision=None, repo_type=None):
        r = self.repos[repo_id]
        for path, data in sorted(r.commits[r.resolve(revision)].items()):
            yield types.SimpleNamespace(path=path, blob_id=blob_id(data), lfs=None, size=len(data))

    def list_repo_refs(self, repo_id, *, repo_type=None):
        r = self.repos[repo_id]
        return types.SimpleNamespace(branches=[types.SimpleNamespace(name=n, target_commit=c) for n, c in r.branches.items()],
                                     tags=[types.SimpleNamespace(name=n, target_commit=c) for n, c in r.tags.items()])

    def create_branch(self, repo_id, *, branch, revision=None, repo_type=None, exist_ok=False):
        r = self.repos[repo_id]
        if branch in r.branches and not exist_ok:
            raise FileExistsError(branch)
        r.branches.setdefault(branch, r.resolve(revision))

    def create_tag(self, repo_id, *, tag, revision=None, repo_type=None, exist_ok=False):
        r = self.repos[repo_id]
        if tag in r.tags and not exist_ok:
            raise FileExistsError(tag)
        r.tags.setdefault(tag, r.resolve(revision))

    def create_commit(self, repo_id, operations, *, commit_message, repo_type=None, revision=None, parent_commit=None):
        if self.before_commit:
            self.before_commit(self, repo_id)
        r = self.repos[repo_id]
        branch = revision or "main"
        if parent_commit is not None and r.branches[branch] != parent_commit:
            raise StaleParent(f"412: {repo_id}@{branch} is at {r.branches[branch][:8]}, not {parent_commit[:8]}")
        files = dict(r.commits[r.branches[branch]])
        for op in operations:
            if isinstance(op, Add):
                files[op.path_in_repo] = op.bytes()
            else:
                files.pop(op.path_in_repo)
        oid = r._new(files, commit_message)
        r.branches[branch] = oid
        self.calls.append(("create_commit", repo_id, branch, len(operations)))
        return types.SimpleNamespace(oid=oid)

    def commits(self, repo_id: str) -> int:
        return sum(1 for c in self.calls if c[0] == "create_commit" and c[1] == repo_id)

    def files(self, repo_id: str, rev: str = "main") -> dict[str, bytes]:
        r = self.repos[repo_id]
        return r.commits[r.resolve(rev)]

    # downloads
    def hf_hub_download(self, repo_id, filename, *, repo_type=None, revision=None, local_dir=None):
        r = self.repos[repo_id]
        files = r.commits[r.resolve(revision)]
        if filename not in files:
            raise EntryNotFoundError(filename)
        out = pathlib.Path(local_dir) / filename
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(files[filename])
        return str(out)

    def snapshot_download(self, repo_id, *, repo_type=None, revision=None, local_dir=None, allow_patterns=None):
        r = self.repos[repo_id]
        for path, data in r.commits[r.resolve(revision)].items():
            if allow_patterns is None or path in allow_patterns:
                out = pathlib.Path(local_dir) / path
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)
        return local_dir

    # the work bucket
    def create_bucket(self, bucket_id, *, private=None, exist_ok=False):
        self.calls.append(("create_bucket", bucket_id, private))

    def batch_bucket_files(self, bucket_id, *, add=None, delete=None):
        for src, dest in add or []:
            self.bucket[dest] = src if isinstance(src, bytes) else pathlib.Path(src).read_bytes()

    def download_bucket_files(self, bucket_id, files, *, raise_on_missing_files=False):
        for remote, local in files:
            if remote not in self.bucket:
                if raise_on_missing_files:
                    raise EntryNotFoundError(remote)
                continue
            pathlib.Path(local).write_bytes(self.bucket[remote])
