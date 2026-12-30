"""The golden facts of a source of many tables (`au_qld_minocc_db`, task 2.1e): each names a table and a stored row of
it, and gives exactly one statement of `map_table`; and every stored column of every table is accounted for."""

# (pyarrow and shapely ship partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pyarrow.parquet as pq
import pytest
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from minetl.contracts.metadata import META_FETCHED
from minetl.contracts.statement import Evidence
from minetl.unify.map import map_table
from minetl.unify.mapping import load_mapping
from minetl.unify.model import load, read_yaml
from rebuild.unify.fixtures import CATALOG
from rebuild.unify.golden_facts import GOLDEN, Stored, Value, write_stored
from rebuild.unify.test_golden import _is  # pyright: ignore[reportPrivateUsage]: one reading of a fact

pytestmark = pytest.mark.fast

SOURCE = "au_qld_minocc_db"


class RowValue(Value):
    """A fact's value where a table states it of something (`of`: a term), qualifies it, joins it from several rows
    (`contains`: the text is a part of the statement's), or keeps a word of the publisher beside it (`note`, `said`).
    A `ref` is said with its key space."""

    of: str | None = None
    note: str | None = None
    said: str | None = None
    qualifier: str | None = None
    contains: bool = False


class RowFact(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    table: str
    row: int
    property: str
    record: str  # the whole id: a key in the wrong key space is another thing
    column: str
    says: str = Field(min_length=1)
    value: RowValue | None  # none: the column states nothing of this property


def _facts() -> list[RowFact]:
    return TypeAdapter(list[RowFact]).validate_python(read_yaml(GOLDEN / f"{SOURCE}.yaml"))


def _stored() -> dict[str, Stored]:
    return TypeAdapter(dict[str, Stored]).validate_python(read_yaml(GOLDEN / f"{SOURCE}.rows.yaml"))


@pytest.fixture(scope="module")
def mapped(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[Any]]:
    mapping = load_mapping(CATALOG, SOURCE)
    ontology = load(CATALOG / "unify" / "minetl.yaml")
    out: dict[str, list[Any]] = {}
    for table, stored in _stored().items():
        path: Path = write_stored(stored, tmp_path_factory.mktemp(table) / "part.parquet")
        pq.write_table(pq.read_table(path).replace_schema_metadata({META_FETCHED: "2026-12-23T00:00:00+00:00"}), path)
        found = map_table([path], catalog=CATALOG, mapping=mapping, table=table, ontology=ontology, licence="CC-BY-4.0")
        out[table] = found.to_pylist()
    return out


def test_every_table_of_the_mapping_has_stored_rows_and_a_fact() -> None:
    tables = set(load_mapping(CATALOG, SOURCE).tables)
    assert len(tables) == 19 and set(_stored()) == tables == {f.table for f in _facts()}


def test_each_fact_cites_a_row_and_a_column_that_are_there() -> None:
    stored = _stored()
    wrong = [f for f in _facts() if f.row >= len(stored[f.table].rows) or f.column not in stored[f.table].columns]
    assert not wrong


def test_a_history_rows_depth_and_its_ends_are_said_of_the_site(tmp_path: Path) -> None:
    stored = _stored()["minehist"]
    rows = [{**stored.rows[0], "COMMENTS": "excavated to a depth of 2 to 3 m"}]
    path = write_stored(stored.model_copy(update={"rows": rows}), tmp_path / "part.parquet")
    pq.write_table(pq.read_table(path).replace_schema_metadata({META_FETCHED: "2026-12-23T00:00:00+00:00"}), path)
    found = map_table(
        [path],
        catalog=CATALOG,
        mapping=load_mapping(CATALOG, SOURCE),
        table="minehist",
        ontology=load(CATALOG / "unify" / "minetl.yaml"),
        licence="CC-BY-4.0",
    )
    said = {(s["kind"], s["property"], s["number"]) for s in found.to_pylist() if s["origin"] == "derived"}
    assert said == {("site", "depth_m", 3.0), ("site", "depth_m_min", 2.0), ("site", "depth_m_max", 3.0)}


def _holds(statement: dict[str, Any], value: RowValue) -> bool:
    evidence = json.loads(statement["evidence"])
    if value.note is not None and evidence.get(Evidence.NOTE) != value.note:
        return False
    if value.said is not None and statement["said"] != value.said:
        return False
    if value.of is not None and statement["of"] != value.of:
        return False
    if value.qualifier is not None and statement["qualifier"] != value.qualifier:
        return False
    if value.contains:
        return statement["text"] is not None and str(value.text) in statement["text"]
    if value.word is not None and value.term is None and value.of is not None:  # a term of the publisher's own
        return statement["said"] == value.word and statement["term"] == f"{SOURCE}:{value.word}"
    if value.ref is not None:
        return statement["ref_id"] is not None and unquote(statement["ref_id"].split(":", 3)[-1]) == value.ref
    return _is(statement, value, "")


def test_each_fact_gives_exactly_one_statement(mapped: dict[str, list[Any]]) -> None:
    wrong: list[str] = []
    for fact in _facts():
        if fact.value is not None and fact.value.by_reader:
            continue  # a reader states it, not the mapping
        column = fact.column.lower()  # a query's columns are named in lower case
        found = [
            s
            for s in mapped[fact.table]
            if s["row"] == f"row-{fact.row}"
            and (s["record_id"], s["property"]) == (fact.record, fact.property)
            and column in [c.lower() for c in json.loads(s["evidence"]).get(Evidence.COLUMNS, [])]
        ]
        if fact.value is None:
            if found:
                wrong.append(f"{fact.table} {fact.row} {fact.column}: states {len(found)}")
            continue
        holding = [s for s in found if _holds(s, fact.value)]
        if len(holding) != 1 or holding[0]["is_invalid"]:
            wrong.append(
                f"{fact.table} {fact.row} {fact.column} {fact.property} ({fact.says}): {len(holding)} of {len(found)}"
            )
    assert not wrong
