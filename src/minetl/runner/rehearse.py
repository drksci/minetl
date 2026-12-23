"""A rehearsal: publishing into a temporary folder in place of the datasets, which is then removed.

The folder is marked, so one that a killed run left is removed by the next rehearsal, and nothing else ever is.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from minetl.core.errors import MinetlError
from minetl.store.publisher import FilePublisher

MARKER = ".minetl-rehearsal"
CAP_BYTES = 2 * 10**9  # of bytes really copied; a clone takes no disk and does not count
FREE_BYTES = 10**9  # left on the disk if every byte had to be copied


class RehearsalFullError(MinetlError):
    """The rehearsal folder would pass its cap, or the disk is too full for it."""


@dataclass
class Rehearsal:
    folder: Path
    copied_bytes: int = 0

    def publisher(self, repo_id: str) -> FilePublisher:
        return FilePublisher(self.folder / repo_id.rsplit("/", 1)[-1], repo_id, before_copy=self._make_room)

    def _make_room(self, byte_count: int) -> None:
        total = self.copied_bytes + byte_count
        if total > CAP_BYTES:
            raise RehearsalFullError(f"the rehearsal would copy {total} bytes; the cap is {CAP_BYTES}")
        free = shutil.disk_usage(self.folder).free
        if free - byte_count < FREE_BYTES:
            raise RehearsalFullError(f"{free} bytes free on the disk; a rehearsal of {byte_count} more needs more")
        self.copied_bytes = total


def _remove_leftovers(root: Path) -> None:
    for folder in root.iterdir():
        if not folder.is_symlink() and (folder / MARKER).is_file():
            shutil.rmtree(folder, ignore_errors=True)


@contextmanager
def rehearsal(*, is_kept: bool = False) -> Generator[Rehearsal]:
    root = Path(tempfile.gettempdir())
    _remove_leftovers(root)
    folder = Path(tempfile.mkdtemp(prefix="minetl-rehearsal-", dir=root))
    try:
        (folder / MARKER).touch()
        yield Rehearsal(folder)
    finally:
        if not is_kept:
            shutil.rmtree(folder)
