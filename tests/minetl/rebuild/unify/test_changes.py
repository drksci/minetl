"""The rows of `change`, and the vocabulary they give over the file (`openspec/changes/unify-layer`, task 2.4a)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from minetl.contracts.errors import ContractError
from minetl.contracts.rows import row_faults
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin, UnifyTable
from minetl.unify.changes import (
    CHANGE_SCHEMA,
    Change,
    Laid,
    lay,
    list_subject,
    property_subject,
    read,
    table_of,
    term_subject,
    write,
)
from minetl.unify.choose import STATEMENT_SCHEMA
from minetl.unify.kinds import kind_schema, kind_table
from minetl.unify.model import load

pytestmark = pytest.mark.fast

CATALOG = Path(__file__).parents[4] / "catalog"
FILE = CATALOG / "unify" / "minetl.yaml"


def _row(id: str, subject: str, after: Any = None, **said: Any) -> Change:
    given = {
        "id": id,
        "at": "2027-01-01T00:00:00+00:00",
        "run": "run-1",
        "operation": ChangeOperation.ADD,
        "subject": subject,
        "after": None if after is None else after if isinstance(after, str) else json.dumps(after),
        "reason": "A source states it.",
        "evidence": '{"columns": 1}',
        "origin": MappingOrigin.INFERRED,
        "author": "a model",
        "state": ChangeState.APPLIED,
    }
    return Change.model_validate(given | said)


def _vocabulary(tmp_path: Path) -> Path:
    file = tmp_path / "v.yaml"
    site = {
        "attributes": {
            "name": {"range": "string"},
            "paint": {"range": "colour"},
        }
    }
    body: dict[str, Any] = {
        "id": "urn:t",
        "name": "t",
        "imports": ["linkml:types"],
        "classes": {"site": site},
        "enums": {"colour": {"permissible_values": {"RED": {}}}},
    }
    file.write_text(yaml.safe_dump(body))
    return file


def _depth(id: str = "a", **said: Any) -> Change:
    after = {"range": "float", "unit": {"ucum_code": "m"}, "description": "How deep."}
    return _row(id, property_subject("site", "shaft_depth_m"), after, **said)


def _kind_columns(laid: Laid) -> list[str]:
    return kind_schema(laid.ontology, "site").names


def test_a_property_added_by_an_applied_row_has_its_column(tmp_path: Path) -> None:
    before = FILE.read_bytes()
    laid = lay(FILE, [_depth()])
    assert laid.refused == ()
    assert {"shaft_depth_m", "shaft_depth_m_qualifier", "shaft_depth_m_missing"} <= set(_kind_columns(laid))
    assert "shaft_depth_m" not in load(FILE).classes["site"].attributes
    assert FILE.read_bytes() == before


def test_the_built_table_has_the_column() -> None:
    none = STATEMENT_SCHEMA.empty_table()
    with duckdb.connect() as con:
        built = kind_table(
            con, lay(FILE, [_depth()]).ontology, "site", statements=none, members=[], targets=[], cells=[]
        ).read_all()
    assert "shaft_depth_m" in built.column_names


def test_a_term_added_is_accepted(tmp_path: Path) -> None:
    rows = [_row("a", term_subject("colour", "BLUE.2"), {"title": "Blue"})]
    laid = lay(_vocabulary(tmp_path), rows)
    assert laid.refused == ()
    assert list(laid.ontology.enums["colour"].permissible_values) == ["RED", "BLUE.2"]


@pytest.mark.parametrize("state", [s for s in ChangeState if s is not ChangeState.APPLIED])
def test_a_row_not_applied_changes_nothing(tmp_path: Path, state: ChangeState) -> None:
    file = _vocabulary(tmp_path)
    assert lay(file, [_depth(state=state)]) == Laid(load(file), ())


def test_a_mapping_is_no_part_of_the_vocabulary(tmp_path: Path) -> None:
    file = _vocabulary(tmp_path)
    row = _row("m", "xx_a_b:t.DEPTH", "anything", operation=ChangeOperation.MAP)
    assert lay(file, [row]) == Laid(load(file), ())


def test_a_change_that_an_applied_undo_reverses_is_left_out(tmp_path: Path) -> None:
    file = _vocabulary(tmp_path)
    undo = _row("u", property_subject("site", "shaft_depth_m"), operation=ChangeOperation.UNDO, reverses="a")
    assert lay(file, [_depth(), undo]) == Laid(load(file), ())


@pytest.mark.parametrize(
    ("subject", "after", "why"),
    [
        (property_subject("site", "name"), {}, "is there already"),
        (property_subject("shed", "depth_m"), {}, "no kind `shed`"),
        (property_subject("site", "Depth M"), {}, "snake case"),
        (property_subject("site", "shade"), {"range": "shade"}, "range `shade`"),
        (property_subject("site", "depth"), {"range": "string", "unit": {"ucum_code": "m"}}, "a unit, and no number"),
        (property_subject("site", "depth"), {"chose": "largest"}, "chose"),
        (property_subject("site", "name_missing"), {}, "two columns named `name_missing`"),
        (property_subject("site", "deep"), {"annotations": {"applies": "paint IN ('BLUE')"}}, "names no term"),
        (property_subject("site", "deep"), '{"range": "float", "range": "string"}', "given twice: range"),
        (property_subject("site", "deep"), None, "no definition"),
        (property_subject("site", "deep"), "{", "Expecting"),
        (term_subject("colour", "RED"), {}, "is there already"),
        (term_subject("shade", "RED"), {}, "no list `shade`"),
        (list_subject("colour"), {"permissible_values": {}}, "is there already"),
        ("site.depth", {}, "names no property, term or list"),
    ],
)
def test_a_row_that_breaks_the_vocabulary_is_refused(tmp_path: Path, subject: str, after: Any, why: str) -> None:
    file = _vocabulary(tmp_path)
    laid = lay(file, [_row("bad", subject, after)])
    assert [r.id for r in laid.refused] == ["bad"]
    assert why in laid.refused[0].reason
    assert laid.ontology == load(file)


@pytest.mark.parametrize("operation", ["rename", "merge", "split", "restructure", "choose"])
def test_an_operation_that_is_not_built_is_refused_and_said(tmp_path: Path, operation: str) -> None:
    file = _vocabulary(tmp_path)
    laid = lay(file, [_row("r", property_subject("site", "name"), {}, operation=operation)])
    assert laid.ontology == load(file)
    assert operation in laid.refused[0].reason


def test_the_rows_around_a_refused_one_stand(tmp_path: Path) -> None:
    rows = [
        _depth("a"),
        _row("b", property_subject("site", "shade"), {"range": "shade"}),
        _row("c", term_subject("colour", "BLUE"), {}),
    ]
    laid = lay(_vocabulary(tmp_path), rows)
    assert [r.id for r in laid.refused] == ["b"]
    assert "shaft_depth_m" in laid.ontology.classes["site"].attributes
    assert "BLUE" in laid.ontology.enums["colour"].permissible_values


def _with_its_list(**said: Any) -> list[Change]:
    """A property and, after it by id, the list it ranges over."""
    return [
        _row("a", property_subject("site", "shade"), {"range": "shade"}, **said),
        _row("b", list_subject("shade"), {"permissible_values": {"DARK": {}}}),
    ]


def test_the_rows_of_a_run_may_name_one_another_in_any_order(tmp_path: Path) -> None:
    bad = _row("c", term_subject("colour", "RED"), {})
    for rows in (_with_its_list(), [*_with_its_list(), bad]):
        laid = lay(_vocabulary(tmp_path), rows)
        assert [r.id for r in laid.refused] == [r.id for r in rows[2:]]
        assert "shade" in laid.ontology.classes["site"].attributes


def test_a_row_cannot_name_what_a_later_run_adds(tmp_path: Path) -> None:
    early, late = _with_its_list()
    later = late.model_copy(update={"run": "run-2", "at": "2027-01-02T00:00:00+00:00"})
    laid = lay(_vocabulary(tmp_path), [later, early])
    assert [r.id for r in laid.refused] == ["a"]
    assert "shade" in laid.ontology.enums


def test_the_first_of_two_runs_wins_whatever_their_ids(tmp_path: Path) -> None:
    subject = term_subject("colour", "BLUE")
    first = _row("z", subject, {"title": "First"}, at="2027-01-01T10:00:00+10:00")
    second = _row("a", subject, {"title": "Second"}, at="2027-01-01T05:00:00+00:00", run="run-0")
    laid = lay(_vocabulary(tmp_path), [second, first])
    assert laid.ontology.enums["colour"].permissible_values["BLUE"].title == "First"
    assert [r.id for r in laid.refused] == ["a"]


def test_a_row_not_applied_moves_no_run(tmp_path: Path) -> None:
    subject = term_subject("colour", "BLUE")
    first = _row("a", subject, {"title": "First"}, at="2027-01-02T00:00:00+00:00")
    second = _row("b", subject, {"title": "Second"}, at="2027-01-03T00:00:00+00:00", run="run-2")
    waiting = _row("c", subject, {}, run="run-2", state=ChangeState.WAITING)
    file = _vocabulary(tmp_path)
    assert lay(file, [first, second, waiting]).ontology == lay(file, [first, second]).ontology


def test_the_order_of_the_input_does_not_matter(tmp_path: Path) -> None:
    rows = [*_with_its_list(), _depth("d"), _row("e", term_subject("shade", "PALE"), {})]
    file = _vocabulary(tmp_path)
    one, other = lay(file, rows), lay(file, rows[::-1])
    assert one == other == lay(file, rows)
    assert list(one.ontology.classes["site"].attributes) == ["name", "paint", "shade", "shaft_depth_m"]
    assert list(other.ontology.classes["site"].attributes) == list(one.ontology.classes["site"].attributes)


def test_written_and_read_again_gives_the_same_rows_and_bytes(tmp_path: Path) -> None:
    rows = [
        _depth("b", commit="c0ffee", before="x", trial="{}", profile="p", state=ChangeState.WAITING),
        _row("a", "xx", operation=ChangeOperation.UNDO, reverses="b"),
    ]
    one, two = tmp_path / "one.parquet", tmp_path / "two.parquet"
    write(rows, one)
    again = read(one)
    assert again == (rows[1], rows[0])
    write(again[::-1], two)
    assert one.read_bytes() == two.read_bytes()


def test_the_columns_are_those_of_the_contract(tmp_path: Path) -> None:
    schema = json.loads((Path(load.__code__.co_filename).parents[1] / "contracts/schemas/change.json").read_text())
    common = {"row_hash", "source", "licence", "producer", "producer_version", "input_hash"}
    assert set(CHANGE_SCHEMA.names) == set(schema["properties"]) - common
    stamp = {"row_hash": "0" * 64, "producer": "unify", "producer_version": 1, "input_hash": "0" * 64}
    rows = [{**dict.fromkeys(common), **row, **stamp} for row in table_of([_depth()]).to_pylist()]
    assert row_faults(UnifyTable.CHANGE, list(rows[0]), rows) == []


def test_an_id_given_twice_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="given twice: a"):
        lay(_vocabulary(tmp_path), [_depth(), _depth()])


def test_a_time_without_a_zone_is_refused() -> None:
    with pytest.raises(ValueError, match="zone"):
        _depth(at="2027-01-01T00:00:00")
