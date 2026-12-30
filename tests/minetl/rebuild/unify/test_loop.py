"""The loop inside the command `unify`: the answers on record become applied rows and tables in one run
(`openspec/changes/unify-layer`, tasks 2.5 and 2.10)."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner, Result

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.metadata import META_CONTENT, META_FETCHED
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin
from minetl.engine.stamp import hashed
from minetl.runner import __main__ as command
from minetl.store.files import FsFiles
from minetl.unify import loop
from minetl.unify.answers import Score
from minetl.unify.changes import Change, read, write
from minetl.unify.names import QuestionKind
from minetl.unify.questions import VERSIONS
from minetl.unify.steps import CHANGES, LAYER, statement_path
from rebuild.unify.fixtures import CATALOG, Answering, shafts

pytestmark = pytest.mark.fast
SOURCE = "au_qld_minocc"  # an entry of the catalogue, here with an invented table and no mapping
TABLE = f"{SOURCE}:data"


class World:
    def __init__(self, root: Path) -> None:
        self.store, self.catalog, self.work = root / "store", root / "catalog", root / "work"
        shutil.copytree(CATALOG, self.catalog, ignore=shutil.ignore_patterns("mappings", "*.parquet"))
        self.put(shafts())

    def put(self, table: pa.Table) -> None:
        rows = [f"r{i}" for i in range(table.num_rows)]
        said = {META_CONTENT: hashed(table)[1], META_FETCHED: "2026-12-01T00:00:00+00:00"}
        path = self.store / "tables" / SOURCE / "data" / "part-00000.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        table = table.append_column(SOURCE_ROW_HASH, pa.array(rows))
        pq.write_table(table.replace_schema_metadata(said), path)

    def run(self, name: str, *given: str) -> Result:
        where = ["--store", self.store.as_uri(), "--catalog", str(self.catalog), "--work", str(self.work)]
        return CliRunner().invoke(command.app, [name, *given, *where])

    def ask(self) -> str:
        found = self.run("ask", SOURCE, "--pack", str(self.work.parent / "pack"))
        assert found.exit_code == 0, found.output
        return found.output

    def unify(self) -> str:
        found = self.run("unify")
        assert found.exit_code == 0, found.output
        return found.output

    @property
    def rows(self) -> tuple[Change, ...]:
        path = self.catalog / CHANGES
        return read(path) if path.is_file() else ()

    def statements(self) -> pa.Table:
        return pq.read_table(self.work / LAYER / statement_path(SOURCE))

    def properties(self) -> set[str]:
        return {str(p) for p in self.statements()["property"].to_pylist()}


def _answering(*_: object) -> dict[str, Answering]:
    return {"session": Answering()}


def _measured(counted: dict[str, Score]) -> dict[str, float]:
    return dict.fromkeys(counted, 1.0) | {
        f"session:m/first/{kind}:{VERSIONS[kind]}": 1.0 for kind in (QuestionKind.TABLE, QuestionKind.CODE)
    }


def _here(fn: Callable[..., Any], *given: Any) -> tuple[Any, int]:
    return fn(*given), 0


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    """A source whose questions are all answered, by authors that are over the bar."""
    monkeypatch.setattr(command, "providers_of", _answering)
    # the loop runs here, not in its own process, so that a test can stand in for a part of it
    monkeypatch.setattr(loop, "in_child", _here)
    monkeypatch.setattr(loop, "precision", _measured)
    out = World(tmp_path)
    for _ in range(8):
        out.ask()
    return out


def _applied(rows: tuple[Change, ...]) -> list[str]:
    return sorted(r.subject for r in rows if r.state is ChangeState.APPLIED and r.operation is ChangeOperation.MAP)


def test_answers_become_rows_and_tables_in_one_run_and_a_second_does_nothing(world: World) -> None:
    said = world.unify()
    assert "changes: applied=" in said and "tables mapped" in said
    assert {TABLE, f"{TABLE}.DEPTH", f"{TABLE}.KIND"} <= set(_applied(world.rows))
    assert {"depth_a", "working_type_raw"} <= world.properties()  # no term is judged: the source's words stand
    kept, built = (world.catalog / CHANGES).read_bytes(), world.statements()
    again = world.unify()
    assert "0 tables mapped, 0 areas chosen" in again and "changes: applied=0 waiting=0" in again
    assert (world.catalog / CHANGES).read_bytes() == kept and world.statements().equals(built)


def test_from_nothing_the_same_tables_result_and_nothing_is_decided_again(world: World) -> None:
    world.unify()
    kept, built = (world.catalog / CHANGES).read_bytes(), world.statements()
    shutil.rmtree(world.work)
    said = world.unify()
    assert "changes: applied=0 waiting=0 refused=0 undone=0" in said
    assert (world.catalog / CHANGES).read_bytes() == kept
    assert world.statements().drop_columns("as_at").equals(built.drop_columns("as_at"))


def test_a_run_killed_after_the_rows_are_written_comes_right_by_itself(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def killed(*_: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(command, "_layer", killed)
        assert world.run("unify").exit_code != 0
    kept = (world.catalog / CHANGES).read_bytes()
    assert world.rows and not (world.work / LAYER / statement_path(SOURCE)).is_file()
    world.unify()
    assert (world.catalog / CHANGES).read_bytes() == kept
    assert {"depth_a", "working_type_raw"} <= world.properties()


def test_rows_that_another_run_wrote_in_between_refuse_this_one(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    other = Change(
        id="other-1",
        at="2027-01-01T00:00:00+00:00",
        run="other",
        operation=ChangeOperation.MAP,
        subject="xx_other:data",
        reason="Another run's.",
        evidence="{}",
        origin=MappingOrigin.INFERRED,
        author="a model",
        state=ChangeState.WAITING,
    )
    settle = loop.settle

    def moved(*given: object, **said: object) -> object:
        write([other], world.catalog / CHANGES)
        return settle(*given, **said)  # type: ignore[arg-type]

    monkeypatch.setattr(loop, "settle", moved)
    found = world.run("unify")
    assert found.exit_code == 1 and "nothing is written" in found.output
    assert world.rows == (other,)
    assert not (world.work / LAYER / statement_path(SOURCE)).is_file() and not (world.store / loop.GAPS).exists()


def _as_text(table: pa.Table) -> pa.Table:
    depth = pa.array([f"deep {i}" for i in range(table.num_rows)])
    return table.set_column(table.column_names.index("DEPTH"), "DEPTH", depth)


def _without_kind(table: pa.Table) -> pa.Table:
    return table.drop_columns("KIND")


@pytest.mark.parametrize(
    ("change", "gone", "stays"),
    [(_as_text, "depth_a", "working_type_raw"), (_without_kind, "working_type_raw", "depth_a")],
)
def test_a_column_that_changes_is_undone_and_the_run_says_so(
    world: World, change: Callable[[pa.Table], pa.Table], gone: str, stays: str
) -> None:
    world.unify()
    world.put(change(shafts()))
    said = world.unify()
    assert "undone: " in said
    assert gone not in world.properties() and stays in world.properties()
    undone = {r.reverses for r in world.rows if r.operation is ChangeOperation.UNDO}
    assert undone and "changes: applied=0" in world.unify()


def test_a_run_of_other_sources_undoes_nothing(world: World) -> None:
    world.unify()
    kept = (world.catalog / CHANGES).read_bytes()
    store = FsFiles(world.store.as_uri())
    spill = world.work.parent / "spill"
    said = loop.run_loop(store, world.catalog, [], world.store, world.work, spill, lambda _: None)
    assert said is not None and not said.undone and (world.catalog / CHANGES).read_bytes() == kept


def test_what_is_open_is_counted_and_nothing_is_asked(world: World) -> None:
    calls = (world.store / "calls.jsonl").read_bytes()
    world.unify()
    assert (world.store / "calls.jsonl").read_bytes() == calls
