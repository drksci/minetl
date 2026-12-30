"""The query of a block: each key and part of the closed list, and what the writer always does (design section 4)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from minetl.contracts.keys import record_id
from minetl.unify.mapping import Block, MappingError, query_reads
from minetl.unify.select import identified, open_table, select_of, shape, table_columns

pytestmark = pytest.mark.fast
RECORD = {"kind": "site", "key_space": "xx_example_a", "key": "id"}
RANGES = {
    "name": "name",
    "status": "working_status",
    "depth_m": "float",
    "year": "year",
    "description": "string",
    "position": "geometry",
}


def stored(tmp_path: Path, columns: dict[str, Any], name: str = "a.parquet", **options: Any) -> Path:
    path = tmp_path / name
    rows = len(next(iter(columns.values())))
    hashes = [f"{name}-{n}" for n in range(rows)]
    pq.write_table(pa.table({**columns, "minetl_row_hash": hashes}), path, **options)
    return path


def said(
    tmp_path: Path,
    columns: dict[str, Any],
    rows: dict[str, Any],
    *,
    queries: dict[str, str] | None = None,
    **block: Any,
) -> list[dict[str, Any]]:
    """The statements of one block over a table of `columns`, in the order of the table and of the mapping."""
    con = open_table([stored(tmp_path, columns)])
    made = Block.model_validate({"record": RECORD, "columns": rows, **block})
    relation = shape(con, made, queries or {})
    sql = select_of(made, relation, table_columns(con, relation), RANGES)
    found = con.sql(f"SELECT * FROM ({sql}) ORDER BY _row, col, item, place, property").to_arrow_table()
    return [{k: v for k, v in row.items() if v is not None} for row in found.to_pylist()]


def pick(rows: list[dict[str, Any]], *fields: str) -> list[tuple[Any, ...]]:
    return [tuple(row.get(f) for f in fields) for row in rows]


def test_is_gives_a_statement_with_the_record_the_row_and_the_column(tmp_path: Path) -> None:
    (one,) = said(tmp_path, {"id": [7], "n": ["Lady Jane"]}, {"n": "name"})
    assert one == {
        "key": ["7"],
        "_row": "a.parquet-0",
        "col": "n",
        "property": "name",
        "vtype": "text",
        "said": "Lady Jane",
        "word": "Lady Jane",
        "text": "Lady Jane",
    }


def test_text_is_trimmed_and_empty_is_no_value(tmp_path: Path) -> None:
    found = said(tmp_path, {"id": [1, 2, 3], "n": ["  A  ", "   ", None]}, {"n": "name"})
    assert pick(found, "text", "said") == [("A", "A")]


def test_a_whole_number_served_as_a_decimal_is_the_whole_number(tmp_path: Path) -> None:
    columns = {"id": [5.0], "n": ["5.0"], "code": [3.0]}
    found = said(tmp_path, columns, {"n": "name", "code": {"is": "status", "by": "code"}})
    assert pick(found, "key", "col", "word", "said") == [
        (["5"], "code", "3", "3"),  # our cast of a decimal column
        (["5"], "n", "5", "5.0"),  # the publisher's own text stays
    ]


def test_a_row_with_no_key_is_of_no_record(tmp_path: Path) -> None:
    assert said(tmp_path, {"id": [None, " "], "n": ["a", "b"]}, {"n": "name"}) == []


def test_a_key_of_two_columns_needs_both(tmp_path: Path) -> None:
    columns = {"id": [1, 2], "part": ["x", None], "n": ["a", "b"]}
    found = said(tmp_path, columns, {"n": "name"}, record={**RECORD, "key": ["id", "part"]})
    assert pick(found, "key") == [(["1", "x"],)]


def test_nothing_is_no_value_as_a_word_or_as_a_number(tmp_path: Path) -> None:
    columns = {"id": [1, 2, 3], "d": [-999.0, 0.0, 4.5], "n": ["Unknown", "A", "none "]}
    rows = {"d": {"is": "depth_m", "nothing": [-999, 0]}, "n": {"is": "name", "nothing": ["unknown", "None"]}}
    assert pick(said(tmp_path, columns, rows), "col", "said") == [("n", "A"), ("d", "4.5")]


def test_split_gives_a_statement_for_each_value_with_its_place(tmp_path: Path) -> None:
    found = said(tmp_path, {"id": [1], "n": [" A ; ;B;none"]}, {"n": {"is": "name", "split": ";", "nothing": ["none"]}})
    assert pick(found, "text", "place") == [("A", 1), ("B", 3)]


def test_a_quantity_is_a_number_with_the_unit_as_written_or_as_the_row_says(tmp_path: Path) -> None:
    columns = {"id": [1, 2], "d": ["1,200 metres", "deep"]}
    found = said(tmp_path, columns, {"d": {"is": "depth_m", "unit": "[ft_i]"}})
    assert pick(found, "number", "unit_word", "unit", "unit_col", "said") == [
        (1200.0, "metres", "[ft_i]", "d", "1,200 metres"),
        (None, None, "[ft_i]", "d", "deep"),  # stated, so kept for `map_table` to mark
    ]


def test_part_unit_from_to_qualifier_zone_label_note_accuracy(tmp_path: Path) -> None:
    columns = {
        "id": [1], "d": [5.0], "u": ["m"], "lo": ["4"], "hi": ["6"], "q": ["at least"], "z": ["55"],
        "l": ["Depth"], "c": ["from a report"], "c2": ["old"], "a": ["10 m"],
    }  # fmt: skip
    rows = {
        "d": "depth_m",
        **{
            name: {"part": part, "with": "d"}
            for name, part in [
                ("u", "unit"),
                ("lo", "from"),
                ("hi", "to"),
                ("q", "qualifier"),
                ("z", "zone"),
                ("l", "label"),
                ("c", "note"),
                ("c2", "note"),
                ("a", "accuracy"),
            ]
        },
    }
    (one,) = said(tmp_path, columns, rows)
    assert {k: one[k] for k in ("number", "unit_word", "unit_col", "starts", "ends", "qualifier", "zone", "label")} == {
        "number": 5.0,
        "unit_word": "m",
        "unit_col": "u",
        "starts": "4",
        "ends": "6",
        "qualifier": "at least",
        "zone": "55",
        "label": "Depth",
    }
    assert one["note"] == "c: from a report; c2: old" and one["accuracy_m"] == 10.0


def test_nothing_of_an_accuracy_is_said_of_its_number(tmp_path: Path) -> None:
    columns = {"id": [1], "n": ["x"], "a": ["0 metres"]}
    (one,) = said(tmp_path, columns, {"n": "name", "a": {"part": "accuracy", "with": "n", "nothing": [0]}})
    assert "accuracy_m" not in one


def test_parts_lat_and_lon_are_a_point_and_point_is_says_what_it_stands_for(tmp_path: Path) -> None:
    columns = {"id": [1, 2], "y": [-23.5, -23.5], "x": [148.25, None]}
    rows = {"y": {"is": "position", "part": "lat"}, "x": {"part": "lon", "with": "y"}}
    (one,) = said(tmp_path, columns, rows, point_is="SITE_CENTRE")
    assert (one["vtype"], one["lat"], one["lon"], one["point_is"]) == ("geometry", -23.5, 148.25, "SITE_CENTRE")
    with pytest.raises(MappingError, match="longitude"):
        said(tmp_path, columns, {"y": {"is": "position", "part": "lat"}})


def test_a_geometry_column_is_passed_through(tmp_path: Path) -> None:
    (one,) = said(tmp_path, {"id": [1], "g": pa.array([b"\x01\x02"], pa.binary())}, {"g": "position"})
    assert (one["vtype"], one["geometry"]) == ("geometry", b"\x01\x02") and "said" not in one


def test_a_period_may_have_only_an_end_and_a_date_has_no_time(tmp_path: Path) -> None:
    columns = {"id": [1, 2], "s": [None, None], "e": ["1901", None], "y": ["1990-05-06 00:00:00", None]}
    rows = {"s": {"is": "activity_period", "part": "from"}, "e": {"part": "to", "with": "s"}, "y": "year"}
    found = said(tmp_path, columns, rows)
    assert pick(found, "col", "vtype", "starts", "ends") == [
        ("s", "time", None, "1901"),
        ("y", "time", "1990-05-06", "1990-05-06"),
    ]


def test_to_is_a_relation_to_a_key(tmp_path: Path) -> None:
    to = {"kind": "place", "key_space": "xx_places"}
    (one,) = said(tmp_path, {"id": [1], "p": [12.0]}, {"p": {"is": "within", "to": to}})
    assert (one["vtype"], one["ref_kind"], one["ref_space"], one["ref_key"]) == ("relation", "place", "xx_places", "12")


def test_by_leaves_the_word_for_the_codes(tmp_path: Path) -> None:
    (one,) = said(tmp_path, {"id": [1], "s": ["Aband."]}, {"s": {"is": "status", "by": "label"}})
    assert (one["vtype"], one["word"]) == ("term", "Aband.") and "term" not in one


def test_of_is_a_term_or_a_column_whose_term_may_be_in_the_codes(tmp_path: Path) -> None:
    columns = {"id": [1], "t": ["x"], "k": ["SHAFTS"], "m": ["plain"]}
    rows = {
        "t": {"is": "description", "of": "text_kind.LOCALITY"},
        "k": {"by": "label"},
        "m": {"is": "name", "of": "k"},
    }
    found = said(tmp_path, columns, rows)
    assert pick(found, "col", "of", "of_col", "of_word") == [
        ("m", None, "k", "SHAFTS"),
        ("t", "LOCALITY", None, None),
    ]
    (one,) = said(tmp_path, columns, {"m": {"is": "name", "of": "k"}})
    assert one["of"] == "SHAFTS"


def test_names_says_that_another_column_names_the_property(tmp_path: Path) -> None:
    columns = {"id": [1, 2], "type": ["MINERALS", None], "v": ["Au", "Ag"]}
    (one,) = said(tmp_path, columns, {"type": {"names": "v"}, "v": {"by": "label"}})
    assert (one["col"], one["names_col"], one["named"], one["vtype"]) == ("v", "type", "MINERALS", "term")
    assert "property" not in one


def test_several_is_waits_for_applies(tmp_path: Path) -> None:
    (one,) = said(tmp_path, {"id": [1], "d": [3.0]}, {"d": {"is": ["depth_m", "length_m"]}})
    assert one["candidates"] == ["depth_m", "length_m"] and "property" not in one and one["number"] == 3.0


def test_a_constant_is_said_of_every_row(tmp_path: Path) -> None:
    constant = {"status": "OPEN_CUT", "description": "a", "depth_m": 2.0}
    found = said(tmp_path, {"id": [1]}, {}, constant=constant)
    assert pick(found, "property", "vtype", "term", "text", "number") == [
        ("depth_m", "quantity", None, None, 2.0),
        ("description", "text", None, "a", None),
        ("status", "term", "OPEN_CUT", None, None),
    ]


def test_a_fact_that_a_query_gives_on_several_rows_is_said_once(tmp_path: Path) -> None:
    sql = "SELECT id, _row, x AS a, 'site' AS b FROM (SELECT *, unnest(['a', 'b']) AS x FROM T)"
    constant = {"status": "OPEN_CUT"}
    queries = {"q.sql": sql}
    rows = {"a": "name", "b": "name"}
    found = said(tmp_path, {"id": [1]}, rows, query="q.sql", queries=queries, constant=constant)
    assert pick(found, "col", "text") == [("a", "a"), ("a", "b"), ("b", "site"), (None, None)]


def test_a_query_gives_rows_and_items_and_its_label_is_the_publisher_s_text(tmp_path: Path) -> None:
    sql = (
        "SELECT id, _row, i AS item, x AS code, upper(x) AS word FROM (SELECT *, unnest(['a', 'b']) AS x,"
        " generate_subscripts(['a', 'b'], 1) AS i FROM T)"
    )
    found = said(
        tmp_path,
        {"id": [1]},
        {"code": "name", "word": {"part": "label", "with": "code"}},
        query="q.sql",
        queries={"q.sql": sql},
    )
    assert pick(found, "text", "item", "label", "_row") == [("a", 1, "A", "a.parquet-0"), ("b", 2, "B", "a.parquet-0")]


def test_only_a_query_gives_item_so_a_publisher_s_column_of_that_name_is_a_column(tmp_path: Path) -> None:
    (one,) = said(tmp_path, {"id": [1], "item": ["pump"]}, {"item": "name"})
    assert one["text"] == "pump" and "item" not in one


def test_two_rows_that_say_two_things_have_two_statement_ids(tmp_path: Path) -> None:
    con = open_table([stored(tmp_path, {"id": [1, 1], "n": ["granite", "slate"]})])
    block = Block.model_validate(
        {
            "record": RECORD,
            "query": "q.sql",
            "columns": {"a": "name", "b": "name"},
        }
    )
    # `Host_Rock`: two cells of one stored row under one property, told apart by the item
    queries = {"q.sql": "SELECT id, _row, 1 AS item, n AS a, n AS b FROM T"}
    relation = shape(con, block, queries)
    sql = identified(
        select_of(block, relation, table_columns(con, relation), RANGES), block.record, "xx_example_a:data:0"
    )
    found = con.execute(f"SELECT record_id, statement_id FROM ({sql})").fetchall()
    assert {r for r, _ in found} == {record_id("site", "xx_example_a", "1")}
    assert len({s for _, s in found}) == len(found) == 4
    again = con.execute(f"SELECT statement_id FROM ({sql})").fetchall()
    assert sorted(again) == sorted((s,) for _, s in found)


def test_names_and_values_are_quoted(tmp_path: Path) -> None:
    name, key = 'a "b"\'; DROP VIEW T; --', "k 'i' ; d"
    value = 'it\'s; "said"'
    columns = {key: ["x y"], name: [value], "o'f \";": ["w"]}
    rows = {name: {"is": "name", "of": "o'f \";", "split": "'", "nothing": ["'); --"]}}
    record = {"kind": "site", "key_space": "o'brien", "key": key}
    found = said(tmp_path, columns, rows, record=record, constant={"status": "it's"})
    assert pick(found, "col", "text", "of") == [(name, "it", "w"), (name, 's; "said"', "w"), (None, None, None)]


def test_ord_is_the_order_of_the_file_with_several_row_groups_and_threads(tmp_path: Path) -> None:
    n = 200_000
    first = stored(tmp_path, {"v": list(range(n))}, "part-00000.parquet", row_group_size=2048)
    second = stored(tmp_path, {"v": list(range(n, n + 5000))}, "part-00001.parquet", row_group_size=1000)
    assert pq.read_metadata(first).num_row_groups > 50
    con = open_table([first, second], {"threads": 4})
    assert con.execute("SELECT count(*) FILTER (v <> _ord), count(*) FROM T").fetchone() == (0, n + 5000)
    in_order = con.execute("SELECT list(v ORDER BY _ord) = list_sort(list(v)) FROM T").fetchone()
    assert in_order == (True,)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1; SELECT 2",
        "DELETE FROM T",
        "COPY T TO 'x.csv'",
        "PRAGMA version",
        "SHOW TABLES",
        "DESCRIBE T",
        "SET threads = 1",
        "SELECT * FROM other",
        "SELECT * FROM main.T",
        "SELECT * FROM '/etc/hosts'",
        "SELECT * FROM 'https://example.org/a.csv'",
        "SELECT * FROM read_parquet('a.parquet')",
        "SELECT * FROM read_text('/etc/hosts')",
        "SELECT * FROM duckdb_settings()",
        "SELECT (SELECT count(*) FROM information_schema.tables) FROM T",
        "SELECT * FROM T WHERE a IN (SELECT * FROM glob('*'))",
    ],
)
def test_a_query_is_one_select_of_the_table_alone(sql: str) -> None:
    with pytest.raises(MappingError):
        query_reads(sql)


@pytest.mark.parametrize(
    ("sql", "reads"),
    [
        ('WITH g AS (SELECT "A b" FROM T) SELECT * FROM g;  -- done', {"a b"}),
        ("SELECT v.x FROM T, LATERAL (VALUES (T.a)) v(x)", {"x", "a"}),
        ("SELECT k, n FROM (UNPIVOT (SELECT a, b FROM T) ON a, b INTO NAME k VALUE n)", {"k", "n", "a", "b"}),
    ],
)
def test_the_parser_lists_what_a_query_reads(sql: str, reads: set[str]) -> None:
    assert query_reads(sql) == reads


def test_a_connection_reads_no_other_file(tmp_path: Path) -> None:
    other = stored(tmp_path, {"v": [1]}, "other.parquet")
    con = open_table([stored(tmp_path, {"v": [1]})])
    refused: Sequence[str] = (f"FROM read_parquet('{other}')", "FROM read_text('/etc/hosts')")
    for sql in (*refused, "SET enable_external_access = true"):
        with pytest.raises(duckdb.Error):
            con.execute(sql)
