"""What the review of the loop asked for (`openspec/changes/unify-layer`, task 2.5)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import duckdb
import pyarrow as pa
import pytest

from minetl.runner import __main__ as command
from minetl.unify import loop, trial
from minetl.unify.answers import Score, scores
from minetl.unify.profile import FIELD_DESCRIPTION
from minetl.unify.steps import CHANGES, LAYER
from rebuild.unify.fixtures import shafts
from rebuild.unify.test_loop import World, world

__all__ = ["world"]

pytestmark = pytest.mark.fast


def _spy(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What each loop that tried the applied rows again was given."""
    seen: list[dict[str, Any]] = []
    retry = loop.retry

    def watched(inputs: Any, *given: Any) -> Any:
        seen.append({"meant": inputs.meant, "golden": inputs.golden})
        return retry(inputs, *given)

    monkeypatch.setattr(loop, "retry", watched)
    return seen


def _described(world: World) -> None:
    table = shafts()
    at = table.schema.get_field_index("DEPTH")
    field = table.schema.field(at).with_metadata({FIELD_DESCRIPTION: "How deep the shaft was sunk"})
    world.put(table.cast(table.schema.set(at, field)))


def _key_spaces(world: World) -> None:
    path = world.catalog / "key_spaces.yaml"
    path.write_text(path.read_text() + "\n# another line\n")


def _catalogue_entry(world: World) -> None:
    path = sorted((world.catalog / "sources").rglob("*.yaml"))[0]
    path.write_text(path.read_text() + "\n# another line\n")


def _bounds(world: World) -> None:
    pytest.MonkeyPatch().setattr(trial, "BOUNDS", trial.BOUNDS + 1)


@pytest.mark.parametrize("change", [_described, _key_spaces, _catalogue_entry, _bounds])
def test_what_the_loop_reads_has_changed(
    world: World, monkeypatch: pytest.MonkeyPatch, change: Callable[[World], None]
) -> None:
    world.unify()
    seen = _spy(monkeypatch)
    world.unify()
    assert not seen
    with monkeypatch.context() as patched:
        if change is _bounds:
            patched.setattr(loop, "BOUNDS", trial.BOUNDS + 1)
        else:
            change(world)
        world.unify()
    assert len(seen) == 1


def test_an_edit_made_during_a_run_counts_as_new(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    settle = loop.settle

    def edited(*given: Any, **said: Any) -> Any:
        _key_spaces(world)
        return settle(*given, **said)

    with monkeypatch.context() as patched:
        patched.setattr(loop, "settle", edited)
        world.unify()
    seen = _spy(monkeypatch)
    world.unify()
    world.unify()
    assert len(seen) == 1


def test_the_retry_is_given_what_the_answers_mean_and_the_golden_facts(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = _spy(monkeypatch)
    world.unify()
    assert seen[0]["meant"] and seen[0]["golden"] is loop.GOLDEN


def test_the_loop_runs_in_a_process_of_its_own(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []

    def apart(fn: Callable[..., Any], *given: Any) -> tuple[Any, int]:
        ran.append(fn.__name__)
        return fn(*given), 0

    monkeypatch.setattr(loop, "in_child", apart)
    world.unify()
    assert ran == ["_looped"]


def test_a_fault_of_the_run_changes_no_row_and_exits_1(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object, **__: object) -> pa.Table:
        raise duckdb.OutOfMemoryException("no room")

    monkeypatch.setattr(loop, "settle", broken)
    found = world.run("unify")
    assert found.exit_code == 1 and "OutOfMemoryException" in found.output
    assert not (world.catalog / CHANGES).exists() and not (world.work / LAYER / "statement").exists()


def test_a_word_that_no_person_has_said_leaves_out_its_column_alone(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    left: list[Any] = []

    def watched(opening: Any, catalog: Any, left_out: Any = ()) -> dict[str, Score]:
        left.extend(left_out)
        return scores(opening, catalog, left_out)

    monkeypatch.setattr(loop, "scores", watched)
    world.unify()
    assert left and all("." in name for name in left)


def test_a_source_that_cannot_be_decoded_is_said_with_its_reason(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(*_: object, **__: object) -> None:
        raise FileNotFoundError(2, "No such file or directory", "mdb-tables")

    monkeypatch.setattr(command, "build", broken)
    found = world.run("unify")
    assert found.exit_code == 1 and "mdb-tables" in found.output
