"""`undo`: what no longer passes is taken back, and what was built on it is tried again
(`openspec/changes/unify-layer`, tasks 2.5 and 2.10)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin
from minetl.unify.changes import Change
from minetl.unify.columns import Column
from minetl.unify.gaps import GapKind, gaps, stale
from minetl.unify.trial import ENGINE, Bound, Inputs, Retried, Settled, build, live, retry
from rebuild.unify.test_trial import NOW, SOURCE, add, column, facts, inputs, names, proposal, read_statements, run

pytestmark = pytest.mark.fast

FEET = {"is": "depth", "unit": "[ft_i]"}


def _new(root: Path, name: str) -> Path:
    (root / name).mkdir()
    return root / name


def _retry(given: Inputs, done: Settled, changed: dict[str, str] | None = None, run_id: str = "again") -> Retried:
    return retry(given, done.rows, changed or {}, run_id, NOW)


def _undone(found: Retried) -> list[str]:
    return sorted(r.subject.rpartition(".")[2] for r in found.rows if r.operation is ChangeOperation.UNDO)


def _properties(given: Inputs, rows: list[Change]) -> set[str]:
    return {str(p) for p in read_statements(build(given, rows))["property"].to_pylist()}


def _feet(tmp_path: Path, metres: list[str], feet: list[str], **said: Any) -> tuple[Inputs, Settled]:
    """A depth that a person mapped, and another column taken for the same in feet."""
    given = inputs(tmp_path, {"DEPTH_M": metres, "DEPTH_FT": feet}, person={"DEPTH_M": {"is": "depth", "unit": "m"}})
    done = run(given, [column("DEPTH_FT", FEET, **said)])
    assert [r.state for r in done.rows] == [ChangeState.APPLIED]
    return given, done


def test_what_still_passes_is_left_as_it_is(tmp_path: Path) -> None:
    given, done = _feet(tmp_path, ["3.048"] * 4, ["10"] * 4)
    assert _retry(given, done) == Retried((), {}, frozenset())


def test_a_column_that_turns_from_feet_to_metres_is_undone(tmp_path: Path) -> None:
    _, done = _feet(tmp_path, ["3.048"] * 4, ["10"] * 4)
    given = inputs(
        _new(tmp_path, "now"),
        {"DEPTH_M": ["3.048"] * 4, "DEPTH_FT": ["3.048"] * 4},
        person={"DEPTH_M": {"is": "depth", "unit": "m"}},
    )
    found = _retry(given, done)
    [undo] = found.rows
    assert (undo.operation, undo.reverses, undo.author) == (ChangeOperation.UNDO, done.rows[0].id, ENGINE)
    assert (undo.origin, undo.state, undo.before) == (MappingOrigin.DERIVED, ChangeState.APPLIED, done.rows[0].after)
    assert Bound.CONTRADICTS in (undo.trial or "") and undo.at > done.rows[0].at
    assert live([*done.rows, *found.rows]) == []
    # an undo is never undone, and what it took back is not proposed again while the column is as it was
    assert _retry(given, Settled((*done.rows, *found.rows), done.layer), run_id="third").rows == ()
    again = run(given, [column("DEPTH_FT", FEET)], Settled((*done.rows, *found.rows), done.layer), "run-4")
    assert again.rows == ()


def test_a_persons_row_is_not_undone_and_is_said(tmp_path: Path) -> None:
    _, done = _feet(tmp_path, ["3.048"] * 4, ["10"] * 4, origin=MappingOrigin.CURATED, author="Alex Example")
    given = inputs(
        _new(tmp_path, "now"),
        {"DEPTH_M": ["3.048"] * 4, "DEPTH_FT": ["3.048"] * 4},
        person={"DEPTH_M": {"is": "depth", "unit": "m"}},
    )
    found = _retry(given, done)
    assert found.rows == () and list(found.persons) == [f"{SOURCE}:data.DEPTH_FT"]
    assert Bound.CONTRADICTS in found.persons[f"{SOURCE}:data.DEPTH_FT"]


def test_what_was_built_on_an_undone_property_is_undone_with_it(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NAME": names(3), "SHOE": ["a", "b", "c"]})
    done = run(given, [facts(), column("NAME", "name"), add("shoe", {"range": "string"}), column("SHOE", "shoe")])
    assert {r.state for r in done.rows} == {ChangeState.APPLIED}
    # the publisher fills the column no more: no source states the property
    later = inputs(_new(tmp_path, "now"), {"NAME": names(3), "SHOE": [None, None, None]})
    found = _retry(later, done)
    assert _undone(found) == ["SHOE", "shoe"]
    left = live([*done.rows, *found.rows])
    assert [r.subject for r in left] == [f"{SOURCE}:data", f"{SOURCE}:data.NAME"]
    assert not any("shoe" in (r.after or "") for r in left)
    assert _properties(later, [*done.rows, *found.rows]) == {"name"}


def test_an_undone_first_of_two_rows_of_one_name_does_not_revive_the_second(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"SHOE": ["a"]})
    second = add("shoe", {"range": "string", "title": "Another"})
    done = run(given, [facts(), add("shoe"), column("SHOE", "shoe")])
    done = run(given, [second], done, "run-2")
    [waits] = done.rows
    assert waits.state is ChangeState.WAITING
    stored = [*run(given, [facts(), add("shoe"), column("SHOE", "shoe")]).rows, waits]
    later = inputs(_new(tmp_path, "now"), {"SHOE": [None]})
    found = retry(later, stored, {}, "again", NOW)
    assert _undone(found) == ["SHOE", "shoe"]
    assert [r.subject for r in live([*stored, *found.rows])] == [f"{SOURCE}:data"]
    assert "shoe" not in build(later, [*stored, *found.rows]).ontology.classes["site"].attributes


def test_a_column_that_is_gone_takes_its_row_with_it(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NAME": names(2), "DEPTH": ["1", "2"]})
    done = run(given, [facts(), column("NAME", "name"), column("DEPTH", "depth")])
    later = inputs(_new(tmp_path, "now"), {"NAME": names(2)})
    found = _retry(later, done)
    assert _undone(found) == ["DEPTH"]
    assert _properties(later, [*done.rows, *found.rows]) == {"name"}


def _columns(types: dict[str, str]) -> list[Column]:
    return [
        Column(SOURCE, "data", name, {"type": type_, "alias": None, "description": None, "unit": None}, ())
        for name, type_ in types.items()
    ]


def test_a_column_that_turns_from_a_number_to_text_is_a_gap_and_is_tried(tmp_path: Path) -> None:
    was, now = _columns({"ID": "string", "DEPTH": "double"}), _columns({"ID": "string", "DEPTH": "string"})
    given = inputs(tmp_path, {"DEPTH": [1.0, 2.0]})
    done = run(given, [facts(), column("DEPTH", "depth", profile=was[1].key)])
    assert stale(live(done.rows), was) == []
    [changed] = stale(live(done.rows), now)
    assert (changed.column, changed.profile) == ("DEPTH", now[1].key)
    later = inputs(_new(tmp_path, "now"), {"DEPTH": ["deep", "shallow"]})
    layer = build(later, [])
    assert next((g.kind, g.column) for g in gaps(later.tables, layer, None, changed=[changed])) == (
        GapKind.CHANGED,
        "DEPTH",
    )
    found = retry(later, done.rows, {changed.row: now[1].key}, "again", NOW)
    assert _undone(found) == ["DEPTH"] and len(found.rows) == 1


def test_a_row_that_passes_on_a_changed_column_is_written_again_with_its_profile(tmp_path: Path) -> None:
    was, now = _columns({"ID": "string", "DEPTH": "double"}), _columns({"ID": "string", "DEPTH": "string"})
    given = inputs(tmp_path, {"DEPTH": [1.0, 2.0]})
    done = run(given, [facts(), column("DEPTH", "depth", profile=was[1].key)])
    later = inputs(_new(tmp_path, "now"), {"DEPTH": ["1", "2"]})
    [changed] = stale(live(done.rows), now)
    found = retry(later, done.rows, {changed.row: now[1].key}, "again", NOW)
    [row] = found.rows
    assert (row.operation, row.state, row.profile) == (ChangeOperation.MAP, ChangeState.APPLIED, now[1].key)
    assert stale(live([*done.rows, *found.rows]), now) == []


def test_an_add_that_was_undone_can_be_proposed_when_its_column_changes(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"SHOE": ["a"]})
    done = run(given, [facts(), add("shoe"), column("SHOE", "shoe")])
    later = inputs(_new(tmp_path, "now"), {"SHOE": [None]})
    stored = (*done.rows, *_retry(later, done).rows)
    back = inputs(_new(tmp_path, "back"), {"SHOE": ["a"]})
    again = run(
        back, [add("shoe", profile="new"), column("SHOE", "shoe", profile="new")], Settled(stored, done.layer), "run-3"
    )
    assert [r.state for r in again.rows] == [ChangeState.APPLIED] * 2


def test_a_row_of_no_stored_table_is_left_alone(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"DEPTH": ["1"]})
    done = run(given, [facts(), column("DEPTH", "depth")])
    other = proposal("xx_other:data.DEPTH", {"is": "depth"})
    stored = [*done.rows, done.rows[1].model_copy(update={"id": "x", "subject": other.subject})]
    assert retry(given, stored, {}, "again", NOW).rows == ()
