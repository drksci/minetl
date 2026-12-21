# pyright: basic
# CocoIndex ships untyped in places; strict mode would only report its gaps. The behaviour is what this file tests.
"""PP0: what the pipeline redesign (docs/SPEC-PIPELINE.md section 4) assumes about CocoIndex, tested.

Toy components over a temporary directory, no network. Each test owns its Environment and
db_path (CocoIndex allows one environment per path per process) and closes it at the end.
Results are recorded in the pull request that added this file; a failing assumption is kept as
an xfail(strict=True) that says what CocoIndex actually did.
"""

from __future__ import annotations

import pathlib
import shutil
from collections.abc import Callable
from typing import ClassVar

import cocoindex as coco
import pytest
from cocoindex.connectors import localfs
from cocoindex.resources.file import FileLike, PatternFilePathMatcher

SRC = coco.ContextKey[pathlib.Path]("pp0_src")
OUT = coco.ContextKey[pathlib.Path]("pp0_out")

# Per-test behaviour switches and call log. Reset by the `world` fixture.
CALLS: list[str] = []
RAISE_FOR: set[str] = set()


@coco.fn(memo=True)
async def convert(file: FileLike, target: localfs.DirTarget) -> None:
    name = file.file_path.path.name
    text = await file.read_text()
    CALLS.append(name)
    if name in RAISE_FOR:
        raise RuntimeError(f"toy failure for {name}")
    target.declare_file(filename=pathlib.PurePath(name + ".out"), content=text.upper(), create_parent_dirs=True)


@coco.fn
async def main_items() -> None:
    target = await localfs.mount_dir_target(OUT)
    files = localfs.walk_dir(SRC, recursive=True, path_matcher=PatternFilePathMatcher(included_patterns=["*.txt"]))
    await coco.mount_each(coco.component_subpath("g"), convert, files.items(), target)


class Probe:
    """Memo key = identity; memo state = freshness (the SourceProbe pattern of SPEC-PIPELINE 4.2)."""

    fresh = True  # what __coco_memo_state__ reports as memo_valid
    states: ClassVar[list[object]] = []

    def __coco_memo_key__(self):
        return ("probe", "s1")

    async def __coco_memo_state__(self, prev):
        Probe.states.append(prev)
        return coco.MemoStateOutcome(state="observed", memo_valid=Probe.fresh)


@coco.fn(memo=True)
async def fetch(probe: Probe, target: localfs.DirTarget) -> None:
    CALLS.append("fetch")
    target.declare_file(filename=pathlib.PurePath("raw.txt"), content="fetched", create_parent_dirs=True)


@coco.fn
async def main_probe() -> None:
    target = await localfs.mount_dir_target(OUT)
    await coco.mount(coco.component_subpath("extract", "s1"), fetch, Probe(), target)


def make_env(db: pathlib.Path, src: pathlib.Path, out: pathlib.Path) -> coco.Environment:
    builder = coco.EnvironmentBuilder()
    builder.provide(SRC, src)
    builder.provide(OUT, out)
    return coco.Environment(coco.Settings(db_path=db), name=str(db), context_provider=builder._context_provider)


class World:
    def __init__(self, root: pathlib.Path) -> None:
        self.root = root
        self.src = root / "src"
        self.out = root / "out"
        self.db = root / "db"
        self.src.mkdir(parents=True)
        self.envs: list[coco.Environment] = []

    def app(self, main: Callable, name: str = "pp0") -> coco.App:
        env = make_env(self.db, self.src, self.out)
        self.envs.append(env)
        return coco.App(coco.AppConfig(name=name, environment=env), main)

    def write(self, name: str, text: str) -> None:
        (self.src / name).write_text(text)

    def outputs(self) -> dict[str, str]:
        if not self.out.exists():
            return {}
        return {p.name: p.read_text() for p in sorted(self.out.rglob("*")) if p.is_file()}

    def close(self) -> None:
        for env in self.envs:
            env.close()
        self.envs.clear()


@pytest.fixture
def world(tmp_path):
    CALLS.clear()
    RAISE_FOR.clear()
    Probe.fresh = True
    Probe.states = []
    w = World(tmp_path)
    yield w
    w.close()


def _group(*parts: str) -> coco.StablePath:
    path = coco.StablePath()
    for part in ("g", *parts):
        path = path / part
    return path


def test_1_failing_component_keeps_earlier_declared_files(world):
    """(1) A component that raises on its second run leaves what it declared on its first run."""
    world.write("a.txt", "one")
    app = world.app(main_items)
    app.update_blocking()
    assert world.outputs() == {"a.txt.out": "ONE"}

    world.write("a.txt", "two")  # changed input: the memo misses and the function runs again
    RAISE_FOR.add("a.txt")
    app.update_blocking()  # the failure is isolated and reported in stats, not necessarily raised
    assert CALLS == ["a.txt", "a.txt"], "the changed component must have run (and raised) the second time"
    assert world.outputs() == {"a.txt.out": "ONE"}, "the first run's file must survive the failed run"

    RAISE_FOR.clear()  # and it is retried on the next update, not memoised as done
    app.update_blocking()
    assert world.outputs() == {"a.txt.out": "TWO"}


def test_2_selector_leaves_unselected_outputs_alone_even_when_source_is_gone(world):
    """(2) component_selector: unselected components are not run and not treated as gone."""
    world.write("a.txt", "a1")
    world.write("b.txt", "b1")
    world.write("c.txt", "c1")
    app = world.app(main_items)
    app.update_blocking()
    assert set(world.outputs()) == {"a.txt.out", "b.txt.out", "c.txt.out"}
    CALLS.clear()

    (world.src / "c.txt").unlink()  # c's source item has gone
    world.write("b.txt", "b2")  # b changed but is not selected
    world.write("a.txt", "a2")  # a changed and is selected
    app.update_blocking(component_selector=[_group("a.txt")])
    assert CALLS == ["a.txt"]
    assert world.outputs() == {"a.txt.out": "A2", "b.txt.out": "B1", "c.txt.out": "C1"}

    app.update_blocking()  # without a selector the gone item is deleted and b catches up
    assert world.outputs() == {"a.txt.out": "A2", "b.txt.out": "B2"}


def test_3_memo_state_valid_skips_and_invalid_runs(world):
    """(3) __coco_memo_state__ memo_valid=True skips the function; False runs it."""
    app = world.app(main_probe)
    app.update_blocking()
    assert CALLS == ["fetch"]

    Probe.fresh = True
    app.update_blocking()
    assert CALLS == ["fetch"], "memo_valid=True must skip the function"

    Probe.fresh = False
    app.update_blocking()
    assert CALLS == ["fetch", "fetch"], "memo_valid=False must run the function"
    assert Probe.states, "the state function must have been consulted"
    assert world.outputs() == {"raw.txt": "fetched"}


def _mtimes(out: pathlib.Path) -> dict[str, int]:
    return {p.name: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file()}


def test_4_copied_database_and_outputs_hit_on_another_path(world, tmp_path):
    """(4) db + outputs (+ inputs) copied elsewhere, ContextKeys repointed: memo hits, no rewrites."""
    world.write("a.txt", "a1")
    world.write("b.txt", "b1")
    world.app(main_items).update_blocking()
    assert sorted(CALLS) == ["a.txt", "b.txt"]
    world.close()  # release LMDB before copying

    other = World(tmp_path / "elsewhere_parent")  # a different directory, different db_path
    shutil.copytree(world.db, other.db)
    shutil.copytree(world.out, other.out)
    shutil.copytree(world.src, other.src, dirs_exist_ok=True)
    before = _mtimes(other.out)
    CALLS.clear()
    try:
        stats_app = other.app(main_items)
        stats_app.update_blocking()
        assert CALLS == [], "every component must be a memo hit on the new path"
        assert _mtimes(other.out) == before, "no output file may be rewritten"
        assert other.outputs() == {"a.txt.out": "A1", "b.txt.out": "B1"}
    finally:
        other.close()


def test_5_preview_lists_a_deletion_and_applies_nothing(world):
    """(5) app.update(preview=True) lists a deletion and changes nothing on disk."""
    world.write("a.txt", "a1")
    world.write("b.txt", "b1")
    app = world.app(main_items)
    app.update_blocking()
    (world.src / "b.txt").unlink()
    CALLS.clear()

    actions = app.update_blocking(preview=True)
    deletes = [a for a in actions if getattr(a, "entry_type", None) == "file" and a.content is None]
    assert [pathlib.Path(a.path).name for a in deletes] == ["b.txt.out"], actions
    assert world.outputs() == {"a.txt.out": "A1", "b.txt.out": "B1"}, "preview must not delete"

    app.update_blocking()  # and a real update afterwards does apply it
    assert world.outputs() == {"a.txt.out": "A1"}
