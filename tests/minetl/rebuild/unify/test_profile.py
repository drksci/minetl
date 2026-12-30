"""The evidence of every question: what is measured of a stored column, and what is never kept."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa
import pytest

from minetl.connectors.ports import FIELD_ALIAS, FIELD_CODES, FIELD_DESCRIPTION
from minetl.core.arrow import added
from minetl.engine.app import Engine
from minetl.unify.profile import Stated, names_people, profile_step, profile_table, shape
from rebuild.unify.fixtures import PERSON, SETTINGS, SHAFTS, profiled, shafts, write

pytestmark = pytest.mark.fast


def test_a_column_is_described_by_its_values_range_shapes_and_words(tmp_path: Path) -> None:
    columns = {c.name: c for c in profiled(tmp_path)}
    kind, depth, size, metals = (columns[n] for n in ("KIND", "DEPTH", "SIZE", "METALS"))
    assert kind.facts["is_coded"] and {v.value: v.count for v in kind.values} == {"Shaft": 20, "Adit": 20}
    assert not depth.facts["is_coded"] and (depth.facts["low"], depth.facts["high"]) == ("0.0", "39.0")
    assert "9a9.99" in size.facts["shapes"] and not size.values
    assert metals.facts["separator"] == ";" and {v.value for v in metals.values} == {"Au", "Cu", "Pb", "Sn"}
    assert "timbered" in columns["REMARKS"].facts["words"]
    assert columns["BLANK"].is_empty


def test_nothing_shown_of_a_column_names_a_person_or_gives_an_address(tmp_path: Path) -> None:
    columns = {c.name: c for c in profiled(tmp_path)}
    assert columns["OWNER"].facts["names_people"] and not columns["OWNER"].values
    shown = json.dumps([c.shown(12) for c in columns.values()])
    assert PERSON not in shown and "example" not in shown.lower() and "@" not in shown


@pytest.mark.parametrize(
    ("column", "alias", "is_one"),
    [("spravce", "Správce", True), ("GEOLOGO", None, True), ("COL7", "Mine owner", True), ("ownership", None, False)],
)
def test_a_column_that_names_people_is_known_by_a_word_of_its_name_or_alias(
    column: str, alias: str | None, is_one: bool
) -> None:
    assert names_people(column, Stated(alias=alias), SETTINGS.people) is is_one


def test_a_profile_is_made_once_and_again_when_the_table_or_its_description_changes(tmp_path: Path) -> None:
    path, engine = tmp_path / "a.parquet", Engine(tmp_path / "work", "profile")

    def made(table: pa.Table) -> int:
        write(table, path)
        counts = engine.update([profile_step(SHAFTS, "data", 0, [path], SETTINGS, None)])
        assert counts.error is None and not counts.failed
        return counts.total_calls

    assert [made(shafts()), made(shafts())] == [1, 0]
    assert made(_saying(shafts(), "DEPTH", {FIELD_ALIAS: "Depth (feet)"})) == 1
    assert made(shafts().slice(1)) == 1


def _saying(table: pa.Table, column: str, said: dict[str, str]) -> pa.Table:
    """The table, with what its publisher says of a column in its schema."""
    at = table.schema.get_field_index(column)
    return table.cast(table.schema.set(at, table.schema.field(at).with_metadata(said)))


def test_a_profile_has_what_the_publisher_says_and_no_column_that_a_reader_added(tmp_path: Path) -> None:
    codes = json.dumps([{"code": "Shaft", "name": "A vertical working"}, {"code": "Pit", "name": "An open one"}])
    table = _saying(
        shafts(), "KIND", {FIELD_ALIAS: "Kind of working", FIELD_DESCRIPTION: "As mapped", FIELD_CODES: codes}
    )
    table = table.append_column(added("feature_id", pa.string()), pa.array(["x"] * table.num_rows))
    rows = profile_table(SHAFTS, "data", [write(table, tmp_path / "a.parquet")], SETTINGS).to_pylist()
    kind = next(r for r in rows if r["column"] == "KIND" and r["value"] is None)
    assert (kind["alias"], kind["description"]) == ("Kind of working", "As mapped")
    assert {r["value"]: (r["label"], r["count"]) for r in rows if r["column"] == "KIND" and r["value"]} == {
        "Shaft": ("A vertical working", 20),
        "Adit": (None, 20),
        "Pit": ("An open one", 0),
    }
    assert {r["column"] for r in rows} == set(shafts().column_names)


def test_a_shape_keeps_digits_and_marks_and_no_letter() -> None:
    assert shape("Shaft No 12/B") == "Aa Aa 99/A"


@pytest.mark.parametrize(
    ("column", "alias"),
    [
        ("COMPANIES", None),
        ("OWNERS", None),
        ("COL7", "Mine operators"),
        ("PROPIETARIOS", None),
        ("Titulares", None),
        ("operadores", None),
    ],
)
def test_a_word_in_the_plural_names_people_too(column: str, alias: str | None) -> None:
    assert names_people(column, Stated(alias=alias), SETTINGS.people)
