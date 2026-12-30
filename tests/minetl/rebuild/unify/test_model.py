"""The vocabulary file and its loader (`openspec/changes/unify-layer`, task 1.5a)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from minetl.unify.model import Choose, load

CATALOG = Path(__file__).parents[4] / "catalog"
FILE = CATALOG / "ontology" / "minetl.yaml"
# The entities of today's lists that are one kind here (design section 2).
FOLDED = {"feature": "working", "activity": "event", "measure": "event"}


def _yaml(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


def _properties_of_today() -> set[tuple[str, str]]:
    """Every attribute of the two lists but identity, verbatim text and bookkeeping that no statement holds."""
    found: set[tuple[str, str]] = set()
    for name in ("model/attributes.yaml", "ontology/attributes.yaml"):
        for row in _yaml(CATALOG / name)["attributes"]:
            bookkeeping = row.get("role") in ("key", "raw", "meta") and row.get("storage") != "statement"
            if not bookkeeping and row.get("storage") != "record":
                entity = str(row["entity"])
                found.add((FOLDED.get(entity, entity), row["id"]))
    return found


def test_every_property_of_todays_lists_is_in_the_file() -> None:
    have = {(kind, name) for kind, holder in load(FILE).classes.items() for name in holder.attributes}
    wanted = _properties_of_today()
    assert wanted
    assert wanted - have == set()


def test_every_term_of_todays_lists_is_in_the_file() -> None:
    enums = load(FILE).enums
    lists = [data for f in sorted((CATALOG / "ontology").glob("*.yaml")) if "terms" in (data := _yaml(f))]
    assert lists
    missing = {
        (data["name"], str(code))
        for data in lists
        for code in data["terms"]
        if data["name"] not in enums or str(code) not in enums[data["name"]].permissible_values
    }
    assert missing == set()


def test_loads_in_under_a_second() -> None:
    start = time.perf_counter()
    load(FILE)
    assert time.perf_counter() - start < 1


def _write(folder: Path, attributes: dict[str, Any], **extra: Any) -> Path:
    file = folder / "v.yaml"
    body = {"id": "urn:t", "name": "t", "imports": ["linkml:types", "lists"], **extra}
    file.write_text(yaml.safe_dump(body | {"classes": {"site": {"attributes": attributes}}}))
    (folder / "lists.yaml").write_text(yaml.safe_dump({"enums": {"colour": {"permissible_values": {"RED": {}}}}}))
    return file


def test_a_range_that_names_no_enum_is_refused_and_named(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"site\.paint: range `shade`"):
        load(_write(tmp_path, {"paint": {"range": "shade"}}))


def test_an_included_enum_and_the_five_annotations_are_read(tmp_path: Path) -> None:
    said = {"choose": "largest", "tolerance": 0.1, "applies": "x = 1", "judgement": True, "pinned": True}
    read = load(_write(tmp_path, {"paint": {"range": "colour", "annotations": said}}))
    annotations = read.classes["site"].attributes["paint"].annotations
    assert annotations.model_dump() == said | {"choose": Choose.LARGEST}


def test_an_annotation_that_is_not_ours_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="chose"):
        load(_write(tmp_path, {"paint": {"annotations": {"chose": "largest"}}}))


def test_a_name_that_an_include_gives_twice_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="colour"):
        load(_write(tmp_path, {}, enums={"colour": {"permissible_values": {}}}))
