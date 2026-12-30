"""Steps that wait for one another, as CocoIndex components.

A producer that needs what another made (a join over every source's rows, then what depends on the join) mounts each
step with `result` and waits for it. A step is memoised on its key, which names all that its work hangs on, the
versions of the code too; a step whose key has not changed is not run, and gives what it gave. A step that raises is
not memoised. What a step writes is its own to write whole.
"""

from __future__ import annotations

import shutil
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cocoindex as coco

from minetl.engine.app import (
    UnreadableStateError,
    _failed,  # pyright: ignore[reportPrivateUsage]
    opened,
)


@dataclass(frozen=True)
class _Awaited:
    key: str
    work: Callable[[], Awaitable[Any]]

    def __coco_memo_key__(self) -> object:
        return self.key


@coco.fn(memo=True)
async def _result(step: _Awaited) -> Any:
    return await step.work()


async def result(path: Sequence[str], key: str, work: Callable[[], Awaitable[Any]]) -> Any:
    """What `work` gives, or gave when the step at `path` last had this key; only within `run`. What it raises is the
    caller's. The value is kept as data: what a tuple was may come back a list."""
    return await coco.use_mount(coco.component_subpath(*path), _result, _Awaited(key, work))


_MAIN = coco.ContextKey[Callable[[], Awaitable[None]]]("minetl_graph_main")


@coco.fn
async def _main() -> None:
    await coco.use_context(_MAIN)()


def run(state: Path, app: str, main: Callable[[], Awaitable[None]], progress: Callable[[], int]) -> None:
    """Run `main`, which mounts its steps with `result`, over the state in a folder; `progress` is that of `opened`.
    State that cannot be read is discarded, and every step runs again."""
    context = coco.ContextProvider()
    context.provide(_MAIN, main)
    for _ in range(2):
        try:
            with opened(state, app, context, progress, _failed) as env:
                coco.App(coco.AppConfig(name=app, environment=env), _main).update_blocking()
            return
        except UnreadableStateError:
            shutil.rmtree(state)
    raise UnreadableStateError(f"{state}: a new state folder cannot be read")
