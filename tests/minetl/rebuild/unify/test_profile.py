"""The evidence of every question: what is measured of a stored column, and what is never kept."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minetl.engine.app import Engine
from minetl.unify.profile import Stated, described, names_people, profile_step, shape, stated_columns
from rebuild.unify.fixtures import PERSON, SETTINGS, SHAFTS, profiled, shafts, write

pytestmark = pytest.mark.fast


def test_a_column_is_described_by_its_values_range_shapes_and_words(tmp_path: Path) -> None:
    columns = {c.name: c for c in profiled(tmp_path)}
    kind, depth, size, metals = (columns[n] for n in ("KIND", "DEPTH", "SIZE", "METALS"))
    assert kind.facts["is_coded"] and {v.value: v.count for v in kind.values} == {"Shaft": 20, "Adit": 20}
    assert not depth.facts["is_coded"] and (depth.facts["low"], depth.facts["high"]) == ("0.0", "39.0")
    assert "9a9.99" in size.facts["shapes"] and not size.values
    assert metals.facts["separator"] is None and metals.facts["is_coded"]  # few enough to be codes as they stand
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
    path, engine = write(shafts(), tmp_path / "a.parquet"), Engine(tmp_path / "work", "profile")

    def made(said: dict[str, Stated]) -> int:
        counts = engine.update([profile_step(SHAFTS, "data", 0, [path], [said], SETTINGS, None)])
        assert counts.error is None and not counts.failed
        return counts.total_calls

    names = dict.fromkeys(shafts().column_names, Stated())
    assert [made(names), made(names)] == [1, 0]
    assert made({**names, "DEPTH": Stated(alias="Depth (feet)")}) == 1
    write(shafts().slice(1), path)
    assert made(names) == 1


def test_a_layer_describes_the_table_whose_columns_it_names() -> None:
    codes = {"codedValues": [{"code": 1, "name": "Open cut"}]}
    layer = {"fields": [{"name": "KIND", "alias": "Kind of working", "domain": codes}, {"name": "ID", "alias": "ID"}]}
    said = stated_columns(json.dumps(layer).encode())
    assert said["KIND"] == Stated(alias="Kind of working", codes={"1": "Open cut"}) and said["ID"] == Stated()
    assert described(["KIND", "ID"], [{}, said]) is said
    assert not described(["A", "B", "ID"], [said])
    assert stated_columns(b"<html>") == {} == stated_columns(b"[]")


def test_a_shape_keeps_digits_and_marks_and_no_letter() -> None:
    assert shape("Shaft No 12/B") == "Aa Aa 99/A"
