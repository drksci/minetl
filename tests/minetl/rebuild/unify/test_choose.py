"""The choice of one value and the reasons for none (design section 7), over the vocabulary in the catalogue."""

from __future__ import annotations

import random
import threading
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely

from minetl.contracts.keys import record_id, unify_id
from minetl.contracts.types import MappingOrigin, Missing, Origin, UnifyTable
from minetl.unify.choose import CELL_SCHEMA, STATEMENT_SCHEMA, UNKNOWN_TERM, cells, reasons
from minetl.unify.model import Ontology, load

pytestmark = pytest.mark.fast

ONTOLOGY = load(Path(__file__).resolve().parents[4] / "catalog" / "unify" / "minetl.yaml")
UNITS = {
    name: said.unit.ucum_code
    for holder in ONTOLOGY.classes.values()
    for name, said in holder.attributes.items()
    if said.unit
}
SURVEY = record_id("site", "xx_example_survey", "4417")
REGISTER = record_id("site", "xx_example_register", "M-0093")
NOVEMBER, DECEMBER = "2026-11-02T00:00:00Z", "2026-12-10T00:00:00Z"
_M = 1 / 111_320  # a metre of latitude, in degrees

Row = dict[str, Any]


def said(record: str, prop: str, **value: Any) -> Row:
    """A statement; its id says its record, property and value, so that no two here share one. A number is said with
    its property's unit unless the test says another, as the writer writes it: one with no unit is in no column."""
    row: Row = {
        "record_id": record,
        "kind": record.split(":")[2],
        "property": prop,
        "origin": Origin.SOURCE,
        "mapping_origin": MappingOrigin.CURATED,
        "confidence": 1.0,
        "as_at": DECEMBER if record == REGISTER else NOVEMBER,
        "source": record.split(":")[3].split("/")[0],
        **value,
    }
    if "number" in value and prop in UNITS:
        row.setdefault("unit", UNITS[prop])
    row.setdefault("id", f"{record}|{prop}|{sorted((k, str(v)) for k, v in value.items())}")
    return row


def point(metres_north: float) -> bytes:
    return shapely.to_wkb(shapely.Point(145.0, -17.0 + metres_north * _M), byte_order=1)


def members_of(things: Mapping[str, str]) -> pa.Table:
    return pa.table(
        {"id": pa.array(list(things), pa.string()), "thing_id": pa.array(list(things.values()), pa.string())}
    )


def chosen(
    statements: Sequence[Row],
    things: Mapping[str, str] | None = None,
    targets: Mapping[str, str] | None = None,
    ontology: Ontology = ONTOLOGY,
) -> tuple[list[Row], dict[tuple[str, str], str]]:
    """The cells and the reasons of `statements`; `things` says which record is of which thing, else each is its own."""
    things = things or {s["record_id"]: s["record_id"] for s in statements}
    table = pa.Table.from_pylist(list(statements), STATEMENT_SCHEMA)
    members = members_of(things)
    referred = members_of(things if targets is None else targets)
    with duckdb.connect() as con:
        shown = cells(con, ontology, statements=table, members=members, targets=referred).read_all()
        why = reasons(con, ontology, statements=table, members=members, cells=shown).read_all()
    assert shown.schema == CELL_SCHEMA
    return shown.to_pylist(), {(r["thing_id"], r["property"]): r["missing"] for r in why.to_pylist()}


def of(rows: Sequence[Row], prop: str) -> list[Row]:
    return [r for r in rows if r["property"] == prop]


def one(statements: Sequence[Row], prop: str, things: Mapping[str, str] | None = None) -> Row:
    [row] = of(chosen(statements, things)[0], prop)
    return row


BOTH = {SURVEY: SURVEY, REGISTER: SURVEY}
LADY_JANE = [
    said(SURVEY, "name", text="LADY JANE"),
    said(SURVEY, "status", term="ABANDONED"),
    said(SURVEY, "depth_m", number=36.6, unit="m", said="120"),
    said(REGISTER, "name", text="Lady Jane Mine"),
    said(REGISTER, "status", term="CLOSED"),
    said(REGISTER, "depth_m", number=45.0, unit="m"),
]


def test_lady_jane() -> None:
    """The example the guide gave: the newer name and status, the larger depth, and what else was said."""
    rows, why = chosen(LADY_JANE, BOTH)
    ids = {s["id"]: s for s in LADY_JANE}
    shown = {r["property"]: ids[r["statement_id"]] for r in rows}
    assert shown["name"]["text"] == "Lady Jane Mine"
    assert shown["status"]["term"] == "CLOSED"
    assert shown["depth_m"]["number"] == 45.0
    assert [(r["thing_id"], r["said_count"], r["value_count"]) for r in rows] == [(SURVEY, 2, 2)] * 3
    assert why == {}  # nothing says of `year_opened`, and no rule asks: no reason that this step can know
    for row in rows:
        assert row["id"] == unify_id(UnifyTable.CELL, row)
        assert (row["source"], row["mapping_origin"]) == ("xx_example_register", MappingOrigin.CURATED)


def test_two_numbers_within_the_tolerance_are_one_value() -> None:
    row = one([said(SURVEY, "depth_m", number=36.6), said(REGISTER, "depth_m", number=36.58)], "depth_m", BOTH)
    assert (row["said_count"], row["value_count"]) == (2, 1)


def test_nearness_is_not_transitive() -> None:
    """Taken in the order of choice: 36.6 stands for 36.5, and 36.4 is near neither taken value."""
    depths = [said(SURVEY, "depth_m", number=n) for n in (36.4, 36.5, 36.6)]
    row = one(depths, "depth_m")
    assert row["statement_id"] == depths[2]["id"]
    assert (row["said_count"], row["value_count"]) == (3, 2)


def test_numbers_of_two_units_are_two_values() -> None:
    ontology = Ontology.model_validate(
        {
            "id": "x",
            "name": "x",
            "classes": {"site": {"attributes": {"amount": {"range": "float", "annotations": {"tolerance": 0.1}}}}},
        }
    )
    stated = [said(SURVEY, "amount", number=5.0, unit="m"), said(REGISTER, "amount", number=5.0, unit="ft")]
    [row] = chosen(stated, BOTH, ontology=ontology)[0]
    assert row["value_count"] == 2


@pytest.mark.parametrize(
    ("apart", "accuracies", "values"),
    [(8, (None, None), 1), (40, (None, None), 2), (40, (50.0, 5.0), 1), (40, (None, 50.0), 1), (8, (1.0, 2.0), 2)],
)
def test_two_positions_are_one_within_the_larger_stated_accuracy(
    apart: int, accuracies: tuple[float | None, float | None], values: int
) -> None:
    stated = [
        said(SURVEY, "position", geometry_wkb=point(0), accuracy_m=accuracies[0]),
        said(REGISTER, "position", geometry_wkb=point(apart), accuracy_m=accuracies[1]),
    ]
    assert one(stated, "position", BOTH)["value_count"] == values


def test_one_stated_accuracy_is_enough_where_the_property_has_no_tolerance() -> None:
    working = record_id("working", "xx_example_shafts", "1")
    stated = [
        said(working, "vent_position", geometry_wkb=point(0), accuracy_m=20.0),
        said(working, "vent_position", geometry_wkb=point(8)),
    ]
    assert one(stated, "vent_position")["value_count"] == 1


def test_every_keeps_every_distinct_value() -> None:
    stated = [
        said(SURVEY, "commodity", term="AU"),
        said(REGISTER, "commodity", term="AU"),
        said(REGISTER, "commodity", term="CU"),
    ]
    rows = of(chosen(stated, BOTH)[0], "commodity")
    assert [(r["said_count"], r["value_count"]) for r in rows] == [(3, 2)] * 2
    assert {r["statement_id"] for r in rows} == {stated[1]["id"], stated[2]["id"]}  # the newer says AU


def test_a_value_is_chosen_for_each_of() -> None:
    counts = [
        said(SURVEY, "working_count", of="SHAFT", number=2.0),
        said(REGISTER, "working_count", of="SHAFT", number=3.0),
        said(SURVEY, "working_count", of="PIT", number=1.0),
    ]
    rows = of(chosen(counts, BOTH)[0], "working_count")
    assert [(r["of"], r["statement_id"], r["value_count"]) for r in rows] == [
        ("PIT", counts[2]["id"], 1),
        ("SHAFT", counts[1]["id"], 2),
    ]


def test_references_to_two_records_of_one_thing_are_one_value() -> None:
    working = record_id("working", "xx_example_shafts", "1")
    links = [said(working, "site_link", ref_id=SURVEY), said(working, "site_link", ref_id=REGISTER)]
    row = one(links, "site_link", {**BOTH, working: working})
    assert (row["said_count"], row["value_count"]) == (2, 1)


@pytest.mark.parametrize(
    ("better", "worse"),
    [
        ({"origin": Origin.CURATED}, {}),
        ({}, {"mapping_origin": MappingOrigin.INFERRED}),
        ({"mapping_origin": MappingOrigin.DERIVED}, {"origin": Origin.DERIVED}),
        ({"origin": Origin.DERIVED}, {"origin": Origin.INFERRED}),
    ],
)
def test_the_order_of_origins_comes_before_the_propertys_rule(better: Row, worse: Row) -> None:
    """A curated value outranks the source although the property takes the largest, and so on down the order."""
    first = said(SURVEY, "depth_m", number=10.0, **better)
    row = one([first, said(REGISTER, "depth_m", number=99.0, **worse)], "depth_m", BOTH)
    assert row["statement_id"] == first["id"]


@pytest.mark.parametrize(
    ("prop", "wins", "loses"),
    [
        ("depth_m", {"number": 2.0}, {"number": 1.0}),
        ("discovery_year", {"number": 1871.0}, {"number": 1902.0}),
        ("has_production", {"term": "true"}, {"term": "false"}),
    ],
)
def test_the_propertys_rule_comes_before_confidence(prop: str, wins: Row, loses: Row) -> None:
    first = said(SURVEY, prop, confidence=0.5, **wins)
    assert one([first, said(SURVEY, prop, **loses)], prop)["statement_id"] == first["id"]


def test_of_derived_depths_the_surer_comes_before_the_larger() -> None:
    """What the dimension text of the extent of the workings gives is not replaced by a larger one in a narrative."""
    extent = said(SURVEY, "depth_m", number=5.0, origin=Origin.DERIVED)
    narrative = said(SURVEY, "depth_m", number=100.0, origin=Origin.DERIVED, confidence=0.6)
    assert one([narrative, extent], "depth_m")["statement_id"] == extent["id"]


def test_then_confidence_then_as_at_then_the_id() -> None:
    sure = said(SURVEY, "name", text="a", id="z")
    newer = said(REGISTER, "name", text="b", id="y", confidence=0.9)
    assert one([sure, newer], "name", BOTH)["statement_id"] == "z"
    assert one([{**sure, "confidence": 0.9}, newer], "name", BOTH)["statement_id"] == "y"
    assert (
        one([said(SURVEY, "name", text="a", id="b"), said(SURVEY, "name", text="c", id="a")], "name")["statement_id"]
        == "a"
    )


def test_statements_that_take_no_part() -> None:
    stranger = record_id("site", "xx_example_survey", "9")
    stated = [
        said(SURVEY, "name", text="Lady Jane"),
        said(stranger, "name", text="of no thing"),
        said(SURVEY, "name", text="failed", is_invalid=True),
        said(SURVEY, "name"),
    ]
    rows, why = chosen(stated, {SURVEY: SURVEY})
    assert [(r["statement_id"], r["said_count"]) for r in rows] == [(stated[0]["id"], 1)]
    assert why == {}


def test_invalid() -> None:
    rows, why = chosen([said(SURVEY, "depth_m", number=-4.0, is_invalid=True)])
    assert rows == []
    assert why == {(SURVEY, "depth_m"): Missing.INVALID}


def test_unknown() -> None:
    rows, why = chosen([said(SURVEY, "status", term=UNKNOWN_TERM)])
    assert rows == []
    assert why == {(SURVEY, "status"): Missing.UNKNOWN}


WORKING = record_id("working", "xx_example_shafts", "7")


def test_not_applicable() -> None:
    """An adit has no depth to be missing; a shaft, and a working of no known type, may have one."""
    assert chosen([said(WORKING, "working_type", term="ADIT")])[1] == {(WORKING, "depth_m"): Missing.NOT_APPLICABLE}
    assert chosen([said(WORKING, "working_type", term="SHAFT")])[1] == {(WORKING, "length_m"): Missing.NOT_APPLICABLE}
    assert chosen([said(WORKING, "name", text="No. 2")])[1] == {}


def test_a_stated_value_stays_where_the_property_does_not_apply() -> None:
    stated = [said(WORKING, "working_type", term="ADIT"), said(WORKING, "depth_m", number=3.0)]
    rows, why = chosen(stated)
    assert len(of(rows, "depth_m")) == 1
    assert (WORKING, "depth_m") not in why


def test_not_applicable_comes_before_unknown() -> None:
    stated = [said(WORKING, "working_type", term="ADIT"), said(WORKING, "depth_m", term=UNKNOWN_TERM)]
    assert chosen(stated)[1][WORKING, "depth_m"] == Missing.NOT_APPLICABLE


def test_the_input_order_changes_nothing() -> None:
    random.seed(7)
    records = [record_id("site", "xx_example_survey", str(i)) for i in range(40)]
    things = {r: records[i % 10] for i, r in enumerate(records)}
    values: dict[str, list[Row]] = {
        "name": [{"text": t} for t in "abc"],
        "depth_m": [{"number": n / 20} for n in range(8)],
        "commodity": [{"term": t} for t in ("AU", "CU", UNKNOWN_TERM)],
        "position": [{"geometry_wkb": point(m), "accuracy_m": a} for m in (0, 7, 14, 21) for a in (None, 8.0)],
    }
    stated = [
        said(record, prop, **random.choice(of_prop), id=f"{record}{prop}{i}", confidence=random.choice((0.5, 1.0)))
        for record in records
        for prop, of_prop in values.items()
        for i in range(2)
    ]
    first = chosen(stated, things)
    for _ in range(3):
        random.shuffle(stated)
        assert chosen(stated, things) == first


def test_files_give_the_rows_that_tables_give(tmp_path: Path) -> None:
    table = pa.Table.from_pylist(LADY_JANE, STATEMENT_SCHEMA)
    members = members_of(BOTH)
    pq.write_table(table, tmp_path / "statements.parquet")
    pq.write_table(members, tmp_path / "members.parquet")
    with duckdb.connect() as con:
        held = cells(con, ONTOLOGY, statements=table, members=members, targets=members).read_all()
        written = [tmp_path / "members.parquet"]
        read = cells(con, ONTOLOGY, statements=[tmp_path / "statements.parquet"], members=written, targets=written)
        assert read.read_all() == held


def test_no_file_gives_no_row() -> None:
    with duckdb.connect() as con:
        shown = cells(con, ONTOLOGY, statements=[], members=[], targets=[]).read_all()
        assert (shown.schema, shown.num_rows) == (CELL_SCHEMA, 0)
        assert reasons(con, ONTOLOGY, statements=[], members=[], cells=[]).read_all().num_rows == 0


def test_calls_at_once_on_one_connection() -> None:
    table = pa.Table.from_pylist(LADY_JANE, STATEMENT_SCHEMA)
    members = members_of(BOTH)
    for _ in range(5):
        with duckdb.connect() as con:
            start = threading.Barrier(4)

            def choose(start: threading.Barrier = start) -> int:
                start.wait()
                return cells(con, ONTOLOGY, statements=table, members=members, targets=members).read_all().num_rows

            with ThreadPoolExecutor(4) as pool:
                assert [f.result() for f in [pool.submit(choose) for _ in range(4)]] == [3] * 4


@pytest.mark.parametrize("prop", ["working_document", "site_link"])
def test_a_slice_gives_the_cells_of_the_whole(prop: str) -> None:
    """Two records of one thing that the slice does not hold are still one thing when referred to."""
    working = record_id("working", "xx_example_shafts", "1")
    stated = [said(working, prop, ref_id=SURVEY), said(working, prop, ref_id=REGISTER)]
    everything = {**BOTH, working: working}
    whole = chosen(stated, everything)
    assert chosen(stated, {working: working}, everything) == whole
    assert [(r["said_count"], r["value_count"]) for r in whole[0]] == [(2, 1)]


def test_an_unjudged_word_says_nothing_of_what_applies() -> None:
    assert chosen([said(WORKING, "working_type", term="xx:sachta")])[1] == {}


@pytest.mark.parametrize("term", ["OTHER", "UNDERGROUND_UNSPECIFIED", "SURFACE_UNSPECIFIED", "ESCAPEWAY"])
def test_a_type_that_says_little_may_have_a_depth_or_a_length(term: str) -> None:
    assert chosen([said(WORKING, "working_type", term=term)])[1] == {}


@pytest.mark.parametrize(
    "term", ["DECLINE", "DRIVE", "TUNNEL", "CROSSCUT", "LEVEL", "DRIFT", "HAULAGE", "ACCESS", "EXPLORATORY"]
)
def test_what_is_driven_along_has_a_length(term: str) -> None:
    assert (WORKING, "length_m") not in chosen([said(WORKING, "working_type", term=term)])[1]


def test_an_empty_point_stops_nothing() -> None:
    empty = shapely.to_wkb(shapely.Point(), byte_order=1)
    stated = [said(SURVEY, "position", geometry_wkb=empty), said(REGISTER, "position", geometry_wkb=point(0))]
    assert one(stated, "position", BOTH)["value_count"] == 2


@pytest.mark.parametrize(("earlier", "later"), [("1871", "1902"), ("1902-03", "1902-11"), ("1902", "1902-03-01")])
def test_partial_dates_have_an_order(earlier: str, later: str) -> None:
    first = said(SURVEY, "discovery_year", starts=earlier, confidence=0.5)
    assert one([first, said(SURVEY, "discovery_year", starts=later)], "discovery_year")["statement_id"] == first["id"]


@pytest.mark.parametrize("number", [float("inf"), float("-inf"), float("nan")])
def test_a_number_that_is_not_finite_is_no_value(number: float) -> None:
    stated = [said(SURVEY, "depth_m", number=number), said(REGISTER, "depth_m", number=4.0)]
    row = one(stated, "depth_m", BOTH)
    assert (row["statement_id"], row["said_count"], row["value_count"]) == (stated[1]["id"], 1, 1)


def test_an_accuracy_that_is_not_finite_is_none() -> None:
    stated = [
        said(SURVEY, "position", geometry_wkb=point(0), accuracy_m=float("nan")),
        said(REGISTER, "position", geometry_wkb=point(500), accuracy_m=float("inf")),
    ]
    assert one(stated, "position", BOTH)["value_count"] == 2


def test_an_apostrophe_in_a_name() -> None:
    ontology = Ontology.model_validate(
        {
            "id": "x",
            "name": "x",
            "classes": {
                "working": {
                    "attributes": {
                        "colour_of": {"range": "colour"},
                        "digger's_depth": {"range": "float", "annotations": {"applies": "colour_of IN ('RED')"}},
                    }
                }
            },
            "enums": {"colour": {"permissible_values": {"RED": {}, "BLUE": {}}}},
        }
    )
    why = chosen([said(WORKING, "colour_of", term="BLUE")], ontology=ontology)[1]
    assert why == {(WORKING, "digger's_depth"): Missing.NOT_APPLICABLE}
