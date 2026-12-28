"""`HubPublisher`: the `Publisher` port over `services.hf.HfRepo`, which is left as it is."""

from __future__ import annotations

import os
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO

import httpx2
from huggingface_hub import CommitOperationAdd, CommitOperationDelete
from huggingface_hub.utils import parse_ratelimit_headers

from minetl.core.errors import StoreConflictError, TransientError
from minetl.core.remote import RemoteFile
from minetl.runner.publish import RateLimited, answered
from minetl.services.hf import HfRepo, client
from minetl.services.http import retry_after_seconds
from minetl.store.ports import Stale


def _pause(exc: BaseException) -> float | None:
    """The seconds a 429 asks for: its `Retry-After`, else when its rate-limit header says the window resets."""
    cause = exc.__cause__ if isinstance(exc, TransientError) else exc
    headers = getattr(getattr(cause, "response", None), "headers", None)
    if headers is None:
        return None
    if (found := retry_after_seconds(headers.get("retry-after"))) is not None:
        return found
    limit = parse_ratelimit_headers(headers)
    return float(limit.reset_in_seconds) if limit else None


@contextmanager
def _asking() -> Generator[None]:
    """A 429, to a read or a commit, is `RateLimited`, and a connection that fails is transient. So is a file that
    could not be uploaded, which `huggingface_hub` raises as a `RuntimeError` from what the storage behind the Hub
    answered: a 403 there is of an address that expired, not of our token, and the next commit gets a new one."""
    try:
        yield
    except RuntimeError as exc:
        cause = exc.__cause__
        if not isinstance(cause, (httpx2.HTTPError, ConnectionError, TimeoutError)):
            raise
        if answered(cause) == 429:
            raise RateLimited("the Hub's storage answered 429", retry_after=_pause(cause)) from exc
        raise TransientError(f"a file could not be uploaded: {type(cause).__name__}") from exc
    except httpx2.TransportError as exc:  # not one of Python's own connection errors
        raise TransientError(f"the Hub did not answer: {type(exc).__name__}") from exc
    except Exception as exc:
        if answered(exc) != 429:
            raise
        raise RateLimited("the Hub answered 429", retry_after=_pause(exc)) from exc


class HubPublisher:
    """`api` is a `huggingface_hub.HfApi` or a test double. A real one writes nothing while pytest runs."""

    def __init__(
        self,
        api: Any,
        repo_id: str,
        *,
        add_op: Callable[..., Any] = CommitOperationAdd,
        delete_op: Callable[..., Any] = CommitOperationDelete,
        filesystem: Any = None,
    ) -> None:
        self.repo_id = repo_id
        self._repo = HfRepo(api, repo_id, add_op=add_op, delete_op=delete_op, filesystem=filesystem)
        self._is_live = isinstance(api, type(client(None)))
        self._at: str | None = None

    def _check_may_write(self) -> None:
        if self._is_live and "PYTEST_CURRENT_TEST" in os.environ:
            raise RuntimeError(f"{self.repo_id}: a test may not write to the Hub")

    def ensure(self) -> None:
        self._check_may_write()
        with _asking():
            self._repo.ensure()

    def head(self) -> str | None:
        with _asking():
            self._at = self._repo.head() if self._repo.exists() else None
        return self._at

    def _revision(self) -> str:
        found = self._at or self.head()
        if found is None:
            raise FileNotFoundError(f"{self.repo_id} has no commit")
        return found

    def tree(self) -> dict[str, RemoteFile]:
        with _asking():
            return self._repo.tree(self._revision())

    def read(self, path: str) -> bytes:
        with _asking():
            data = self._repo.read(path, self._revision())
        if data is None:
            raise FileNotFoundError(f"{self.repo_id}: no {path}")
        return data

    def open(self, path: str) -> BinaryIO:
        with _asking():
            return self._repo.open(path, self._revision())

    def fetch(self, path: str, folder: Path) -> Path:
        with _asking():
            return self._repo.fetch(path, self._revision(), folder)

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str:
        """A moved parent, which the Hub answers with 412, is `Stale`, and a 429 is `RateLimited`. Every other failure
        is raised as it is. A message's first line is the commit's summary, the rest its description."""
        self._check_may_write()
        if parent is None:
            raise Stale(f"{self.repo_id} has no head to commit on")
        summary, _, description = message.partition("\n")
        try:
            with _asking():
                self._at = self._repo.commit(
                    add=add, delete=delete, message=summary, description=description, parent=parent
                )
        except StoreConflictError as exc:
            raise Stale(str(exc)) from exc
        return self._at
