"""What the review of `undo` and of the loop asked for (`openspec/changes/unify-layer`, task 2.5)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts.types import ChangeOperation, ChangeState
from minetl.core.errors import ChangedShapeError
from minetl.unify.changes import Change
from minetl.unify.profile import FIELD_DESCRIPTION
from minetl.unify.trial import Bound, Inputs, Layer, Settled, Table, retry
from rebuild.unify.test_trial import (
    FACTS,
    NOW,
    SOURCE,
    VOCABULARY,
    column,
    facts,
    failed,
    inputs,
    names,
    proposal,
    run,
    states,
)

pytestmark = pytest.mark.fast


def _two_tables(tmp_path: Path) -> Inputs:
    """Two tables of one source that hold the depth of the same mines, and differ on 3 in 100."""
    given = inputs(tmp_path, {"DEPTH": [str(i) for i in range(100)]})
    other = [str(i + 500 if i < 3 else i) for i in range(100)]
    part = tmp_path / "other.parquet"
    stored = pq.read_table(given.tables[0].files[0])
    pq.write_table(stored.set_column(1, "DEPTH", pa.array(other)), part)
    return replace(given, tables=(*given.tables, Table(SOURCE, "more", (part,), "CC-BY-4.0")))


def test_rows_applied_together_are_not_undone_by_each_other(tmp_path: Path) -> None:
    given = _two_tables(tmp_path)
    proposals = [
        facts(),
        proposal(f"{SOURCE}:more", FACTS),
        column("DEPTH", {"is": "depth", "unit": "m"}),
        proposal(f"{SOURCE}:more.DEPTH", {"is": "depth", "unit": "m"}),
    ]
    done = run(given, proposals)
    assert [s for _, s in states(done)] == [ChangeState.APPLIED] * 4
    rows: tuple[Change, ...] = done.rows
    for n in range(5):
        found = retry(given, rows, {}, f"again-{n}", NOW)
        assert n == 0 or not found.rows
        rows = (*rows, *found.rows)
    assert not [r for r in rows if r.operation is ChangeOperation.UNDO]


@pytest.mark.parametrize("fault", [duckdb.OutOfMemoryException, duckdb.InterruptException, MemoryError, OSError])
def test_a_fault_that_is_not_the_rows_stops_the_retry(tmp_path: Path, fault: type[Exception]) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"]})
    done = run(given, [facts(), column("NOTE", "note")])

    def broken(*_: object, **__: object) -> pa.Table:
        raise fault("no room")

    with pytest.raises(fault):
        retry(replace(given, map_table=broken, work=tmp_path / "other"), done.rows, {}, "again", NOW)


def _listing(catalog: Path, *spaces: str) -> None:
    catalog.mkdir(parents=True, exist_ok=True)
    lines = [{"key_space": space, "source": SOURCE} for space in spaces]
    (catalog / "key_spaces.yaml").write_text(yaml.safe_dump(lines))


def test_a_key_space_with_no_line_waits_and_is_tried_again_once_it_has_one(tmp_path: Path) -> None:
    def join(layer: Layer) -> Path:
        said = [t for m in layer.mappings.values() for t in m.tables.values()]
        listed = yaml.safe_load((tmp_path / "catalog" / "key_spaces.yaml").read_text())
        spaces = {line["key_space"] for line in listed}
        if any(b.record.key_space not in spaces for t in said for b in t.blocks):
            raise ChangedShapeError("records of a key space with no line: xx_new")
        path = tmp_path / "member.parquet"
        pq.write_table(pa.table({"id": pa.array([], pa.string()), "thing_id": pa.array([], pa.string())}), path)
        return path

    given = inputs(tmp_path, {"NAME": names(2)}, join=join)
    _listing(given.catalog, SOURCE)
    block = FACTS["blocks"][0]
    said = {"blocks": [block | {"record": block["record"] | {"key_space": "xx_new", "lists": True}}]}
    proposals = [proposal(f"{SOURCE}:data", said), column("NAME", "name")]
    done = run(given, proposals)
    assert [s for _, s in states(done)] == [ChangeState.WAITING] * 2
    assert "unlisted_key_space" in failed(done, ":data")
    assert run(given, proposals, done, "run-2").rows == ()
    _listing(given.catalog, SOURCE, "xx_new")
    again = run(given, proposals, done, "run-3")
    assert len(again.rows) == 2 and "unlisted_key_space" not in json.dumps([r.trial for r in again.rows])


def _described(given: Inputs, column_: str, words: str) -> None:
    path = given.tables[0].files[0]
    stored = pq.read_table(path)
    at = stored.schema.get_field_index(column_)
    field = stored.schema.field(at).with_metadata({FIELD_DESCRIPTION: words})
    pq.write_table(stored.cast(stored.schema.set(at, field)), path)


@pytest.mark.parametrize(
    ("name", "said", "words", "applied"),
    [
        ("DEPTH", {"is": "depth"}, None, False),  # no unit
        ("DEPTH", {"is": "depth", "unit": "kg"}, None, False),  # cannot be converted
        ("DEPTH_FT", {"is": "depth", "unit": "m"}, None, False),  # the column's name
        ("DEPTH", {"is": "depth", "unit": "m"}, "Depth of the shaft in feet", False),
        ("DEPTH", {"is": "depth", "unit": "m"}, "Depth (ft)", False),
        ("DEPTH", {"is": "length"}, None, False),  # its property has no unit of its own
        ("DEPTH", {"is": "depth", "unit": "m"}, "Depth of the shaft in metres", True),
        ("DEPTH_FT", {"is": "depth", "unit": "[ft_i]"}, "Depth in feet", True),
        ("DEPTH", {"is": "depth", "unit": "m"}, "The mine's depth", True),
    ],
)
def test_a_quantity_in_a_doubtful_unit_waits(
    tmp_path: Path, name: str, said: dict[str, str], words: str | None, applied: bool
) -> None:
    given = inputs(tmp_path, {name: ["10", "20"]})
    if words:
        _described(given, name, words)
    done = run(given, [facts(), column(name, said)])
    assert states(done)[1][1] is (ChangeState.APPLIED if applied else ChangeState.WAITING)
    assert applied or failed(done, f".{name}") == [Bound.UNIT]


def test_a_term_that_is_later_marked_a_judgement_is_undone(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"STATE": ["old", "old"]})
    word = proposal(f"{SOURCE}:data.STATE=old", {"term": "PROSPECT", "vocabulary": "status"})
    done = run(given, [facts(), column("STATE", {"is": "status"}), word])
    assert [s for _, s in states(done)] == [ChangeState.APPLIED] * 3
    said: dict[str, Any] = json.loads(json.dumps(VOCABULARY))
    said["enums"]["status"]["permissible_values"]["PROSPECT"] = {"annotations": {"judgement": True}}
    given.file.write_text(yaml.safe_dump(said))
    found = retry(given, done.rows, {}, "again", NOW)
    [undo] = found.rows
    assert undo.subject.endswith("=old") and Bound.BARRED in (undo.trial or "")


def test_facts_that_were_applied_are_no_news_once_a_column_stands_on_them(tmp_path: Path) -> None:
    given = inputs(tmp_path, {"NOTE": ["x"]})
    whole = {"blocks": [FACTS["blocks"][0]], "aside": {"NOTE": "not_understood"}}
    first = run(given, [proposal(f"{SOURCE}:data", whole)])
    done = run(given, [column("NOTE", "note")], first, "run-2")
    both = Settled((*first.rows, *done.rows), done.layer)
    assert [s for _, s in states(done)] == [ChangeState.APPLIED]
    assert run(given, [proposal(f"{SOURCE}:data", whole)], both, "run-3").rows == ()
