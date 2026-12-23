"""One Hugging Face dataset repository as a `publish.ports.Repository` (D94, D153).

The only module that imports `huggingface_hub`. A commit names its parent, so a branch that moved since
it was read makes the Hub answer 412, which becomes `StoreConflictError`: never retried blindly, never merged.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, BinaryIO, cast

from huggingface_hub import CommitOperationAdd, CommitOperationDelete, HfApi, HfFileSystem
from huggingface_hub.errors import (
    EntryNotFoundError,
    HfHubHTTPError,
    RepositoryNotFoundError,
    RevisionNotFoundError,
)
from huggingface_hub.utils import disable_progress_bars

from minetl.core.errors import StoreConflictError, TransientError
from minetl.core.remote import Refs, RemoteFile

MAIN = "main"


def _lfs_sha(lfs: Any) -> str | None:
    if lfs is None:
        return None
    value: object = (
        cast("dict[str, object]", lfs).get("sha256") if isinstance(lfs, dict) else getattr(lfs, "sha256", None)
    )
    return value if isinstance(value, str) else None


def client(token: str | None) -> Any:
    """An API client that uses this token and no other: without one it is anonymous, whatever this machine holds.
    No progress bars: a run's output is a log file, and one large upload would fill it with thousands of lines."""
    disable_progress_bars()
    return HfApi(token=token or False)


class HfRepo:
    """`api` is a `huggingface_hub.HfApi` or a test double with the same methods; no network is opened here."""

    def __init__(
        self,
        api: Any,
        repo_id: str,
        *,
        add_op: Callable[..., Any] = CommitOperationAdd,
        delete_op: Callable[..., Any] = CommitOperationDelete,
        filesystem: Any = None,
    ) -> None:
        self._api = api
        self._filesystem = filesystem
        self.repo_id = repo_id
        self._add, self._delete = add_op, delete_op

    # -- repository ---------------------------------------------------------------------------------

    def ensure(self, *, private: bool = False) -> None:
        """Create the repository if it is absent; leaves an existing one as it is."""
        self._api.create_repo(self.repo_id, repo_type="dataset", private=private, exist_ok=True)

    def exists(self) -> bool:
        return bool(self._api.repo_exists(self.repo_id, repo_type="dataset"))

    def head(self, revision: str = MAIN) -> str | None:
        """The commit a branch points at, or None when the branch does not exist."""
        try:
            return str(self._api.dataset_info(self.repo_id, revision=revision).sha)
        except RevisionNotFoundError:
            return None

    def last_change(self, path: str) -> str | None:
        """The newest commit on `main` that touched a folder's entries, in one listing; None when it is not there."""
        try:
            listing = self._api.list_repo_tree(self.repo_id, path, expand=True, repo_type="dataset")
            commits = [f.last_commit for f in listing if f.last_commit is not None]
        except (EntryNotFoundError, RepositoryNotFoundError):
            return None
        return str(max(commits, key=lambda c: c.date).oid) if commits else None

    def refs(self) -> Refs:
        found = self._api.list_repo_refs(self.repo_id, repo_type="dataset")
        return Refs(
            {b.name: b.target_commit for b in found.branches},
            {t.name: t.target_commit for t in found.tags},
        )

    def tree(self, revision: str) -> dict[str, RemoteFile]:
        listing = self._api.list_repo_tree(self.repo_id, recursive=True, revision=revision, repo_type="dataset")
        return {
            f.path: RemoteFile(f.path, int(f.size), f.blob_id, _lfs_sha(f.lfs))
            for f in listing
            if hasattr(f, "blob_id")
        }

    def open(self, path: str, revision: str) -> BinaryIO:
        """A file at a revision, read by range: only what the reader asks for is downloaded."""
        if self._filesystem is None:
            self._filesystem = HfFileSystem(token=self._api.token)
        file: object = self._filesystem.open(f"datasets/{self.repo_id}@{revision}/{path}", "rb", block_size=2**16)
        return cast("BinaryIO", file)

    def fetch(self, path: str, revision: str, folder: Path) -> Path:
        """Download a file into `folder`, without holding it in memory."""
        got = self._api.hf_hub_download(
            self.repo_id, path, repo_type="dataset", revision=revision, local_dir=str(folder)
        )
        return Path(got)

    def read(self, path: str, revision: str) -> bytes | None:
        """A file's bytes at a revision, or None when it is not there."""
        with tempfile.TemporaryDirectory() as tmp:
            try:
                return self.fetch(path, revision, Path(tmp)).read_bytes()
            except (EntryNotFoundError, RevisionNotFoundError):
                return None

    # -- writes -------------------------------------------------------------------------------------

    def create_branch(self, name: str, at: str) -> None:
        self._api.create_branch(self.repo_id, branch=name, revision=at, repo_type="dataset", exist_ok=False)

    def commit(
        self,
        *,
        add: Mapping[str, bytes | Path],  # a path is streamed from disk
        delete: Sequence[str],
        message: str,
        parent: str,
        revision: str = MAIN,
        description: str = "",  # what `message`, the summary line, leaves out
    ) -> str:
        """One commit, conditional on the branch still being at `parent`. Raises `StoreConflictError` if not."""
        operations = [self._add(path_in_repo=p, path_or_fileobj=add[p]) for p in sorted(add)]
        operations += [self._delete(path_in_repo=p) for p in sorted(delete)]
        try:
            info = self._api.create_commit(
                self.repo_id,
                operations,
                commit_message=message,
                repo_type="dataset",
                revision=revision,
                parent_commit=parent,
                **({"commit_description": description} if description else {}),
            )
        except HfHubHTTPError as exc:
            status = getattr(exc.response, "status_code", None)
            if status == 412:
                raise StoreConflictError(
                    f"{self.repo_id}@{revision} moved since it was read at {parent[:12]}; nothing was written"
                ) from exc
            if status is not None and (status >= 500 or status == 429):
                raise TransientError(f"{self.repo_id}: Hub answered {status} to a commit", status=status) from exc
            raise
        return str(info.oid)

    def tag(self, name: str, at: str) -> None:
        """Tag a commit. A tag that already points at `at` is left alone; one that points elsewhere is a conflict."""
        existing = self.refs().tags.get(name)
        if existing == at:
            return
        if existing is not None:
            raise StoreConflictError(f"{self.repo_id}: tag {name} already names {existing[:12]}, not {at[:12]}")
        self._api.create_tag(self.repo_id, tag=name, revision=at, repo_type="dataset", exist_ok=False)


class HfBucket:
    """One Hugging Face bucket as a `core.objects.ObjectStore`. `api` is a `huggingface_hub.HfApi` or a double."""

    def __init__(self, api: Any, bucket_id: str) -> None:
        self._api = api
        self.bucket_id = bucket_id

    def get(self, path: str) -> bytes | None:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "file"
            try:
                self._api.download_bucket_files(self.bucket_id, [(path, dest)], raise_on_missing_files=True)
            except EntryNotFoundError:
                return None
            except HfHubHTTPError as exc:
                raise _hub_error(self.bucket_id, "a download", exc) from exc
            return dest.read_bytes() if dest.is_file() else None

    def exists(self, path: str) -> bool:
        return any(True for _ in self._api.get_bucket_paths_info(self.bucket_id, [path]))

    def put(self, path: str, data: bytes, *, overwrite: bool = False) -> None:
        if not overwrite:
            held = self.get(path)
            if held == data:
                return
            if held is not None:
                raise StoreConflictError(f"{self.bucket_id}/{path} already holds different bytes")
        try:
            self._api.batch_bucket_files(self.bucket_id, add=[(data, path)])
        except HfHubHTTPError as exc:
            raise _hub_error(self.bucket_id, "an upload", exc) from exc

    def list(self, prefix: str = "") -> Iterator[str]:
        found = self._api.list_bucket_tree(self.bucket_id, prefix=prefix or None, recursive=True)
        yield from sorted(f.path for f in found if hasattr(f, "size"))


def _hub_error(bucket: str, what: str, exc: HfHubHTTPError) -> Exception:
    status = getattr(exc.response, "status_code", None)
    if status is not None and (status >= 500 or status == 429):
        return TransientError(f"{bucket}: Hub answered {status} to {what}")
    return exc


# -- the estate and the status thread --------------------------------------------------------------------------------

COLLECTION_TITLE = "minetl"
STATUS_THREAD_TITLE = "minetl status: one comment each time the outcome of a run changes"


def ensure_estate(api: Any, *, datasets: Mapping[str, str], ops_bucket: str, namespace: str) -> str:
    """Create what the estate needs if absent: the public dataset repositories, the private ops bucket and the
    collection holding the datasets. Idempotent; returns the collection's slug."""
    for repo_id in datasets.values():
        api.create_repo(repo_id, repo_type="dataset", private=False, exist_ok=True)
    api.create_bucket(ops_bucket, private=True, exist_ok=True)
    collection = api.create_collection(COLLECTION_TITLE, namespace=namespace, exists_ok=True)
    for repo_id in datasets.values():
        api.add_collection_item(collection.slug, repo_id, "dataset", exists_ok=True)
    return str(collection.slug)


def announce(api: Any, repo_id: str, *, previous: tuple[int, str] | None, outcome: str, line: str) -> tuple[int, bool]:
    """Post `line` to the repository's status thread when the outcome differs from the last one announced.
    `previous` is (thread number, last outcome) as kept in the ops bucket; returns (thread number, posted)."""
    number, last = (previous[0], previous[1]) if previous else (0, "")
    if number == 0:
        thread = api.create_discussion(repo_id, STATUS_THREAD_TITLE, repo_type="dataset", description=line)
        return int(thread.num), True
    if last == outcome:
        return number, False
    api.comment_discussion(repo_id, number, line, repo_type="dataset")
    return number, True
