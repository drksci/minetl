"""`trial` and `settle` for `map` and `add` (`openspec/changes/unify-layer`, task 2.4b)."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.errors import ContractError
from minetl.contracts.metadata import META_FETCHED
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin
from minetl.unify.changes import in_order, list_subject, property_subject, read, write
from minetl.unify.map import map_table
from minetl.unify.trial import Bound, Inputs, Layer, Proposal, Settled, Table, build, settle
from minetl.unify.wording import claims

pytestmark = pytest.mark.fast

SOURCE = "xx_example"
NOW = datetime(2027, 1, 1, tzinfo=UTC)
VOCABULARY: dict[str, Any] = {
    "id": "urn:t",
    "name": "t",
    "imports": ["linkml:types"],
    "types": {"name": {"typeof": "string"}},
    "enums": {
        "status": {"permissible_values": {"REHABILITATED": {"annotations": {"judgement": True}}, "PROSPECT": {}}}
    },
    "classes": {
        "site": {
            "attributes": {
                "name": {"range": "name"},
                "depth": {"range": "decimal", "unit": {"ucum_code": "m"}},
                "length": {"range": "decimal"},
                "note": {"range": "string"},
                "remark": {"range": "string"},
                "status": {"range": "status"},
                "tags": {"range": "string", "annotations": {"choose": "every"}},
            }
        }
    },
}
FACTS = {"blocks": [{"record": {"kind": "site", "key_space": SOURCE, "key": "ID"}}]}


def names(rows: int) -> list[str]:
    """What a column taken as `name` holds: it has to read as names (design section 5)."""
    return [f"Mine {i}" for i in range(rows)]


def inputs(tmp_path: Path, columns: dict[str, Any], person: dict[str, Any] | None = None, **said: Any) -> Inputs:
    """One stored table, `data`, and the person's mapping of `person`'s columns."""
    file = tmp_path / "v.yaml"
    file.write_text(yaml.safe_dump(VOCABULARY))
    rows = len(next(iter(columns.values())))
    part = tmp_path / "part.parquet"
    stored = pa.table({"ID": [str(i) for i in range(rows)], **columns, SOURCE_ROW_HASH: [f"r{i}" for i in range(rows)]})
    pq.write_table(stored.replace_schema_metadata({META_FETCHED: "2026-12-01T00:00:00+00:00"}), part)
    if person is not None:
        person = {name: {"is": "depth", "unit": "m"} if row == "depth" else row for name, row in person.items()}
        folder = tmp_path / "catalog" / "mappings" / SOURCE
        folder.mkdir(parents=True)
        block = FACTS["blocks"][0] | {"columns": person}
        unjudged = {name: "not_understood" for name in columns if name not in person}
        (folder / "mapping.yaml").write_text(yaml.safe_dump({"data": {"blocks": [block], "aside": unjudged}}))
    table = Table(SOURCE, "data", (part,), "CC-BY-4.0")
    given: dict[str, Any] = {"map_table": map_table, "work": tmp_path / "work", "precision": {"a model": 1.0}} | said
    return Inputs(file=file, catalog=tmp_path / "catalog", tables=(table,), **given)


def proposal(subject: str, after: Any, operation: ChangeOperation = ChangeOperation.MAP, **said: Any) -> Proposal:
    given = {
        "operation": operation,
        "subject": subject,
        "after": after if isinstance(after, str) else json.dumps(after),
        "reason": "A source states it.",
        "evidence": "{}",
        "origin": MappingOrigin.INFERRED,
        "author": "a model",
    }
    return Proposal.model_validate(given | said)


def facts() -> Proposal:
    return proposal(f"{SOURCE}:data", FACTS)


def column(name: str, is_: str | dict[str, Any], **said: Any) -> Proposal:
    row = is_ if isinstance(is_, dict) else {"is": is_} | ({"unit": "m"} if is_ == "depth" else {})
    return proposal(f"{SOURCE}:data.{name}", row, **said)


def add(name: str, definition: dict[str, Any] | None = None, **said: Any) -> Proposal:
    definition = {"range": "string"} if definition is None else definition
    return proposal(property_subject("site", name), definition, ChangeOperation.ADD, **said)


def run(given: Inputs, proposals: Sequence[Proposal], stored: Settled | None = None, id: str = "run-1") -> Settled:
    return settle(proposals, inputs=given, stored=() if stored is None else stored.rows, run=id, now=NOW)


def states(done: Settled) -> list[tuple[str, ChangeState]]:
    return [(r.subject.rpartition(".")[2], r.state) for r in done.rows]


def figures(done: Settled, subject: str) -> dict[str, Any]:
    [row] = [r for r in done.rows if r.subject.endswith(subject)]
    assert row.trial is not None
    return json.loads(row.trial)


def failed(done: Settled, subject: str) -> list[str]:
    return [f["bound"] for f in figures(done, subject).get("failed", [])]


def read_statements(layer: Layer) -> pa.Table:
    return pq.read_table(layer.statements[SOURCE, "data"])


def statements(done: Settled) -> pa.Table:
    return read_statements(done.layer)


def test_a_new_table_is_mapped_and_its_figures_are_in_each_row(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NAME": names(2), "DEPTH": ["1", "2"]})
    done = run(given, [facts(), column("NAME", "name"), column("DEPTH", "depth")])
    assert [state for _, state in states(done)] == [ChangeState.APPLIED] * 3
    assert statements(done).num_rows == 4
    assert set(statements(done)["mapping_origin"].to_pylist()) == {MappingOrigin.INFERRED}
    found = figures(done, ".DEPTH")
    assert (found["lost"], found["moved"], found["shown"], found["things"]) == (0, 0, {SOURCE: 0}, {SOURCE: 2})
    assert found["columns"][f"{SOURCE}:data.DEPTH"] == {
        "statements": 2,
        "invalid": 0,
        "filled": 2,
        "both": 0,
        "differ": 0,
    }


@pytest.mark.parametrize(("bad", "state"), [(1, ChangeState.APPLIED), (2, ChangeState.WAITING)])
def test_a_column_of_which_too_little_parses_waits(tmp_path: Path, bad: int, state: ChangeState) -> None:
    given = inputs(tmp_path, {"NAME": names(50), "DEPTH": ["x"] * bad + ["1"] * (50 - bad)})
    done = run(given, [facts(), column("NAME", "name"), column("DEPTH", "depth")])
    assert states(done)[1:] == [("NAME", ChangeState.APPLIED), ("DEPTH", state)]
    assert failed(done, ".DEPTH") == ([] if state is ChangeState.APPLIED else [Bound.PARSED])


@pytest.mark.parametrize(("filled", "state"), [(1, ChangeState.APPLIED), (2, ChangeState.WAITING)])
def test_a_replacement_that_changes_a_shown_value_on_too_many_things_waits(
    tmp_path: Path, filled: int, state: ChangeState
) -> None:
    notes = ["x"] * filled + [None] * (1000 - filled)
    given = inputs(tmp_path, {"NAME": names(1000), "NOTE": notes})
    first = run(given, [facts(), column("NAME", "name"), column("NOTE", "note")])
    done = run(given, [column("NOTE", "remark")], first, "run-2")
    assert states(done) == [("NOTE", state)]
    assert figures(done, ".NOTE")["shown"] == {SOURCE: filled}
    assert failed(done, ".NOTE") == ([] if state is ChangeState.APPLIED else [Bound.SHOWN])
    assert done.rows[0].before == '{"is":["note"]}'


@pytest.mark.parametrize(("differing", "state"), [(1, ChangeState.APPLIED), (2, ChangeState.WAITING)])
def test_a_column_that_contradicts_a_persons_waits(tmp_path: Path, differing: int, state: ChangeState) -> None:
    other = ["9"] * differing + ["1"] * (20 - differing)
    given = inputs(tmp_path, {"DEPTH": ["1"] * 20, "OTHER": other}, person={"DEPTH": "depth"})
    done = run(given, [column("OTHER", "depth")])
    assert states(done) == [("OTHER", state)]
    found = figures(done, ".OTHER")["columns"][f"{SOURCE}:data.OTHER"]
    assert (found["both"], found["differ"]) == (20, differing)
    assert failed(done, ".OTHER") == ([] if state is ChangeState.APPLIED else [Bound.CONTRADICTS])


def test_two_columns_that_each_pass_and_contradict_each_other_are_not_both_applied(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"A": ["1", "2"], "B": ["3", "4"]})
    for name in ("A", "B"):
        assert states(run(given, [facts(), column(name, "depth")]))[1] == (name, ChangeState.APPLIED)
    done = run(given, [facts(), column("A", "depth"), column("B", "depth")])
    assert states(done)[1:] == [("A", ChangeState.WAITING), ("B", ChangeState.WAITING)]
    assert failed(done, ".B") == [Bound.CONTRADICTS]


def test_a_persons_row_stands(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"DEPTH": ["1"]}, person={"DEPTH": "depth"})
    done = run(given, [column("DEPTH", "note")])
    assert states(done) == [("DEPTH", ChangeState.WAITING)]
    assert failed(done, ".DEPTH") == [Bound.PERSON]


def test_a_mapping_that_loses_meaning_waits(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"]})
    first = run(given, [facts(), column("NOTE", "note")])
    done = run(given, [column("NOTE", {"by": "code"})], first, "run-2")
    assert states(done) == [("NOTE", ChangeState.WAITING)]
    assert Bound.COVERAGE in failed(done, ".NOTE")


@pytest.mark.parametrize("subject", [("NOTE", "no_such"), ("ABSENT", "note")])
def test_a_column_that_the_table_cannot_be_built_with_waits_and_the_rest_go_live(
    tmp_path: Path, subject: tuple[str, str]
) -> None:
    given = inputs(tmp_path, {"NAME": names(1), "NOTE": ["x"]})
    done = run(given, [facts(), column("NAME", "name"), column(*subject)])
    assert states(done)[1:] == [("NAME", ChangeState.APPLIED), (subject[0], ChangeState.WAITING)]
    assert failed(done, subject[0]) == [Bound.FITS]


def test_a_golden_fact_that_would_no_longer_hold_stops_a_change(tmp_path: Path) -> None:
    def golden(statements: Mapping[tuple[str, str], Path]) -> list[str]:
        found = pq.read_table(statements[SOURCE, "data"])["property"].to_pylist()
        return ["no note"] if "note" in found else []

    given = inputs(tmp_path, {"NAME": names(1), "NOTE": ["x"]}, golden=golden)
    done = run(given, [facts(), column("NAME", "name"), column("NOTE", "note")])
    assert states(done)[1:] == [("NAME", ChangeState.APPLIED), ("NOTE", ChangeState.WAITING)]
    assert failed(done, ".NOTE") == [Bound.GOLDEN]


def test_an_added_property_goes_live_with_the_column_that_states_it(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"HUE": ["red"]})
    done = run(given, [facts(), add("hue"), column("HUE", "hue")])
    assert [state for _, state in states(done)] == [ChangeState.APPLIED] * 3
    assert "hue" in done.layer.ontology.classes["site"].attributes
    assert statements(done)["property"].to_pylist() == ["hue"]


def test_an_addition_that_no_source_states_waits(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"HUE": ["x"] * 2})
    listed = proposal(list_subject("hues"), {"permissible_values": {"RED": {}}}, ChangeOperation.ADD)
    done = run(given, [add("hue"), listed])
    assert [state for _, state in states(done)] == [ChangeState.WAITING] * 2
    assert failed(done, "hue") == [Bound.STATED]
    assert "hue" not in done.layer.ontology.classes["site"].attributes


def test_an_addition_that_takes_values_that_had_a_meaning_waits(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"]})
    first = run(given, [facts(), column("NOTE", "note")])
    done = run(given, [add("hue"), column("NOTE", "hue")], first, "run-2")
    assert not done.layer.faults
    assert [state for _, state in states(done)] == [ChangeState.WAITING] * 2
    assert figures(done, ".NOTE")["moved"] == 1
    assert Bound.MOVED in failed(done, ".NOTE")
    assert Bound.MOVED in failed(done, "hue")
    assert statements(done).equals(statements(first))


def test_a_name_that_is_there_cannot_be_added(tmp_path: Path) -> None:
    done = run(inputs(tmp_path, {"A": ["x"]}), [add("note")])
    assert states(done) == [("note", ChangeState.WAITING)]
    assert failed(done, "note") == [Bound.LAYS]


CLAIMING = [
    "The mine is open.",
    "Safe to walk in.",
    "It is unsafe.",
    "Public access is allowed.",
    "An accessible adit.",
    "Visitors welcome.",
    "You can enter.",
    "Hazard-free.",
    "Reopened in 1990.",
]


def _listed(said: str) -> Proposal:
    listed = {"permissible_values": {"RED": {"description": said}}}
    return proposal(list_subject("hues"), listed, ChangeOperation.ADD)


FIELDS: list[Callable[[str], Proposal]] = [
    lambda said: add("hue", reason=said),
    lambda said: add("hue", {"range": "string", "title": said}),
    lambda said: add("hue", {"range": "string", "description": said}),
    lambda said: add("hue", {"range": "string", "aliases": [said]}),
    _listed,
    lambda said: column("A", {"is": "note"}, reason=said),
    lambda said: proposal(f"{SOURCE}:data", {"blocks": [FACTS["blocks"][0] | {"constant": {"note": said}}]}),
]


@pytest.mark.parametrize("said", CLAIMING)
@pytest.mark.parametrize("where", FIELDS)
def test_wording_that_says_a_mine_is_open_safe_or_accessible_is_refused(
    tmp_path: Path, where: Callable[[str], Proposal], said: str
) -> None:
    done = run(inputs(tmp_path, {"A": ["x"]}), [where(said)])
    [row] = done.rows
    assert row.state is ChangeState.REFUSED
    assert row.trial is not None
    assert [f["bound"] for f in json.loads(row.trial)["failed"]] == [Bound.WORDING]
    assert said not in str(row.model_dump())  # the row is published


@pytest.mark.parametrize("name", ["is_open", "safe_entry", "public_access"])
def test_a_name_is_read_as_words(tmp_path: Path, name: str) -> None:
    done = run(inputs(tmp_path, {"A": ["x"]}), [add(name)])
    assert bounds(done) == [Bound.WORDING]


@pytest.mark.parametrize("said", ["An open cut.", "The open pit.", "A safety fuse.", "The access shaft.", "open_pit"])
def test_mining_words_are_let_through(said: str) -> None:
    assert not claims(said)


def test_only_a_person_may_report_the_publisher_and_text_is_bounded(tmp_path: Path) -> None:
    said = "The publisher records whether it is open."
    given = inputs(tmp_path, {"A": ["x"]})
    by_person = {"origin": MappingOrigin.CURATED}
    for n, (row, bound) in enumerate(
        [
            (add("hue", {"range": "string", "description": said}), Bound.WORDING),
            (add("hue", {"range": "string", "description": said}, **by_person), None),
            (add("hue", {"range": "string", "description": "x" * 501}), Bound.WORDING),
            (add("hue", reason="x" * 301), Bound.WORDING),
            (add("h" * 65), Bound.WORDING),
        ]
    ):
        done = run(given, [row], id=f"run-{n}")
        assert failed(done, done.rows[0].subject) == ([] if bound is None else [bound])


@pytest.mark.parametrize("mark", ["judgement", "pinned"])
def test_only_a_person_marks_a_judgement_or_a_pin(tmp_path: Path, mark: str) -> None:
    definition = {"permissible_values": {"RED": {"annotations": {mark: True}}}}
    given = inputs(tmp_path, {"A": ["x"]})
    for origin, bounds_ in ((MappingOrigin.INFERRED, [Bound.BARRED]), (MappingOrigin.CURATED, [])):
        row = proposal(list_subject("hues"), definition, ChangeOperation.ADD, origin=origin)
        assert failed(run(given, [row]), "hues") == bounds_
    pinned = add("hue", {"range": "string", "annotations": {mark: "yes"}})
    assert failed(run(given, [pinned]), "hue") == [Bound.BARRED]


@pytest.mark.parametrize(
    "operation", [o for o in ChangeOperation if o not in (ChangeOperation.MAP, ChangeOperation.ADD)]
)
def test_the_other_operations_are_refused(tmp_path: Path, operation: ChangeOperation) -> None:
    done = run(inputs(tmp_path, {"A": ["x"]}), [proposal("classes.site.attributes.note", {}, operation)])
    assert states(done) == [("note", ChangeState.REFUSED)]


def test_trying_twice_gives_the_same_rows_and_a_rebuild_decides_nothing_again(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"HUE": ["red"], "B": ["x"]})
    proposals = [facts(), add("hue"), column("HUE", "hue"), column("B", "no_such")]
    done = run(given, proposals)
    assert run(given, proposals).rows == done.rows
    write(done.rows, tmp_path / "change.parquet")
    kept = read(tmp_path / "change.parquet")
    assert kept == tuple(in_order(done.rows))
    again = build(given, kept)  # nothing of the trial is kept
    assert again.ontology == done.layer.ontology
    assert statements(done).equals(read_statements(again))
    assert run(given, proposals, done, "run-2").rows == ()


def test_a_rejected_change_leaves_the_vocabulary_and_the_tables_as_they_were(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"], "HUE": ["x"]}, person={"NOTE": "note"})
    before = build(given, ())
    done = run(given, [add("hue"), column("HUE", "no_such")])
    assert {state for _, state in states(done)} == {ChangeState.WAITING}
    assert done.layer.ontology == before.ontology
    assert done.layer.mappings == before.mappings
    assert statements(done).equals(read_statements(before))


def test_a_run_id_is_used_once_and_rows_are_later_than_those_stored(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"A": ["x"]})
    later = run(given, [add("is_open")])
    with pytest.raises(ContractError, match="used"):
        run(given, [add("hue")], later)
    second = settle([add("hue")], inputs=given, stored=later.rows, run="run-2", now=NOW - timedelta(days=1))
    assert datetime.fromisoformat(second.rows[0].at) > datetime.fromisoformat(later.rows[0].at)


def test_a_code_row_waits(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"]})
    done = run(given, [facts(), proposal(f"{SOURCE}:data.NOTE=x", {"term": "RED"})])
    assert states(done)[1][1] is ChangeState.WAITING
    assert [f["bound"] for f in json.loads(done.rows[1].trial or "")["failed"]] == [Bound.LAYS]


# --- what the review found ----------------------------------------------------------------------------------------


def bounds(done: Settled, n: int = 0) -> list[str]:
    return [f["bound"] for f in json.loads(done.rows[n].trial or "")["failed"]]


def test_a_column_inside_a_facts_row_is_bounded_like_any_other(tmp_path: Path) -> None:
    block = FACTS["blocks"][0] | {"columns": {"DEPTH": "depth"}}
    given = inputs(tmp_path, {"DEPTH": ["x", "y"]})
    done = run(given, [proposal(f"{SOURCE}:data", {"blocks": [block]})])
    assert bounds(done) == [Bound.PARSED]


@pytest.mark.parametrize(
    "block",
    [
        {"constant": {"status": "REHABILITATED"}},
        {"constant": {"status": "rehabilitated"}},
        {"columns": {"A": {"is": "note", "of": "status.REHABILITATED"}}},
    ],
)
def test_a_model_says_no_judgement_of_a_thing(tmp_path: Path, block: dict[str, Any]) -> None:
    given = inputs(tmp_path, {"A": ["x"]})
    done = run(given, [proposal(f"{SOURCE}:data", {"blocks": [FACTS["blocks"][0] | block]})])
    assert bounds(done) == [Bound.BARRED]
    assert done.rows[0].state is ChangeState.REFUSED


def test_another_unit_changes_what_is_shown(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"SIZE": ["3"] * 50})
    first = run(given, [facts(), column("SIZE", {"is": "length", "unit": "m"})])
    done = run(given, [column("SIZE", {"is": "length", "unit": "[ft_i]"})], first, "run-2")
    assert figures(done, ".SIZE")["shown"] == {SOURCE: 50}
    assert states(done) == [("SIZE", ChangeState.WAITING)]


@pytest.mark.parametrize(
    ("values", "row"),
    [(["x"] * 90 + ["y"], {"is": "note", "nothing": ["x"]}), ([None] * 3, {"is": "note"})],
)
def test_a_column_is_judged_by_its_filled_cells(tmp_path: Path, values: list[Any], row: dict[str, Any]) -> None:
    given = inputs(tmp_path, {"NOTE": pa.array(values, pa.string()), "NAME": names(len(values))})
    done = run(given, [facts(), column("NAME", "name"), column("NOTE", row)])
    assert states(done)[2] == ("NOTE", ChangeState.WAITING)
    assert failed(done, ".NOTE") == [Bound.PARSED]


def test_a_column_is_held_against_every_live_column(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"A": ["1", "2"], "B": ["3", "4"]})
    first = run(given, [facts(), column("A", "depth")])
    done = run(given, [column("B", "depth")], first, "run-2")
    assert states(done) == [("B", ChangeState.WAITING)]
    assert Bound.CONTRADICTS in failed(done, ".B")  # its values are metres too, so it would also change what is shown


CLAIM = "the mine is open"


@pytest.mark.parametrize(
    "row",
    [
        add("hue", evidence=json.dumps({"says": CLAIM})),
        add("hue", author=CLAIM),
        add("hue", profile=CLAIM),
        add(CLAIM),
        proposal(f"classes.{CLAIM}.attributes.hue", {}, ChangeOperation.ADD),
        proposal(f"{SOURCE}:data.{CLAIM}", {"is": "note"}),
        column("A", {"is": "note", "split": CLAIM}),
        proposal(f"{SOURCE}:data.A={CLAIM}", {"term": None}),
    ],
)
def test_every_text_of_a_row_is_checked_and_a_refused_one_says_little(tmp_path: Path, row: Proposal) -> None:
    done = run(inputs(tmp_path, {"A": ["x"]}), [row])
    [made] = done.rows
    assert bounds(done) == [Bound.WORDING]
    assert CLAIM not in str(made.model_dump())
    assert row.subject.startswith(made.subject)
    assert made.subject != row.subject


def test_a_publishers_own_names_and_words_are_let_through(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"public_access": ["Open"]})
    row = proposal(f"{SOURCE}:data.public_access=Open", {"term": None})
    done = run(given, [facts(), column("public_access", {"is": "note", "by": "label"}), row])
    assert [state for _, state in states(done)] == [ChangeState.APPLIED] * 3


@pytest.mark.parametrize(
    ("row", "bound"),
    [
        (proposal(f"{SOURCE}:data.A", "[" * 100_000 + "]" * 100_000), Bound.LAYS),
        (add("hue", {"range": "string", "annotations": {"from": ["note"], "expression": "note"}}), Bound.BARRED),
    ],
)
def test_a_row_that_could_end_the_run_is_a_failed_row(tmp_path: Path, row: Proposal, bound: Bound) -> None:
    done = run(inputs(tmp_path, {"A": ["x"]}), [row])
    assert bounds(done) == [bound]


def test_a_golden_check_that_raises_is_a_failed_row(tmp_path: Path) -> None:
    def golden(statements: Mapping[tuple[str, str], Path]) -> list[str]:
        raise RuntimeError("a fact that cannot be read")

    done = run(inputs(tmp_path, {"A": ["x"]}, golden=golden), [facts(), column("A", "note")])
    assert [state for _, state in states(done)] == [ChangeState.WAITING] * 2
    assert failed(done, ".A") == [Bound.GOLDEN]


PERSONS = {"origin": MappingOrigin.CURATED, "author": "Alex Example"}


def then(given: Inputs, stored: list[Any], proposals: Sequence[Proposal], id: str) -> Settled:
    done = settle(proposals, inputs=given, stored=tuple(stored), run=id, now=NOW)
    stored.extend(done.rows)
    return done


def test_a_persons_row_waits_only_if_it_cannot_be_laid_or_built(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"DEPTH": ["1"], "OTHER": ["x"]}, person={"DEPTH": "depth"})
    done = run(given, [column("DEPTH", "note", **PERSONS), column("OTHER", "depth", **PERSONS)])
    assert [state for _, state in states(done)] == [ChangeState.APPLIED] * 2


def test_a_person_may_say_again_what_was_said_and_take_it_back(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"A": ["x"]})
    stored: list[Any] = []
    then(given, stored, [facts(), column("A", "note", **PERSONS)], "r1")
    assert then(given, stored, [column("A", "note", **PERSONS)], "r2").rows == ()  # it stands
    assert states(then(given, stored, [column("A", "remark", **PERSONS)], "r3")) == [("A", ChangeState.APPLIED)]
    assert states(then(given, stored, [column("A", "note", **PERSONS)], "r4")) == [("A", ChangeState.APPLIED)]


def test_a_waiting_map_comes_back_with_the_add_that_it_names(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"HUE": ["red"]})
    stored: list[Any] = []
    then(given, stored, [facts(), column("HUE", "hue")], "r1")
    done = then(given, stored, [add("hue"), column("HUE", "hue")], "r2")
    assert [state for _, state in states(done)] == [ChangeState.APPLIED] * 2


def test_what_failed_comes_back_only_when_something_of_it_changes(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"DEPTH": ["x"], "A": ["y"]})
    stored: list[Any] = []
    proposals = [facts(), column("DEPTH", "depth"), add("is_open")]
    then(given, stored, proposals, "r1")
    assert then(given, stored, proposals, "r2").rows == ()
    changed = column("DEPTH", "depth", profile="another")
    assert states(then(given, stored, [changed], "r3")) == [("DEPTH", ChangeState.WAITING)]
    by_person = column("DEPTH", "depth", **PERSONS)
    assert states(then(given, stored, [by_person], "r4")) == [("DEPTH", ChangeState.APPLIED)]


@pytest.mark.parametrize("order", [("note", "remark"), ("remark", "note")])
def test_the_order_of_proposals_picks_no_winner(tmp_path: Path, order: tuple[str, str]) -> None:
    given = inputs(tmp_path, {"A": ["x"]})
    done = run(given, [facts(), *(column("A", name) for name in order)])
    assert [state for _, state in states(done)] == [ChangeState.APPLIED, ChangeState.WAITING, ChangeState.WAITING]


def test_an_add_is_shown_only_where_there_was_nothing(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"] + [None] * 999, "NAME": names(1000)})
    first = run(given, [facts(), column("NAME", "name"), column("NOTE", "note")])
    done = run(given, [add("hue"), column("NOTE", "hue")], first, "run-2")
    assert Bound.ADD_SHOWN in failed(done, ".NOTE")


def test_what_a_source_shows_adds_up_since_the_last_persons_row(tmp_path: Path) -> None:
    sparse = {"A": ["x"] + [None] * 999, "B": [None, "y"] + [None] * 998, "NAME": names(1000)}
    given = inputs(tmp_path, sparse)
    stored: list[Any] = []
    then(given, stored, [facts(), column("NAME", "name"), column("A", "note"), column("B", "note")], "r1")
    assert states(then(given, stored, [column("A", "remark")], "r2")) == [("A", ChangeState.APPLIED)]
    done = then(given, stored, [column("B", "remark")], "r3")
    assert failed(done, ".B") == [Bound.SHOWN]
    then(given, stored, [column("A", "note", **PERSONS)], "r4")
    assert states(then(given, stored, [column("B", "status")], "r5")) != []
    assert Bound.SHOWN not in failed(then(given, stored, [column("B", "name")], "r6"), ".B")


def test_more_values_of_a_property_that_keeps_every_one_change_nothing_shown(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"A": ["x"], "B": ["y"]})
    first = run(given, [facts(), column("A", "tags")])
    done = run(given, [column("B", "tags")], first, "run-2")
    assert states(done) == [("B", ChangeState.APPLIED)]
    assert figures(done, ".B")["shown"] == {SOURCE: 0}


def test_every_row_that_a_failure_names_is_dropped_at_once(tmp_path: Path) -> None:
    calls: list[str] = []

    def counted(*args: Any, **kwargs: Any) -> pa.Table:
        calls.append(kwargs["table"])
        return map_table(*args, **kwargs)

    given = inputs(tmp_path, {name: ["x"] for name in ("A", "B", "C")} | {"NAME": names(1)}, map_table=counted)
    run(given, [facts(), column("NAME", "name"), *(column(n, "depth") for n in ("A", "B", "C"))])
    assert len(calls) == 2  # as proposed, and without the three


def test_the_baseline_that_is_stored_is_not_built_again(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"A": ["x"]}, person={"A": "note"})
    stored = build(given, ()).statements

    def never(*args: Any, **kwargs: Any) -> pa.Table:
        raise AssertionError("the stored baseline is read")

    again = build(replace(given, map_table=never, baseline=stored), ())
    assert again.statements == stored


def test_only_what_a_row_of_a_model_said_is_stamped_as_its(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"A": ["x", "y"]}, person={"A": {"is": "status", "by": "label"}})
    done = run(given, [proposal(f"{SOURCE}:data.A=x", {"term": "PROSPECT", "vocabulary": "status"})])
    assert states(done) == [("A=x", ChangeState.APPLIED)]
    found = statements(done).to_pylist()
    assert {(s["said"], s["term"], s["mapping_origin"]) for s in found} == {
        ("x", "PROSPECT", MappingOrigin.INFERRED),
        ("y", f"{SOURCE}:y", MappingOrigin.CURATED),
    }


def test_a_code_row_of_a_model_may_not_give_a_judgement_term(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"A": ["x"]})
    row = proposal(f"{SOURCE}:data.A=x", {"term": "REHABILITATED", "vocabulary": "status"})
    done = run(given, [facts(), column("A", {"is": "status", "by": "label"}), row])
    assert bounds(done, 2) == [Bound.BARRED]


@pytest.mark.parametrize(
    ("said", "claimed"),
    [
        ("The mine is not closed.", True),
        ("There are no hazards.", True),
        ("Without any risk.", True),
        ("You can walk in.", True),
        ("\uff2f\uff50\uff45\uff4e to all.", True),  # full width
        ("Op\u00aden.", True),  # a soft hyphen
        ("Ópen.", True),
        ("Der Stollen ist offen.", True),
        ("Štola je přístupná.", True),
        ("Důl je otevřený.", True),
        ("La mina está abierta.", True),
        ("La mine est ouverte.", True),
        ("Sztolnia jest dostępna.", True),
        ("Штольня.", True),  # not Latin
        ("\u041epen.", True),  # a Cyrillic letter among Latin ones
        ("The publisher's word is «Штольня».", False),
        ("date_opened", False),
        ("The year it was first opened.", False),
        ("An access road.", False),
        ("A safety pillar.", False),
        ("An open file report.", False),
        ("The open cut and its access decline.", False),
        ("A mine opening.", False),
        ("Ore of 3 µg in a closed shaft.", False),
    ],
)
def test_the_first_filter_of_wording(said: str, claimed: bool) -> None:
    assert claims(said) is claimed


def _by_note(tmp_path: Path) -> Callable[[Layer], Path]:
    """A join under which the records that have one `note` are one thing."""

    def join(layer: Layer) -> Path:
        first: dict[str, str] = {}
        members: dict[str, str] = {}
        for row in sorted(read_statements(layer).to_pylist(), key=lambda r: r["record_id"]):
            if row["property"] == "note":
                members[row["record_id"]] = first.setdefault(row["text"], row["record_id"])
            else:
                members.setdefault(row["record_id"], row["record_id"])
        path = tmp_path / f"members-{len(list(tmp_path.glob('members-*')))}.parquet"
        pq.write_table(pa.table({"id": list(members), "thing_id": list(members.values())}), path)
        return path

    return join


@pytest.mark.parametrize(("pairs", "state"), [(1, ChangeState.APPLIED), (2, ChangeState.WAITING)])
def test_a_change_that_joins_too_many_things_waits(tmp_path: Path, pairs: int, state: ChangeState) -> None:
    notes = [f"n{i // 2}" if i < 2 * pairs else f"own{i}" for i in range(2000)]
    given = inputs(tmp_path, {"NAME": names(2000), "NOTE": notes}, join=_by_note(tmp_path))
    first = run(given, [facts(), column("NAME", "name")])
    done = run(given, [column("NOTE", "note")], first, "run-2")
    assert states(done) == [("NOTE", state)]
    found = figures(done, ".NOTE")
    assert (found["joined"], found["split"], found["membership"]) == (pairs, 0, {SOURCE: 2 * pairs})
    assert failed(done, ".NOTE") == ([] if state is ChangeState.APPLIED else [Bound.MEMBERSHIP])


def test_a_new_source_that_joins_anothers_things_is_bounded_by_them(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NAME": names(2000)})
    other = "xx_other"
    part = tmp_path / "other.parquet"
    stored = pa.table({"ID": ["0"], "NAME": ["Mine 0"], SOURCE_ROW_HASH: ["r0"]})
    pq.write_table(stored.replace_schema_metadata({META_FETCHED: "2026-12-01T00:00:00+00:00"}), part)

    def join(layer: Layer) -> Path:
        rows = [r for path in layer.statements.values() for r in pq.read_table(path).to_pylist()]
        mine = sorted({r["record_id"] for r in rows if r["source"] == SOURCE})
        members = {r: r for r in mine}
        if any(r["source"] == other for r in rows):  # the other source's record bridges ten pairs of things
            members |= {mine[2 * i + 1]: mine[2 * i] for i in range(10)}
        path = tmp_path / f"members-{len(list(tmp_path.glob('members-*')))}.parquet"
        pq.write_table(pa.table({"id": list(members), "thing_id": list(members.values())}), path)
        return path

    both = replace(given, tables=(*given.tables, Table(other, "data", (part,), "CC-BY-4.0")), join=join)
    first = run(both, [facts(), column("NAME", "name")])
    new = [
        proposal(f"{other}:data", FACTS),
        proposal(f"{other}:data.NAME", {"is": "name"}),
    ]
    done = run(both, new, first, "run-2")
    assert {state for _, state in states(done)} == {ChangeState.WAITING}
    assert Bound.MEMBERSHIP in failed(done, ".NAME")
