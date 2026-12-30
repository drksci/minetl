"""A mapping says what the closed list of design section 4 holds, and nothing else."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.unify.mapping import FILE, MappingError, check_columns, check_names, load_mapping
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
    text = block(n={"is": "working_count", "of": "kind"}, t={"is": "narrative", "of": "text_kind.LOCALITY"})
    found = load(tmp_path, text).tables["data"].blocks[0]
    check_names(found, {"n", "t", "kind"})
    with pytest.raises(MappingError, match="kind"):
        check_names(found, {"n", "t"})


@pytest.mark.parametrize("row", [{"part": "label", "with": "code"}, {"names": "code"}])
def test_with_and_names_name_a_column_that_may_have_no_row_in_the_block(tmp_path: Path, row: dict[str, str]) -> None:
    found = load(tmp_path, block(a=row)).tables["data"].blocks[0]
    check_names(found, {"a", "code"})
    with pytest.raises(MappingError, match="code"):
        check_names(found, {"a"})


def test_the_names_are_those_of_the_published_mapping_table() -> None:
    columns = json.loads(SCHEMA.read_text())["properties"]
    for name, names in (("part", ColumnPart), ("by", FoundBy), ("aside", Aside)):
        assert set(columns[name]["enum"]) == set(names)


def test_a_column_that_is_said_twice_is_refused(tmp_path: Path) -> None:
    text = LOCATION.replace("        Mine Name: name\n", "        Mine Name: name\n        Mine Name: other_name\n")
    with pytest.raises(MappingError, match=r"given twice.*Mine Name"):
        load(tmp_path, text)


def checked(tmp_path: Path, columns: list[str], query: str = QUERY, **said: Any) -> None:
    """`check_columns` of the table `data` over a stored table of `columns`."""
    path = tmp_path / "a.parquet"
    pq.write_table(pa.table({c: ["x"] for c in [*columns, "minetl_row_hash"]}), path)
    mapping = load(tmp_path, table(**said))
    check_columns(open_table([path]), mapping.tables["data"], {"Location.commodities.sql": query})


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
