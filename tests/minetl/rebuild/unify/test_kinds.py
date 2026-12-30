"""The kinds' wide tables (design section 7), over the vocabulary in the catalogue and over small ones."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts.keys import record_id
from minetl.contracts.types import Missing
from minetl.unify import kinds
from minetl.unify.choose import STATEMENT_SCHEMA, UNKNOWN_TERM, cells
from minetl.unify.kinds import kind_schema, kind_table
from minetl.unify.model import Ontology, load

from .test_choose import BOTH, LADY_JANE, ONTOLOGY, REGISTER, SURVEY, WORKING, Row, chosen, members_of, point, said

pytestmark = pytest.mark.fast


def table(
    statements: Sequence[Row],
    kind: str = "site",
    things: Mapping[str, str] | None = None,
    targets: Mapping[str, str] | None = None,
    ontology: Ontology = ONTOLOGY,
) -> dict[str, Row]:
    """The rows of one kind's table, by thing."""
    things = things or {s["record_id"]: s["record_id"] for s in statements}
    stated = pa.Table.from_pylist(list(statements), STATEMENT_SCHEMA)
    members = members_of(things)
    referred = members_of(things if targets is None else targets)
    with duckdb.connect() as con:
        shown = cells(con, ontology, statements=stated, members=members, targets=referred).read_all()
        out = kind_table(
            con, ontology, kind, statements=stated, members=members, targets=referred, cells=shown
        ).read_all()
    assert out.schema == kind_schema(ontology, kind)
    return {r["id"]: r for r in out.to_pylist()}


def vocabulary(
    folder: Path, attributes: Mapping[str, Any], enums: Mapping[str, Any] | None = None, kind: str = "working"
) -> Ontology:
    """A vocabulary of one kind, read from a file as the catalogue's is."""
    file = folder / "fixture.yaml"
    said_ = {
        "id": "x",
        "name": "x",
        "types": {"year": {"typeof": "integer"}, "geometry": {"typeof": "string"}},
        "classes": {kind: {"attributes": dict(attributes)}},
        "enums": dict(enums or {}),
    }
    file.write_text(yaml.safe_dump(said_, sort_keys=False))
    return load(file)


METRES = {"range": "float", "unit": {"ucum_code": "m"}}


def computed(inputs: Sequence[str], expression: str, range_: str = "float", **more: Any) -> dict[str, Any]:
    return {"range": range_, "annotations": {"from": list(inputs), "expression": expression}, **more}


DEPTH = {"range": "float", "unit": {"ucum_code": "m"}, "annotations": {"choose": "largest"}}


def test_lady_jane() -> None:
    [row] = table(LADY_JANE, things=BOTH).values()
    assert (row["id"], row["name"], row["status"], row["depth_m"]) == (SURVEY, "Lady Jane Mine", "CLOSED", 45.0)
    assert (row["name_missing"], row["depth_m_missing"], row["depth_m_qualifier"]) == (None, None, None)
    assert (row["discovery_year"], row["discovery_year_missing"]) == (None, Missing.NOT_ASKED)


@pytest.mark.parametrize("kind", list(ONTOLOGY.classes))
def test_every_kind_has_a_column_for_each_property_and_no_name_twice(kind: str) -> None:
    schema = kind_schema(ONTOLOGY, kind)
    assert len(set(schema.names)) == len(schema.names)
    properties = ONTOLOGY.classes[kind].attributes
    assert {*properties, *(f"{p}_missing" for p in properties)} <= set(schema.names)
    record = record_id(kind, "xx_example_survey", "1")
    name = next(iter(properties))
    [row] = table([said(record, name, text="x", is_invalid=True)], kind).values()
    for prop in properties:
        assert row[prop] is None
        assert row[f"{prop}_missing"] == (Missing.INVALID if prop == name else Missing.NOT_ASKED)


def test_a_property_added_to_the_vocabulary_has_its_column(tmp_path: Path) -> None:
    attributes: dict[str, Any] = {"depth_m": DEPTH}
    before = kind_schema(vocabulary(tmp_path, attributes), "working")
    added = vocabulary(tmp_path, attributes | {"colour": {}})
    assert set(kind_schema(added, "working").names) - set(before.names) == {"colour", "colour_missing"}
    assert table([said(WORKING, "colour", text="red")], "working", ontology=added)[WORKING]["colour"] == "red"


def test_a_thing_with_no_statement_has_its_row() -> None:
    [row] = table([], things=BOTH).values()
    assert (row["id"], row["name"], row["name_missing"]) == (SURVEY, None, Missing.NOT_ASKED)


def test_no_member_gives_no_row() -> None:
    with duckdb.connect() as con:
        out = kind_table(con, ONTOLOGY, "site", statements=[], members=[], targets=[], cells=[]).read_all()
    assert (out.schema, out.num_rows) == (kind_schema(ONTOLOGY, "site"), 0)


def test_a_table_holds_the_things_of_its_kind() -> None:
    stated = [said(SURVEY, "name", text="a"), said(WORKING, "working_ref", text="7")]
    assert list(table(stated, "site")) == [SURVEY]
    assert list(table(stated, "working")) == [WORKING]


def test_at_least_keeps_its_qualifier() -> None:
    [row] = table([said(SURVEY, "depth_m", number=5.0, unit="m", qualifier="at least")]).values()
    assert (row["depth_m"], row["depth_m_qualifier"]) == (5.0, "at least")


def test_a_list_has_its_qualifiers_beside_it_in_its_order() -> None:
    stated = [
        said(SURVEY, "orientation", of="DIP", number=90.0, confidence=1.0),
        said(SURVEY, "orientation", of="DIP", number=45.0, qualifier="about", confidence=0.5),
    ]
    [row] = table(stated).values()
    assert row["orientation"] == [{"of": "DIP", "value": 90.0}, {"of": "DIP", "value": 45.0}]
    assert row["orientation_qualifier"] == [None, "about"]


def test_every_is_a_list_of_the_different_values() -> None:
    stated = [
        said(SURVEY, "commodity", term="AU"),
        said(REGISTER, "commodity", term="AU"),
        said(REGISTER, "commodity", term="CU"),
        said(SURVEY, "alt_names", text="a", of="former"),
        said(SURVEY, "alt_names", text="a", of="local"),
    ]
    [row] = table(stated, things=BOTH).values()
    assert row["commodity"] == ["AU", "CU"]
    assert row["alt_names"] == ["a"]  # the property is of no list, so two roles of one name are one name
    assert (row["host_unit"], row["host_unit_missing"]) == (None, Missing.NOT_ASKED)


def test_a_property_of_a_term_is_a_list_of_term_and_value() -> None:
    working = record_id("site", "xx_example_register", "1")
    stated = [
        said(working, "working_count", of="SHAFT", number=2.0),
        said(working, "working_count", of="PIT", number=1.0),
        said(working, "commodity_amount", of="AU", number=3.0, unit="kg", qualifier="about"),
        said(working, "commodity_amount", of="CU", number=4.0, unit="t"),
    ]
    assert table(stated[:2])[working]["working_count"] == [{"of": "PIT", "value": 1}, {"of": "SHAFT", "value": 2}]
    event = record_id("event", "xx_example_register", "1")
    row = table([{**s, "record_id": event, "kind": "event"} for s in stated[2:]], "event")[event]
    assert row["commodity_amount"] == [{"of": "AU", "value": 3.0}, {"of": "CU", "value": 4.0}]
    assert (row["commodity_amount_unit"], row["commodity_amount_qualifier"]) == (["kg", "t"], ["about", None])


def test_a_position_says_how_near_it_is() -> None:
    [row] = table([said(SURVEY, "position", geometry_wkb=point(0), accuracy_m=25.0)]).values()
    assert (row["position"], row["position_accuracy_m"]) == (point(0), 25.0)
    [row] = table([said(SURVEY, "name", text="a")]).values()
    assert (row["position_accuracy_m"], row["position_missing"]) == (None, Missing.NOT_ASKED)


def test_a_reference_is_the_thing_it_leads_to() -> None:
    working = record_id("working", "xx_example_shafts", "1")
    everything = {**BOTH, working: working}
    row = table([said(working, "site_link", ref_id=REGISTER)], "working", everything)[working]
    assert row["site_link"] == SURVEY


def test_a_year_and_a_period_given_as_dates() -> None:
    stated = [said(SURVEY, "discovery_year", starts="1871-03"), said(SURVEY, "record_updated", starts="2001")]
    [row] = table(stated).values()
    assert (row["discovery_year"], row["record_updated"]) == (1871, "2001")
    event = record_id("event", "xx_example_register", "1")
    for stated, shown in [({"starts": "1902", "ends": "1905"}, "1902/1905"), ({"ends": "1905"}, "../1905")]:
        assert table([said(event, "period", **stated)], "event")[event]["period"] == shown


def test_a_flag() -> None:
    [row] = table([said(SURVEY, "field_checked", term="false")]).values()
    assert row["field_checked"] is False


@pytest.mark.parametrize(
    ("prop", "value"),
    [
        ("depth_m", {"text": "deep"}),
        ("depth_m", {"number": 12.0, "unit": "ft"}),  # never shown under the column's unit
        ("discovery_year", {"number": 1871.5}),
        ("field_checked", {"term": "maybe"}),
        ("position", {"text": "near the creek"}),
    ],
)
def test_a_value_that_the_column_cannot_hold_is_invalid(prop: str, value: Row) -> None:
    [row] = table([said(SURVEY, prop, **value)]).values()
    assert (row[prop], row[f"{prop}_missing"]) == (None, Missing.INVALID)


def test_each_reason_that_exists() -> None:
    stated = [
        said(WORKING, "working_type", term="ADIT"),  # an adit has no depth
        said(WORKING, "working_status", term=UNKNOWN_TERM),
        said(WORKING, "elevation_m", number=1.0, is_invalid=True),
    ]
    row = table(stated, "working")[WORKING]
    assert [row[f"{p}_missing"] for p in ("depth_m", "working_status", "elevation_m", "extent_m", "working_type")] == [
        Missing.NOT_APPLICABLE,
        Missing.UNKNOWN,
        Missing.INVALID,
        Missing.NOT_ASKED,
        None,
    ]


SIZES: dict[str, Any] = {
    "width_m": {"range": "float", "unit": {"ucum_code": "m"}},
    "length_m": {"range": "float", "unit": {"ucum_code": "m"}},
    "area_m2": computed(["length_m", "width_m"], "length_m * width_m", unit={"ucum_code": "m2"}),
}


def test_a_computed_property_is_worked_out_from_the_chosen_values(tmp_path: Path) -> None:
    ontology = vocabulary(tmp_path, SIZES)
    stated = [
        said(WORKING, "length_m", number=4.0, confidence=1.0),
        said(WORKING, "length_m", number=9.0, confidence=0.5),
        said(WORKING, "width_m", number=2.0),
    ]
    row = table(stated, "working", ontology=ontology)[WORKING]
    assert (row["area_m2"], row["area_m2_missing"], row["area_m2_qualifier"]) == (8.0, None, None)


def test_a_computed_property_whose_input_is_missing(tmp_path: Path) -> None:
    row = table([said(WORKING, "length_m", number=4.0)], "working", ontology=vocabulary(tmp_path, SIZES))[WORKING]
    assert (row["area_m2"], row["area_m2_missing"]) == (None, Missing.NOT_ASKED)


def test_an_expression_is_not_asked_where_it_has_no_input(tmp_path: Path) -> None:
    attributes = SIZES | {"sum_m": computed(["length_m", "width_m"], "coalesce(length_m, 0) + coalesce(width_m, 0)")}
    ontology = vocabulary(tmp_path, attributes)
    assert table([said(WORKING, "width_m", number=2.0)], "working", ontology=ontology)[WORKING]["sum_m"] == 2.0
    assert table([], "working", {WORKING: WORKING}, ontology=ontology)[WORKING]["sum_m"] is None


def test_what_is_worked_out_drops_its_reason_and_keeps_a_qualifier(tmp_path: Path) -> None:
    ontology = vocabulary(tmp_path, SIZES)
    stated = [
        said(WORKING, "length_m", number=4.0, qualifier="at least"),
        said(WORKING, "width_m", number=2.0),
        said(WORKING, "area_m2", term=UNKNOWN_TERM),
    ]
    row = table(stated, "working", ontology=ontology)[WORKING]
    assert (row["area_m2"], row["area_m2_missing"], row["area_m2_qualifier"]) == (8.0, None, "about")


def test_a_stated_value_stands(tmp_path: Path) -> None:
    ontology = vocabulary(tmp_path, SIZES)
    stated = [said(WORKING, p, number=n) for p, n in (("length_m", 4.0), ("width_m", 2.0), ("area_m2", 7.0))]
    assert table(stated, "working", ontology=ontology)[WORKING]["area_m2"] == 7.0


def test_a_computed_property_that_does_not_apply_is_not_worked_out(tmp_path: Path) -> None:
    attributes: dict[str, Any] = {
        "shape": {"range": "shape"},
        "width_m": METRES,
        "twice": computed(["width_m"], "2 * width_m", unit={"ucum_code": "m"}),
    }
    attributes["twice"]["annotations"]["applies"] = "shape IN ('ROUND')"
    ontology = vocabulary(tmp_path, attributes, {"shape": {"permissible_values": {"ROUND": {}, "FLAT": {}}}})
    stated = [said(WORKING, "shape", term="FLAT"), said(WORKING, "width_m", number=1.0)]
    row = table(stated, "working", ontology=ontology)[WORKING]
    assert (row["twice"], row["twice_missing"]) == (None, Missing.NOT_APPLICABLE)


def test_computed_from_computed_and_from_lists(tmp_path: Path) -> None:
    attributes: dict[str, Any] = {
        "double": computed(["total"], "2 * total", unit={"ucum_code": "m"}),
        "total": computed(["parts"], "list_sum(list_transform(parts, lambda p: p.value))", unit={"ucum_code": "m"}),
        "parts": METRES | {"multivalued": True, "annotations": {"choose": "every", "of": "shade"}},
        "names": {"range": "string", "multivalued": True, "annotations": {"choose": "every"}},
        "loud": computed(["names"], "list_transform(names, lambda x: upper(x))", "string", multivalued=True),
    }
    attributes["loud"]["annotations"]["choose"] = "every"
    ontology = vocabulary(tmp_path, attributes, {"shade": {"permissible_values": {"A": {}, "B": {}}}})
    stated = [
        said(WORKING, "parts", of="A", number=1.0, unit="m"),
        said(WORKING, "parts", of="B", number=2.0, unit="m", qualifier="about"),
        said(WORKING, "names", text="a"),
    ]
    row = table(stated, "working", ontology=ontology)[WORKING]
    assert (row["total"], row["double"], row["loud"]) == (3.0, 6.0, ["A"])
    assert (row["total_qualifier"], row["double_qualifier"]) == ("about", "about")


def test_an_error_of_an_expression_leaves_the_value_missing(tmp_path: Path) -> None:
    broken = "CAST(concat('x', width_m) AS DOUBLE)"
    attributes: dict[str, Any] = {"width_m": METRES, "made": computed(["width_m"], broken)}
    row = table([said(WORKING, "width_m", number=1.0)], "working", ontology=vocabulary(tmp_path, attributes))[WORKING]
    assert (row["made"], row["made_missing"]) == (None, Missing.NOT_ASKED)


@pytest.mark.parametrize(
    "expression",
    [
        "(SELECT max(1) FROM duckdb_settings())",
        "width_m IN (SELECT * FROM read_csv('/etc/passwd'))",
        "read_text('/etc/passwd')",
        "getenv('HOME')",
        "current_setting('access_mode')",
        "getvariable('x')",
        "system.main.abs(width_m)",
        "length_m + 1",
        "*",
        "max(width_m)",
        "row_number() OVER ()",
        "?",
        "1; DROP TABLE x",
        "width_m FROM duckdb_secrets()",
        "width_m WHERE true",
        "width_m, 1",
        "width_m) FROM duckdb_secrets() --",
        "list_transform([1], lambda v: length_m)",
        "list_transform([width_m], x -> x)",
    ],
)
def test_an_expression_that_could_read_anything_else_is_refused(tmp_path: Path, expression: str) -> None:
    attributes: dict[str, Any] = {
        "width_m": {"range": "float"},
        "length_m": {"range": "float"},
        "twice": computed(["width_m"], expression),
    }
    with pytest.raises(ValueError, match=r"working\.twice: expression"):
        vocabulary(tmp_path, attributes)


@pytest.mark.parametrize(
    ("attributes", "why"),
    [
        ({"a": {}, "a_missing": {}}, "two columns named `a_missing`"),
        ({"a": {}, "A": {}}, "two columns named `A`"),
        ({"d": {"range": "float"}, "d_unit": {}}, "two columns named `d_unit`"),
        ({"id": {}}, "a common column"),
        ({"source": {}}, "a common column"),
        ({"a": {}, "b": {"annotations": {"from": ["a"]}}}, "both from and expression"),
        ({"b": {"annotations": {"expression": "1"}}}, "both from and expression"),
        ({"a": computed(["b"], "b"), "b": computed(["a"], "a")}, "computed from one another: a, b"),
    ],
)
def test_a_vocabulary_whose_table_cannot_be_built_is_refused(
    tmp_path: Path, attributes: Mapping[str, Any], why: str
) -> None:
    with pytest.raises(ValueError, match=why):
        vocabulary(tmp_path, attributes)


def many() -> tuple[list[Row], dict[str, str]]:
    """Forty records of ten sites and a working that refers to one of them."""
    random.seed(11)
    records = [record_id("site", "xx_example_survey", str(i)) for i in range(40)]
    things = {r: records[i % 10] for i, r in enumerate(records)}
    values: dict[str, list[Row]] = {
        "name": [{"text": t} for t in "abc"],
        "depth_m": [{"number": n / 20, "unit": "m", "qualifier": q} for n in range(8) for q in (None, "about")],
        "commodity": [{"term": t} for t in ("AU", "CU", UNKNOWN_TERM)],
        "working_count": [{"of": o, "number": float(n)} for o in ("SHAFT", "PIT") for n in range(3)],
        "position": [{"geometry_wkb": point(m), "accuracy_m": a} for m in (0, 7, 14, 21) for a in (None, 8.0)],
        "same_as": [{"ref_id": r} for r in records[:5]],
    }
    stated = [
        said(record, prop, **random.choice(of_prop), id=f"{record}{prop}{i}", confidence=random.choice((0.5, 1.0)))
        for record in records
        for prop, of_prop in values.items()
        for i in range(2)
    ]
    return stated, things


def test_the_input_order_changes_nothing() -> None:
    stated, things = many()
    first = table(stated, things=things)
    for _ in range(3):
        random.shuffle(stated)
        assert table(stated, things=things) == first


def test_slices_give_the_rows_of_the_whole() -> None:
    stated, things = many()
    whole = table(stated, things=things)
    slices: dict[str, Row] = {}
    for part in (0, 1, 2):
        of_slice = {r: t for r, t in things.items() if list(dict.fromkeys(things.values())).index(t) % 3 == part}
        slices |= table([s for s in stated if s["record_id"] in of_slice], things=of_slice, targets=things)
    assert slices == whole


def test_files_give_the_rows_that_tables_give(tmp_path: Path) -> None:
    stated = pa.Table.from_pylist(LADY_JANE, STATEMENT_SCHEMA)
    members = members_of(BOTH)
    with duckdb.connect() as con:
        shown = cells(con, ONTOLOGY, statements=stated, members=members, targets=members).read_all()
        held = kind_table(
            con, ONTOLOGY, "site", statements=stated, members=members, targets=members, cells=shown
        ).read_all()
        for name, each in (("s", stated), ("m", members), ("c", shown)):
            pq.write_table(each, tmp_path / f"{name}.parquet")
        read = kind_table(
            con,
            ONTOLOGY,
            "site",
            statements=[tmp_path / "s.parquet"],
            members=[tmp_path / "m.parquet"],
            targets=[tmp_path / "m.parquet"],
            cells=[tmp_path / "c.parquet"],
        ).read_all()
    assert read == held


def test_a_value_the_column_cannot_hold_hides_none_that_it_can() -> None:
    stated = [said(SURVEY, "depth_m", number=12.0, unit="ft"), said(REGISTER, "depth_m", number=5.0, unit="m")]
    [row] = table(stated, things=BOTH).values()
    assert (row["depth_m"], row["depth_m_missing"]) == (5.0, None)
    [cell] = [c for c in chosen(stated, BOTH)[0]]
    assert (cell["statement_id"], cell["said_count"]) == (stated[1]["id"], 1)
    assert chosen(stated[:1])[1] == {(SURVEY, "depth_m"): Missing.INVALID}


@pytest.mark.parametrize(
    "value", [{"starts": "soon"}, {"text": "soon"}, {"starts": "1902-13"}, {"starts": "1902", "ends": "later"}]
)
def test_text_that_is_no_date_is_invalid(value: Row) -> None:
    event = record_id("event", "xx_example_register", "1")
    row = table([said(event, "period", **value)], "event")[event]
    assert (row["period"], row["period_missing"]) == (None, Missing.INVALID)


def test_a_year_for_a_period_is_its_end_where_the_largest_is_taken() -> None:
    stated = [
        said(SURVEY, "first_worked_year", starts="1902", ends="1905"),
        said(SURVEY, "last_worked_year", starts="1902", ends="1905"),
        said(SURVEY, "last_worked_year", number=1904.0, confidence=1.0),
    ]
    [row] = table(stated).values()
    assert (row["first_worked_year"], row["first_worked_year_qualifier"]) == (1902, "about")
    assert (row["last_worked_year"], row["last_worked_year_qualifier"]) == (1905, "about")


def test_what_a_text_and_a_direction_are_about_is_kept() -> None:
    stated = [said(SURVEY, "narrative", text="t", of="HISTORY"), said(SURVEY, "orientation", number=40.0, of="DIP")]
    [row] = table(stated).values()
    assert row["narrative"] == [{"of": "HISTORY", "value": "t"}]
    assert row["orientation"] == [{"of": "DIP", "value": 40.0}]


def test_every_value_comes_before_what_is_said_beside_them() -> None:
    names = kind_schema(ONTOLOGY, "site").names
    values = 1 + len(ONTOLOGY.classes["site"].attributes)
    assert names[:values] == ["id", *ONTOLOGY.classes["site"].attributes]


@pytest.mark.parametrize(
    ("expression", "range_", "why"),
    [
        ("width_m", "boolean", None),
        ("[width_m]", "float", "a list where one value is held"),
        ("lower(width_m)", "string", "does not bind"),
        ("width_m + lower('a')", "float", "does not bind"),
    ],
)
def test_an_expression_is_bound_when_the_vocabulary_is_read(
    tmp_path: Path, expression: str, range_: str, why: str | None
) -> None:
    attributes: dict[str, Any] = {"width_m": METRES, "made": computed(["width_m"], expression, range_)}
    if why is None:
        vocabulary(tmp_path, attributes)
        return
    with pytest.raises(ValueError, match=why):
        vocabulary(tmp_path, attributes)


@pytest.mark.parametrize(
    ("expression", "range_", "more"),
    [
        ("2.7", "integer", {}),
        ("'NOPE'", "shade", {}),
        ("'soon'", "date", {}),
        ("1", "boolean", {}),
        ("[NULL]", "string", {"multivalued": True}),
    ],
)
def test_what_is_worked_out_is_checked_as_what_is_stated(
    tmp_path: Path, expression: str, range_: str, more: dict[str, Any]
) -> None:
    made = computed(["width_m"], expression, range_, **more)
    if more:
        made["annotations"]["choose"] = "every"
    ontology = vocabulary(tmp_path, {"width_m": METRES, "made": made}, {"shade": {"permissible_values": {"A": {}}}})
    row = table([said(WORKING, "width_m", number=1.0)], "working", ontology=ontology)[WORKING]
    assert (row["made"], row["made_missing"]) == (None, Missing.INVALID)


def test_an_expression_may_not_read_a_quantity_with_no_one_unit(tmp_path: Path) -> None:
    attributes: dict[str, Any] = {"grade": {"range": "float"}, "twice": computed(["grade"], "2 * grade")}
    with pytest.raises(ValueError, match="no one unit: grade"):
        vocabulary(tmp_path, attributes)


@pytest.mark.parametrize(
    ("predicate", "why"),
    [
        ("shape IN ('ROUND') AND random() > 0", "may not call `random`"),
        ("shape = (SELECT 'ROUND')", "may not hold a subquery"),
        ("shape IN ('ROUND') LIMIT 1", "is not one expression"),
    ],
)
def test_an_applies_that_is_no_plain_predicate_is_refused(tmp_path: Path, predicate: str, why: str) -> None:
    attributes: dict[str, Any] = {"shape": {"range": "shape"}, "size": {"annotations": {"applies": predicate}}}
    with pytest.raises(ValueError, match=why):
        vocabulary(tmp_path, attributes, {"shape": {"permissible_values": {"ROUND": {}}}})


def test_an_applies_may_end_in_a_comment(tmp_path: Path) -> None:
    attributes: dict[str, Any] = {
        "shape": {"range": "shape"},
        "size": {"annotations": {"applies": "shape IN ('ROUND') -- only these"}},
    }
    ontology = vocabulary(tmp_path, attributes, {"shape": {"permissible_values": {"ROUND": {}, "FLAT": {}}}})
    row = table([said(WORKING, "shape", term="FLAT")], "working", ontology=ontology)[WORKING]
    assert row["size_missing"] == Missing.NOT_APPLICABLE


@pytest.mark.parametrize("bound", ["_THINGS", "_BYTES"])
def test_a_table_gathered_in_parts_of_either_bound_is_the_same(monkeypatch: pytest.MonkeyPatch, bound: str) -> None:
    stated, things = many()
    whole = table(stated, things=things)
    monkeypatch.setattr(kinds, bound, 1)
    assert list(table(stated, things=things).items()) == list(whole.items())
