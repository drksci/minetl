"""Whether CocoIndex's state in a folder can be used, tried in a process of its own (`python -m minetl.engine.readable
<folder> <app>`): an overwritten page of an LMDB file ends the process that touches it with SIGBUS, and nothing in that
process can catch it. LMDB's own checks are command line tools that are not installed, and CocoIndex has none.

The check reads what is kept of every component and target state, and then writes and removes a few, because a page that
only a write touches does the same harm. It works on a copy, so the state itself is not changed. CocoIndex's index of
which component owns a target state cannot be read by it: `inspect` has no reader for that."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

os.environ["COCOINDEX_DISABLE_USAGE_TRACKING"] = "1"  # before the import: it sends usage events otherwise

import cocoindex as coco
from cocoindex import inspect
from cocoindex.connectors import localfs

LIMIT_S = 120  # a page that points at itself can be walked for ever
WRITES = 20  # components that are added and removed again
_FILES = coco.ContextKey[Path]("minetl_readable_files")


def is_readable(state: Path, app: str) -> bool:
    """Whether a process can go through the copy of `state` and end in order."""
    copy = state.with_name(f"{state.name}-tried")
    shutil.rmtree(copy, ignore_errors=True)
    shutil.copytree(state, copy)
    try:
        path = os.pathsep.join(p or os.getcwd() for p in sys.path)
        run = [sys.executable, "-m", __name__, str(copy), app]
        return not subprocess.run(
            run, env={**os.environ, "PYTHONPATH": path}, capture_output=True, timeout=LIMIT_S, check=False
        ).returncode
    except subprocess.TimeoutExpired:
        return False
    finally:
        shutil.rmtree(copy, ignore_errors=True)


@coco.fn(memo=True)
async def _one(n: int, files: localfs.DirTarget) -> None:  # pyright: ignore[reportMissingTypeArgument]
    files.declare_file(filename=Path(str(n)), content=b"tried", create_parent_dirs=True)


@coco.fn
async def _some(numbers: Sequence[int]) -> None:
    files = await localfs.mount_dir_target(_FILES)
    for n in numbers:
        await coco.mount(coco.component_subpath(str(n)), _one, n, files)


async def _go_through(state: Path, app: str) -> None:
    for numbers in (range(WRITES), range(0)):  # opened for each: one environment takes the name of an app once
        context = coco.ContextProvider()
        context.provide(_FILES, state / "files-tried")
        env = coco.Environment(coco.Settings(db_path=state), name=str(state), context_provider=context)
        try:
            async for _ in inspect.iter_stable_path_details_by_name(env, app):
                pass
            async for _ in inspect.iter_target_states_by_name(env, app):
                pass
            await coco.App(coco.AppConfig(name="minetl_readable", environment=env), _some, tuple(numbers)).update()
        finally:
            env.close()


if __name__ == "__main__":
    asyncio.run(_go_through(Path(sys.argv[1]), sys.argv[2]))
