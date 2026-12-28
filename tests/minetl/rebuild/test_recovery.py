"""The next run repairs an interrupted one: `run` in a child process, killed with SIGKILL at a named point, started
again, ends with the same published tree as a run that was never killed.

The child is this file. It puts a wrapper round the step a point names, which leaves a marker and waits to be killed;
nothing in the runner knows of it. The publishers are fakes, both datasets are folders and the clock stands still.

The tree compared leaves out the run history: the `run` facet records what happened, a killed run included, so the child
runs without that producer. One test keeps it, killed before the facets commit, and leaves out of the comparison only
what is made from the history: its facet, the manifest that lists it and the stamp on the catalogue tables.
"""

# pyright: reportUnknownLambdaType=false, reportUnknownArgumentType=false

from __future__ import annotations

import functools
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

from minetl.contracts import facet_path
from minetl.contracts.paths import MANIFEST
from minetl.landing.land import land_collection
from minetl.landing.raw import StoreRaw
from minetl.runner import derived
from minetl.runner import run as run_module
from minetl.runner.derived import history
from minetl.runner.publish_facets import FACETS_REPO, verify_facets
from minetl.store.files import FsFiles
from minetl.store.publisher import FilePublisher
from rebuild.test_cycle import FILES, GOOD, LISTING, Publishers, World, reports

SOURCES = (GOOD, LISTING, FILES)
POINTS = ("mid-fetch", "before-store", "mid-decode", "mid-compact", "mid-upload", "after-commit", "in-batch",
          "before-facets-commit", "in-finish")  # fmt: skip
STORED = "layer-stored"  # the snapshot of the layer is written, and neither its tables nor its row in the history
MARKER = "reached"
WITH_HISTORY = "history:"  # before a point: the child keeps the `run` producer
WAIT_S = 60


def world(tmp: Path) -> World:
    """The pinned layer in three pages, and a collection of three files, a batch each."""
    portal = reports(3)
    publishers = Publishers(portal)
    publishers.layer.max_per_page = 2
    return World(tmp, *SOURCES, publishers=publishers)


def _stop(tmp: Path) -> None:
    (tmp / MARKER).touch()
    time.sleep(WAIT_S)  # to be killed here


def _at(owner: Any, name: str, when: Callable[..., bool], tmp: Path, *, is_after: bool = False) -> None:
    """Stop at the first call of `owner.name` for which `when` says so, before it or after it."""
    real = getattr(owner, name)

    if name == "write":  # the one coroutine

        @functools.wraps(real)
        async def waited(*args: Any, **kw: Any) -> Any:
            out = await real(*args, **kw)
            if when(*args):
                _stop(tmp)
            return out

        setattr(owner, name, waited)
        return

    @functools.wraps(real)
    def wrapped(*args: Any, **kw: Any) -> Any:
        is_here = when(*args, **kw) if name == "commit" else when(*args)
        if is_here and not is_after:
            _stop(tmp)
        out = real(*args, **kw)
        if is_here and is_after:
            _stop(tmp)
        return out

    setattr(owner, name, wrapped)


def _second(match: Callable[..., bool]) -> Callable[..., bool]:
    seen: list[None] = []

    def when(*args: Any) -> bool:
        if match(*args):
            seen.append(None)
        return len(seen) == 2

    return when


def child(tmp: Path, point: str) -> int:
    assert land_collection.__kwdefaults__ is not None
    land_collection.__kwdefaults__["batch_bytes"] = 1  # a delta a file
    if not point.startswith(WITH_HISTORY):
        derived.REGISTRY = tuple(e for e in derived.REGISTRY if e.spec is not history.RUN)
    point = point.removeprefix(WITH_HISTORY)
    one = world(tmp)
    publishers = one.publishers
    if point == "mid-fetch":  # the second page of the layer
        _at(publishers.layer, "get", lambda url, params=None: int((params or {}).get("resultOffset", 0)) > 0, tmp)
    elif point == "before-store":  # every page of the layer is received, and nothing of it is stored
        _at(StoreRaw, "commit", lambda _, snapshot: snapshot.source == GOOD, tmp)
    elif point == "mid-decode":
        _at(run_module, "decode_tables", lambda *_: True, tmp)
    elif point == STORED:  # sources are worked side by side: a decode of another one may come before
        _at(run_module, "decode_tables", lambda *_: (one.root / "snapshots" / GOOD).exists(), tmp)
    elif point == "mid-compact":  # `site` is in the store and `site_alias` is not
        _at(FsFiles, "write", lambda _, path, data: path.startswith("facets/site/"), tmp)
    elif point == "mid-upload":  # files of a commit of several sources are in the folder and its HEAD is not replaced
        several: list[bool] = []
        commit = FilePublisher.commit

        def noted(repo: FilePublisher, parent: Any, add: Any, *rest: Any) -> str:
            several.append(len({path.split("/")[1] for path in add if "/" in path}) > 1)
            return commit(repo, parent, add, *rest)

        FilePublisher.commit = noted  # type: ignore[method-assign]
        _at(FilePublisher, "_keep", _second(lambda *_: several[-1]), tmp)
    elif point == "after-commit":
        _at(FilePublisher, "commit", lambda *_, **__: True, tmp, is_after=True)
    elif point == "in-finish":  # fetched, in the run history and decoded, with nothing published
        _at(FilePublisher, "commit", lambda *_, **__: True, tmp)
    elif point == "before-facets-commit":  # the facets are built and the dataset has none of them
        _at(FilePublisher, "commit", lambda repo, *_, **__: repo.repo_id == FACETS_REPO, tmp)
    elif point == "in-batch":  # the second file of the collection, its first batch committed
        _at(publishers, "get", _second(lambda url, *_: url.endswith("/download/x")), tmp)
    return one.run()


def _start(tmp: Path, point: str) -> subprocess.Popen[str]:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    args = [sys.executable, __file__, str(tmp), point]
    return subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def _to_the_end(tmp: Path, point: str = "none") -> None:
    process = _start(tmp, point)
    out, _ = process.communicate(timeout=WAIT_S)
    assert process.returncode == 0, out[-4000:]


def _kill_at(tmp: Path, point: str) -> None:
    process = _start(tmp, point)
    deadline = time.monotonic() + WAIT_S
    while not (tmp / MARKER).exists() and process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.02)
    process.send_signal(signal.SIGKILL)
    out, _ = process.communicate(timeout=WAIT_S)
    assert (tmp / MARKER).exists() and process.returncode == -signal.SIGKILL, f"{point} not reached: {out[-4000:]}"


@pytest.fixture(scope="module")
def unkilled(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    tmp = tmp_path_factory.mktemp("unkilled")
    _to_the_end(tmp)
    return world(tmp).published


@pytest.fixture(scope="module")
def recovered(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path | BaseException]:
    """Each point's folder after a killed run and the next one; the points are worked side by side."""

    def one(point: str) -> Path | BaseException:
        tmp = tmp_path_factory.mktemp(point)
        try:
            _kill_at(tmp, point)
            if point == "in-finish":  # the next run repairs that before it fetches: it is killed at it too
                (tmp / MARKER).unlink()
                _kill_at(tmp, point)
            _to_the_end(tmp)
        except BaseException as exc:  # each point's failure is its own test's
            return exc
        return tmp

    with ThreadPoolExecutor(len(POINTS)) as pool:
        return dict(zip(POINTS, pool.map(one, POINTS), strict=True))


@pytest.mark.parametrize("point", POINTS)
def test_the_next_run_ends_as_one_never_killed_did(
    point: str, unkilled: dict[str, str], recovered: dict[str, Path | BaseException]
) -> None:
    tmp = recovered[point]
    if isinstance(tmp, BaseException):
        raise tmp
    after = world(tmp)
    assert after.published == unkilled
    found = after.states(*SOURCES)
    assert {s.state for s in found.values()} == {"live"} and not any(s.needs_person for s in found.values())


def test_after_a_kill_between_the_fetch_and_the_store_no_page_is_asked_for(tmp_path: Path) -> None:
    _kill_at(tmp_path, "before-store")
    one = world(tmp_path)
    assert not (one.root / "raw" / GOOD).exists() and one.run() == 0
    assert one.publishers.layer.page_calls == [] and one.states(GOOD)[GOOD].state == "live"


def test_after_a_kill_in_the_first_decode_no_page_is_asked_for(tmp_path: Path) -> None:
    _kill_at(tmp_path, STORED)
    one = world(tmp_path)
    assert (one.root / "raw" / GOOD).exists() and one.run() == 0
    assert one.publishers.layer.page_calls == [] and one.states(GOOD)[GOOD].state == "live"


def _catalogue_rows(tmp: Path, path: str) -> list[dict[str, Any]]:
    """A published catalogue table without the hash of the files it was made from, the history's included."""
    fetched = world(tmp).facets_repo.fetch(path, tmp / "read-back")
    return pq.read_table(fetched).drop_columns("input_hash").to_pylist()


def test_with_the_history_on_the_next_run_after_a_kill_before_the_facets_commit_publishes_it(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    never, tmp = tmp_path_factory.mktemp("never-killed"), tmp_path_factory.mktemp("killed")
    _to_the_end(never, f"{WITH_HISTORY}none")
    _kill_at(tmp, f"{WITH_HISTORY}before-facets-commit")
    assert world(tmp).facets_repo.head() is None, "killed before the first facets commit"
    _to_the_end(tmp, f"{WITH_HISTORY}none")  # the exit code of the run never killed: 0
    after = world(tmp)
    _, rows = verify_facets(after.facets_repo)
    assert rows["run"] > 0
    ours, theirs = after.published, world(never).published
    assert ours.keys() == theirs.keys()
    differ = {k.removeprefix(f"{FACETS_REPO}/") for k in ours if ours[k] != theirs[k]}
    tables = {p for p in differ if p.startswith("facets/catalog_")}
    assert differ - tables <= {facet_path("run", "all", 0), MANIFEST}
    for path in sorted(tables):
        assert _catalogue_rows(tmp, path) == _catalogue_rows(never, path), path


def test_engine_state_that_cannot_be_read_is_discarded(tmp_path: Path) -> None:
    one = World(tmp_path)
    assert one.run() == 0
    before = one.published
    states = list(one.work.rglob("data.mdb"))
    assert len(states) == 5, "the fetch, and the tables, base, site and run history stages"
    for state in states:
        state.write_bytes(b"not a database" * 1000)
    shutil.rmtree(tmp_path / "store" / "facets")  # so that every stage after the tables has work
    shutil.rmtree(tmp_path / "store" / "tables")
    assert one.run() == 0, one.lines
    assert one.published == before


HOLDS = f"""
import asyncio, functools, sys
from pathlib import Path
import minetl.runner.__main__ as cli
real, folder = cli.cycle, Path(sys.argv.pop(1))
async def held(*args, **kw):
    (folder / "{MARKER}").touch()
    while not (folder / "go").exists():
        await asyncio.sleep(0.02)
    return await real(*args, **kw)
cli.cycle, cli.Options = held, functools.partial(cli.Options, floor_bytes=0)  # the memory disk is small
cli.app()
"""


def test_two_runs_started_together_leave_one_working_and_a_killed_one_holds_nothing(tmp_path: Path) -> None:
    """The command itself, in processes of its own; the one that got the store waits there until told to go."""
    one = world(tmp_path)
    where = ["--offline", "--store", one.url, "--catalog", str(one.catalog)]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}

    def start(n: int) -> subprocess.Popen[str]:  # each with a work folder of its own, on the one store
        args = [sys.executable, "-c", HOLDS, str(tmp_path), "run", *where, "--work", str(tmp_path / f"work{n}")]
        return subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def wait(done: Callable[[], bool]) -> None:
        deadline = time.monotonic() + WAIT_S
        while not done() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert done()

    both = [start(0), start(1)]
    try:
        wait(lambda: any(p.poll() is not None for p in both))
        other, working = sorted(both, key=lambda p: p.poll() is None)
        assert other.communicate()[0].startswith("another run has been working since 20") and other.returncode == 1
        wait((tmp_path / MARKER).exists)
        assert working.poll() is None
        working.kill()
        working.communicate()
        (tmp_path / "go").touch()
        both.append(start(2))
        out, _ = both[-1].communicate(timeout=WAIT_S)
        assert both[-1].returncode == 0 and out.startswith("due 2   waiting 1"), out[-4000:]
    finally:
        for p in both:
            p.kill()


if __name__ == "__main__":
    sys.exit(child(Path(sys.argv[1]), sys.argv[2]))
