"""`HubPublisher`: the `Publisher` port over `services.hf.HfRepo`, which is left as it is."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, BinaryIO

from huggingface_hub import CommitOperationAdd, CommitOperationDelete

from minetl.core.errors import StoreConflictError, TransientError
from minetl.core.remote import RemoteFile
from minetl.services.hf import HfRepo, client
from minetl.store.ports import Stale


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
        self._repo.ensure()

    def head(self) -> str | None:
        self._at = self._repo.head() if self._repo.exists() else None
        return self._at

    def _revision(self) -> str:
        found = self._at or self.head()
        if found is None:
            raise FileNotFoundError(f"{self.repo_id} has no commit")
        return found

    def tree(self) -> dict[str, RemoteFile]:
        return self._repo.tree(self._revision())

    def read(self, path: str) -> bytes:
        data = self._repo.read(path, self._revision())
        if data is None:
            raise FileNotFoundError(f"{self.repo_id}: no {path}")
        return data

    def open(self, path: str) -> BinaryIO:
        return self._repo.open(path, self._revision())

    def fetch(self, path: str, folder: Path) -> Path:
        return self._repo.fetch(path, self._revision(), folder)

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str:
        """Any refusal by the Hub is `Stale`, as what it raises for a moved parent is not yet confirmed (S2 task
        1.3), except a refused credential (401, 403), raised as it is. A failure worth retrying as it is stays
        `TransientError`."""
        self._check_may_write()
        if parent is None:
            raise Stale(f"{self.repo_id} has no head to commit on")
        try:
            self._at = self._repo.commit(add=add, delete=delete, message=message, parent=parent)
        except TransientError:
            raise
        except StoreConflictError as exc:
            raise Stale(str(exc)) from exc
        except Exception as exc:
            if getattr(getattr(exc, "response", None), "status_code", None) in (None, 401, 403):
                raise
            raise Stale(f"{self.repo_id}: the Hub refused the commit: {exc}") from exc
        return self._at
