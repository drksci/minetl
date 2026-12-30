"""A mapping says what the closed list of design section 4 holds, and nothing else."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from minetl.unify.mapping import FILE, MappingError, check_names, load_mapping
from minetl.unify.names import Aside, ColumnPart, FoundBy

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


def test_a_table_may_say_how_near_a_copied_position_lies(tmp_path: Path) -> None:
    mapping = load(tmp_path, table(distance_m=250, copied_m=10))
    assert [(t.distance_m, t.copied_m) for t in mapping.tables.values()] == [(250, 10)]
    assert "copied_m" in json.loads(SCHEMA.read_text())["properties"]
