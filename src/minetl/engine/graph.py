"""Steps that wait for one another, as CocoIndex components.

A producer that needs what another made (a join over every source's rows, then what depends on the join) mounts each
step with `result` and waits for it. A step is memoised on its key, which names all that its work hangs on, the
versions of the code too; a step whose key has not changed is not run, and gives what it gave. A step that raises is
not memoised. A step makes its files beside their place and gives them as `Made`: each is declared with CocoIndex's file
target, which writes it, leaves one with the same bytes alone, keeps a step's files where the step fails, and removes
those of a step that is no longer mounted. It does not look whether a file is still there: `full` writes all again.
"""

from __future__ import annotations

import contextlib
import shutil
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import cocoindex as coco
from cocoindex.connectors import localfs

from minetl.engine.app import (
    UnreadableStateError,
    _failed,  # pyright: ignore[reportPrivateUsage]
    opened,
)


class Made(NamedTuple):
    """What a step gives, and its files."""

    result: Any
    files: Mapping[Path, Path]  # where a file belongs -> where the step made it, which is taken away


@dataclass(frozen=True)
class _Awaited:
    key: str
    work: Callable[[], Awaitable[Made]]

    def __coco_memo_key__(self) -> object:
        return self.key


@coco.fn(memo=True)
async def _result(step: _Awaited) -> Any:
    made = await step.work()
    for path, staged in sorted(made.files.items()):
        localfs.declare_file(path.resolve(), staged.read_bytes(), create_parent_dirs=True)
        staged.unlink()
    return made.result


async def result(path: Sequence[str], key: str, work: Callable[[], Awaitable[Made]]) -> Any:
    """What `work` gives, or gave when the step at `path` last had this key; only within `run`. What it raises is the
    caller's. The value is kept as data: what a tuple was may come back a list."""
    return await coco.use_mount(coco.component_subpath(*path), _result, _Awaited(key, work))


class _Kept(Exception):
    pass


async def _keep() -> Made:
    raise _Kept


async def keep(path: Sequence[str]) -> None:
    """Mount the step at `path` without running it: its files stay as they are."""
    with contextlib.suppress(_Kept):
        await result(path, "", _keep)


async def _told(error: BaseException, context: coco.ExceptionContext) -> None:
    if not isinstance(error, _Kept):
        await _failed(error, context)


_MAIN = coco.ContextKey[Callable[[], Awaitable[None]]]("minetl_graph_main")


@coco.fn
async def _main() -> None:
    await coco.use_context(_MAIN)()


def run(
    state: Path,
    app: str,
    main: Callable[[], Awaitable[None]],
    progress: Callable[[], int],
    *,
    full: bool = False,
) -> None:
    """Run `main`, which mounts its steps with `result` or `keep`, over the state in a folder; `progress` is that of
    `opened`. With `full`, every step runs and every file is written again. State that cannot be read is discarded, and
    every step runs again."""
    context = coco.ContextProvider()
    context.provide(_MAIN, main)
    for _ in range(2):
        try:
            with opened(state, app, context, progress, _told) as env:
                coco.App(coco.AppConfig(name=app, environment=env), _main).update_blocking(full_reprocess=full)
            return
        except UnreadableStateError:
            shutil.rmtree(state)
    raise UnreadableStateError(f"{state}: a new state folder cannot be read")
