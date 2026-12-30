"""A mapping says what the closed list of design section 4 holds, and nothing else."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.core.arrow import added
from minetl.unify.mapping import (
    FILE,
    MappingError,
    check_columns,
    check_query,
    load_mapping,
    query_reads,
)
from minetl.unify.names import Aside, ColumnPart, FoundBy
from minetl.unify.select import open_table

pytestmark = pytest.mark.fast
SOURCE = "xx_example_a"
SCHEMA = Path(__file__).resolve().parents[4] / "src/minetl/contracts/schemas/mapping.json"
SITE = {"kind": "site", "key_space": "au_qld_minocc", "key": "SITE_NO"}
# `Location` of design section 4, with its query
LOCATION = """
Location:
  lang: en
  country: au-qld
  aside: {MGA_ZONE: projection, EASTING94: projection, NORTHING94: projection}
  blocks:
    - record: {kind: site, key_space: au_qld_minocc, key: SITE_NO}
      point_is: SITE_CENTRE
      columns:
        Mine Name: name
        LAT94: {is: position, part: lat}
        long94: {part: lon, with: LAT94}
    - query: Location.commodities.sql
      record: {kind: site, key_space: au_qld_minocc, key: SITE_NO}
      columns:
        code: {is: commodity, by: code}
"""
QUERY = 'SELECT SITE_NO, _row, 1 AS item, "All Commodities" AS code FROM T'


def load(tmp_path: Path, text: str) -> Any:
    folder = tmp_path / "mappings" / SOURCE
    folder.mkdir(parents=True, exist_ok=True)
    (folder / FILE).write_text(text)
    (folder / "Location.commodities.sql").write_text(QUERY)
    return load_mapping(tmp_path, SOURCE)


def table(**said: Any) -> str:
    return yaml.safe_dump({"data": said})


def block(**columns: Any) -> str:
    return table(blocks=[{"record": SITE, "columns": columns}])


def test_location_loads_as_two_blocks(tmp_path: Path) -> None:
    mapping = load(tmp_path, LOCATION)
    plain, listed = mapping.tables["Location"].blocks
    assert plain.query is None and plain.columns["Mine Name"].is_ == ["name"]
    assert plain.record.key == ["SITE_NO"]
    assert plain.columns["long94"].with_ == "LAT94"
    assert listed.query is not None and mapping.queries == {listed.query: QUERY}


def test_a_record_may_say_that_its_table_lists_the_key_space(tmp_path: Path) -> None:
    mapping = load(tmp_path, table(blocks=[{"record": {**SITE, "lists": True}}]))
    assert mapping.tables["data"].blocks[0].record.lists
    assert not any(b.record.lists for b in load(tmp_path, LOCATION).tables["Location"].blocks)


@pytest.mark.parametrize(
    "text",
    [
        table(surprise=1),
        table(blocks=[{"record": SITE, "surprise": 1}]),
        table(blocks=[{"record": {**SITE, "surprise": 1}}]),
        block(a={"is": "name", "surprise": 1}),
        block(a={"to": {"kind": "site", "key_space": "x", "surprise": 1}, "is": "site"}),
    ],
)
def test_an_unknown_key_fails_and_names_the_file_and_the_key(tmp_path: Path, text: str) -> None:
    with pytest.raises(MappingError, match=r"(?s)mapping\.yaml.*surprise.*Extra inputs"):
        load(tmp_path, text)


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (table(aside={"a": "out_of_scope"}), "never of a column"),
        (table(aside="out_of_scope", lang="en"), "says nothing else"),
        (table(aside="out_of_scope", copied_m=10), "says nothing else"),
        (table(copied_m=-1), "copied_m"),
        (table(aside={"a": "boring"}), "boring"),
        (block(a={"part": "lat"}), "part of nothing"),
        (block(a={"is": "name", "with": "a"}), "needs a `part`"),
        (block(a={"unit": "m"}), "says nothing"),
        (table(blocks=[{"record": SITE, "query": "gone.sql"}]), "gone.sql"),
        (table(blocks=[{"record": SITE, "query": "../x.sql"}]), "pattern"),
    ],
)
def test_what_the_list_does_not_hold_is_refused(tmp_path: Path, text: str, why: str) -> None:
    with pytest.raises(MappingError, match=why):
        load(tmp_path, text)


def test_a_whole_table_is_out_of_scope(tmp_path: Path) -> None:
    assert load(tmp_path, table(aside="out_of_scope")).tables["data"].aside == Aside.OUT_OF_SCOPE


def test_a_bare_of_is_a_column(tmp_path: Path) -> None:
    rows = {"n": {"is": "working_count", "of": "kind"}, "t": {"is": "narrative", "of": "text_kind.LOCALITY"}}
    checked(tmp_path, ["SITE_NO", "n", "t", "kind"], blocks=[plain(rows)])
    with pytest.raises(MappingError, match="kind"):
        checked(tmp_path, ["SITE_NO", "n", "t"], blocks=[plain(rows)])


@pytest.mark.parametrize(
    ("rows", "why"),
    [
        ({"a": {"part": "label", "with": "code"}}, "states nothing.*code"),
        ({"a": {"part": "label", "with": "code"}, "code": {"by": "label"}}, "states nothing.*code"),
        ({"a": {"names": "code"}}, "states nothing.*code"),
        ({"a": "name", "b": {"part": "label", "with": "a"}, "c": {"part": "label", "with": "a"}}, "twice.*label"),
        ({"a": "name", "b": {"part": "unit", "with": "a"}, "c": {"part": "unit", "with": "a"}}, "twice.*unit"),
        ({"a": {"by": "label"}, "b": {"names": "a"}, "c": {"names": "a"}}, "twice.*a"),
    ],
)
def test_a_row_that_would_be_dropped_is_refused_at_load(tmp_path: Path, rows: dict[str, Any], why: str) -> None:
    with pytest.raises(MappingError, match=why):
        load(tmp_path, block(**rows))


def test_a_column_may_have_several_notes(tmp_path: Path) -> None:
    note = {"part": "note", "with": "a"}
    load(tmp_path, block(a="name", b=note, c=note))


def test_the_names_are_those_of_the_published_mapping_table() -> None:
    columns = json.loads(SCHEMA.read_text())["properties"]
    for name, names in (("part", ColumnPart), ("by", FoundBy), ("aside", Aside)):
        assert set(columns[name]["enum"]) == set(names)


def test_a_column_that_is_said_twice_is_refused(tmp_path: Path) -> None:
    text = LOCATION.replace("        Mine Name: name\n", "        Mine Name: name\n        Mine Name: other_name\n")
    with pytest.raises(MappingError, match=r"given twice.*Mine Name"):
        load(tmp_path, text)


def checked(tmp_path: Path, columns: list[str], query: str = QUERY, ours: str = "", **said: Any) -> None:
    """`check_columns` of the table `data` over a stored table of `columns`, and of one that our reader added."""
    path = tmp_path / "a.parquet"
    stored = pa.table({c: ["x"] for c in [*columns, "minetl_row_hash"]})
    if ours:
        stored = stored.append_column(added(ours, pa.string()), pa.array(["x"]))
    pq.write_table(stored, path)
    mapping = load(tmp_path, table(**said))
    check_columns(open_table([path]), mapping.tables["data"], {"Location.commodities.sql": query}, [path])


def plain(columns: dict[str, Any], **record: Any) -> dict[str, Any]:
    return {"record": {**SITE, **record}, "columns": columns}


LISTED = {**plain({"code": {"is": "commodity"}}), "query": "Location.commodities.sql"}


def test_a_column_is_set_aside_has_a_row_is_a_key_is_an_of_or_is_read(tmp_path: Path) -> None:
    blocks = [plain({"n": {"is": "working_count", "of": "kind"}}), LISTED]
    columns = ["SITE_NO", "n", "kind", "All Commodities", "zone"]
    checked(tmp_path, columns, aside={"zone": "projection"}, blocks=blocks)
    with pytest.raises(MappingError, match="extra"):
        checked(tmp_path, [*columns, "extra"], aside={"zone": "projection"}, blocks=blocks)


def test_a_table_of_two_blocks_says_no_column_twice(tmp_path: Path) -> None:
    text = plain({"Mine Name": "name"})
    checked(tmp_path, ["SITE_NO", "Mine Name", "All Commodities"], blocks=[text, LISTED])
    found = load(tmp_path, table(blocks=[text, LISTED])).tables["data"]
    said = [(c, p) for b in found.blocks for c, row in b.columns.items() for p in row.is_]
    assert said == [("Mine Name", "name"), ("code", "commodity")]


@pytest.mark.parametrize(
    ("columns", "block", "query", "why"),
    [
        (["SITE_NO"], plain({"gone": "name"}), QUERY, "gone"),
        (["a"], plain({"a": "name"}), QUERY, "SITE_NO"),
        (["SITE_NO", "a"], plain({"a": {"part": "label", "with": "gone"}}), QUERY, "gone"),
        (["SITE_NO", "All Commodities"], LISTED, "SELECT SITE_NO, _row, 1 AS item FROM T", "code"),
        (["SITE_NO", "All Commodities"], LISTED, QUERY.replace("AS code", "AS code, 1 AS more"), "more"),
        (["SITE_NO", "All Commodities"], LISTED, 'SELECT SITE_NO, "All Commodities" AS code FROM T', "_row"),
        (["SITE_NO", "All Commodities", "extra"], LISTED, QUERY, "extra"),
    ],
)
def test_a_column_that_is_not_accounted_for_fails_and_is_named(
    tmp_path: Path, columns: list[str], block: dict[str, Any], query: str, why: str
) -> None:
    with pytest.raises(MappingError, match=why):
        checked(tmp_path, columns, query, blocks=[block])


def test_a_whole_table_out_of_scope_accounts_for_every_column(tmp_path: Path) -> None:
    checked(tmp_path, ["a", "b"], aside="out_of_scope")


def test_a_query_that_is_not_one_select_fails_at_load(tmp_path: Path) -> None:
    folder = tmp_path / "mappings" / SOURCE
    folder.mkdir(parents=True)
    (folder / FILE).write_text(table(blocks=[LISTED]))
    (folder / "Location.commodities.sql").write_text("DELETE FROM T")
    with pytest.raises(MappingError, match="one SELECT"):
        load_mapping(tmp_path, SOURCE)


def test_a_table_may_say_how_near_a_copied_position_lies(tmp_path: Path) -> None:
    mapping = load(tmp_path, table(distance_m=250, copied_m=10))
    assert [(t.distance_m, t.copied_m) for t in mapping.tables.values()] == [(250, 10)]
    assert "copied_m" in json.loads(SCHEMA.read_text())["properties"]


def test_a_column_that_our_reader_added_needs_no_row(tmp_path: Path) -> None:
    checked(tmp_path, ["SITE_NO"], ours="geometry_wkb", blocks=[plain({})])


@pytest.mark.parametrize(
    "query",
    [
        "SELECT SITE_NO, _row, a AS code FROM T",
        "SELECT * FROM (SELECT SITE_NO, _row, a AS code FROM T)",
        "SELECT SITE_NO, _row, a AS code FROM T ORDER BY Extra",
        "SELECT SITE_NO, _row, a AS code FROM T AS s WHERE s.extra IS NOT NULL",
        "SELECT * EXCLUDE (a, extra), a AS code FROM (SELECT SITE_NO, _row, a, extra FROM T) WHERE extra > ''",
        "SELECT SITE_NO, _row, COLUMNS('^(a)$') AS code FROM T",
        "WITH g AS (SELECT * FROM T) SELECT SITE_NO, _row, a AS code FROM g",
        "SELECT SITE_NO, _row, v AS code FROM (UNPIVOT (SELECT SITE_NO, _row, a, extra FROM T)"
        " ON a, extra INTO NAME k VALUE v)",
    ],
)
def test_a_query_reads_what_duckdb_s_plan_reads(tmp_path: Path, query: str) -> None:
    reads_extra = "extra" in query.lower()
    blocks = [{**LISTED, "record": {**SITE, "key": "SITE_NO"}}]
    aside = {} if reads_extra else {"Extra": "system"}
    checked(tmp_path, ["SITE_NO", "a", "Extra"], query, blocks=blocks, aside=aside)


@pytest.mark.parametrize(
    "query",
    [
        "SELECT SITE_NO, _row, a AS code FROM (SELECT SITE_NO, _row, a, 1 AS extra FROM T ORDER BY extra)",
        "SELECT SITE_NO, _row, list_transform([a], lambda extra: extra)[1] AS code FROM T",
        "SELECT SITE_NO, _row, a AS code FROM (SELECT SITE_NO, _row, a, extra FROM T)",
        "SELECT * EXCLUDE (Extra, a), a AS code FROM T",
    ],
)
def test_a_name_that_is_not_read_accounts_for_no_column(tmp_path: Path, query: str) -> None:
    with pytest.raises(MappingError, match="Extra"):
        checked(tmp_path, ["SITE_NO", "a", "Extra"], query, blocks=[LISTED])


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT first(ID) AS code FROM T",
        "SELECT any_value(ID) AS code FROM T",
        "SELECT arbitrary(ID) AS code FROM T",
        "SELECT last(ID) AS code FROM T",
        "SELECT first(ID) OVER (PARTITION BY ID) AS code FROM T",
    ],
)
def test_a_query_takes_no_value_by_the_order_of_rows(sql: str) -> None:
    with pytest.raises(MappingError, match="ORDER BY"):
        check_query(sql)


def test_a_value_taken_by_a_said_order_is_the_same_every_time() -> None:
    check_query("SELECT first(ID ORDER BY ID) AS code, any_value(ID ORDER BY ID) AS other FROM T")


def test_the_reading_of_a_query_is_stopped_in_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("minetl.unify.mapping.SECONDS", 0.05, raising=False)
    stored = tmp_path / "t.parquet"
    pq.write_table(pa.table({"ID": ["a"], "minetl_row_hash": ["h"]}), stored)
    with open_table([stored]) as con, pytest.raises(MappingError, match="takes longer"):
        query_reads(con, "SELECT ID, len(list_sort(range(3000000))) AS code FROM T")
