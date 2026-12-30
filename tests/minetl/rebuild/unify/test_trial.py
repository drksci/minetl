"""`trial` and `settle` for `map` and `add` (`openspec/changes/unify-layer`, task 2.4b), with a small stand-in for
`map_table`: each value of a column that a row gives a property is one statement."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts.errors import ContractError
from minetl.contracts.keys import record_id
from minetl.contracts.records import Erratum
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin, Origin
from minetl.unify.changes import list_subject, property_subject, read, write
from minetl.unify.choose import STATEMENT_SCHEMA
from minetl.unify.mapping import SourceMapping
from minetl.unify.model import Ontology
from minetl.unify.names import ValueType
from minetl.unify.trial import Bound, Inputs, Proposal, Settled, Table, build, settle
from minetl.unify.wording import claims

pytestmark = pytest.mark.fast

SOURCE = "xx_example"
NOW = datetime(2027, 1, 1, tzinfo=UTC)
VOCABULARY: dict[str, Any] = {
    "id": "urn:t",
    "name": "t",
    "imports": ["linkml:types"],
    "types": {"name": {"typeof": "string"}},
    "classes": {
        "site": {
            "attributes": {
                "name": {"range": "name"},
                "depth": {"range": "decimal", "unit": {"ucum_code": "m"}},
                "note": {"range": "string"},
                "remark": {"range": "string"},
            }
        }
    },
}
FACTS = {"blocks": [{"record": {"kind": "site", "key_space": SOURCE, "key": "ID"}}]}


def stand_in(
    files: Sequence[Path],
    *,
    catalog: Path,
    mapping: SourceMapping,
    table: str,
    ontology: Ontology,
    licence: str,
    errata: Sequence[Erratum] = (),
    config: Mapping[str, str | int] | None = None,
) -> pa.Table:
    stored = [row for f in files for row in pq.read_table(f).to_pylist()]
    out: list[dict[str, Any]] = []
    for block in mapping.tables[table].blocks:
        kind = block.record.kind
        for column, said in block.columns.items():
            for name in said.is_[:1]:
                held = ontology.classes[kind].attributes.get(name)
                if held is None:
                    raise ValueError(f"no property {name}")
                numeric = ontology.value_type(held) is ValueType.QUANTITY
                for n, row in enumerate(stored):
                    if row[column] is None:
                        continue
                    value = str(row[column])
                    number = float(value) if numeric and value.replace(".", "", 1).isdigit() else None
                    mapping_id = f"{mapping.source}:{table}.{column}"
                    out.append(
                        dict.fromkeys(STATEMENT_SCHEMA.names)
                        | {
                            "id": f"{mapping_id}/{n}/{name}",
                            "record_id": record_id(kind, block.record.key_space, str(row["ID"])),
                            "kind": kind,
                            "property": name,
                            "number": number,
                            "unit": "m" if number is not None else None,
                            "text": None if numeric else value,
                            "said": value,
                            "origin": Origin.SOURCE,
                            "mapping_origin": MappingOrigin.CURATED,  # as `map_table` stamps it
                            "confidence": 1.0,
                            "mapping_id": mapping_id,
                            "row": str(n),
                            "is_invalid": numeric and number is None,
                            "source": mapping.source,
                            "licence": licence,
                            "as_at": "2027-01-01T00:00:00+00:00",
                        }
                    )
    return pa.Table.from_pylist(out, STATEMENT_SCHEMA)


def inputs(tmp_path: Path, columns: dict[str, list[Any]], person: dict[str, str] | None = None, **said: Any) -> Inputs:
    """One stored table, `data`, and the person's mapping of `person`'s columns."""
    file = tmp_path / "v.yaml"
    file.write_text(yaml.safe_dump(VOCABULARY))
    rows = len(next(iter(columns.values())))
    part = tmp_path / "part.parquet"
    pq.write_table(pa.table({"ID": [str(i) for i in range(rows)], **columns}), part)
    if person is not None:
        folder = tmp_path / "catalog" / "mappings" / SOURCE
        folder.mkdir(parents=True)
        block = FACTS["blocks"][0] | {"columns": person}
        (folder / "mapping.yaml").write_text(yaml.safe_dump({"data": {"blocks": [block]}}))
    table = Table(SOURCE, "data", (part,), "CC-BY-4.0")
    return Inputs(file, tmp_path / "catalog", (table,), stand_in, **said)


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
    return proposal(f"{SOURCE}:data.{name}", is_ if isinstance(is_, dict) else {"is": is_}, **said)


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


def statements(done: Settled) -> pa.Table:
    return done.layer.statements[SOURCE, "data"]


def test_a_new_table_is_mapped_and_its_figures_are_in_each_row(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NAME": ["a", "b"], "DEPTH": ["1", "2"]})
    done = run(given, [facts(), column("NAME", "name"), column("DEPTH", "depth")])
    assert [state for _, state in states(done)] == [ChangeState.APPLIED] * 3
    assert statements(done).num_rows == 4
    assert set(statements(done)["mapping_origin"].to_pylist()) == {MappingOrigin.INFERRED}
    found = figures(done, ".DEPTH")
    assert (found["lost"], found["moved"], found["shown"], found["things"]) == (0, 0, 0, 2)
    assert found["columns"][f"{SOURCE}:data.DEPTH"] == {"statements": 2, "invalid": 0, "both": 0, "differ": 0}


@pytest.mark.parametrize(("bad", "state"), [(1, ChangeState.APPLIED), (2, ChangeState.WAITING)])
def test_a_column_of_which_too_little_parses_waits(tmp_path: Path, bad: int, state: ChangeState) -> None:
    given = inputs(tmp_path, {"NAME": ["a"] * 50, "DEPTH": ["x"] * bad + ["1"] * (50 - bad)})
    done = run(given, [facts(), column("NAME", "name"), column("DEPTH", "depth")])
    assert states(done)[1:] == [("NAME", ChangeState.APPLIED), ("DEPTH", state)]
    assert failed(done, ".DEPTH") == ([] if state is ChangeState.APPLIED else [Bound.PARSED])


@pytest.mark.parametrize(("filled", "state"), [(1, ChangeState.APPLIED), (2, ChangeState.WAITING)])
def test_a_replacement_that_changes_a_shown_value_on_too_many_things_waits(
    tmp_path: Path, filled: int, state: ChangeState
) -> None:
    notes = ["x"] * filled + [None] * (1000 - filled)
    given = inputs(tmp_path, {"NAME": ["a"] * 1000, "NOTE": notes})
    first = run(given, [facts(), column("NAME", "name"), column("NOTE", "note")])
    done = run(given, [column("NOTE", "remark")], first, "run-2")
    assert states(done) == [("NOTE", state)]
    assert figures(done, ".NOTE")["shown"] == filled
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
    assert states(done)[1:] == [("A", ChangeState.APPLIED), ("B", ChangeState.WAITING)]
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
    given = inputs(tmp_path, {"NAME": ["a"], "NOTE": ["x"]})
    done = run(given, [facts(), column("NAME", "name"), column(*subject)])
    assert states(done)[1:] == [("NAME", ChangeState.APPLIED), (subject[0], ChangeState.WAITING)]
    assert failed(done, subject[0]) == [Bound.FITS]


def test_a_golden_fact_that_would_no_longer_hold_stops_a_change(tmp_path: Path) -> None:
    def golden(statements: Mapping[tuple[str, str], pa.Table]) -> list[str]:
        return ["no note"] if "note" in statements[SOURCE, "data"]["property"].to_pylist() else []

    given = inputs(tmp_path, {"NAME": ["a"], "NOTE": ["x"]}, golden=golden)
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
    assert failed(done, "hue") == [Bound.STATED]  # alone, nothing states it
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
    assert failed(done, name) == [Bound.WORDING]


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
            (add("hue", {"range": "string", "description": said}, **by_person), Bound.STATED),
            (add("hue", {"range": "string", "description": "x" * 501}), Bound.WORDING),
            (add("hue", reason="x" * 301), Bound.WORDING),
            (add("h" * 65), Bound.WORDING),
        ]
    ):
        done = run(given, [row], id=f"run-{n}")
        assert [f["bound"] for f in json.loads(done.rows[0].trial or "")["failed"]] == [bound]


@pytest.mark.parametrize("mark", ["judgement", "pinned"])
def test_only_a_person_marks_a_judgement_or_a_pin(tmp_path: Path, mark: str) -> None:
    definition = {"permissible_values": {"RED": {"annotations": {mark: True}}}}
    given = inputs(tmp_path, {"A": ["x"]})
    for origin, bound in ((MappingOrigin.INFERRED, Bound.BARRED), (MappingOrigin.CURATED, Bound.STATED)):
        row = proposal(list_subject("hues"), definition, ChangeOperation.ADD, origin=origin)
        assert failed(run(given, [row]), "hues") == [bound]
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
    assert kept == done.rows
    again = build(given, kept)  # nothing of the trial is kept
    assert again.ontology == done.layer.ontology
    assert statements(done).equals(again.statements[SOURCE, "data"])
    assert run(given, proposals, done, "run-2").rows == ()


def test_a_rejected_change_leaves_the_vocabulary_and_the_tables_as_they_were(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"], "HUE": ["x"]}, person={"NOTE": "note"})
    before = build(given, ())
    done = run(given, [add("hue"), column("HUE", "no_such")])
    assert {state for _, state in states(done)} == {ChangeState.WAITING}
    assert done.layer.ontology == before.ontology
    assert done.layer.mappings == before.mappings
    assert statements(done).equals(before.statements[SOURCE, "data"])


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
