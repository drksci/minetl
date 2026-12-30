"""The vocabulary file and its loader (`openspec/changes/unify-layer`, task 1.5a)."""

from __future__ import annotations

import re
import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from minetl.jobs import minetl_ingest
from minetl.jobs.harmonise import catalogue_digest, source_catalogue_digest
from minetl.runner import publish_facets
from minetl.runner.catalogue import Catalogue
from minetl.unify.model import Choose, load

CATALOG = Path(__file__).parents[4] / "catalog"
FILE = CATALOG / "unify" / "minetl.yaml"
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
    # one of today's gave way to four, so that an angle says what it is (task 2.1e)
    assert wanted - have == {("site", "orientation")}
    assert {("site", angle) for angle in ("dip", "dip_azimuth", "strike", "plunge")} <= have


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


def test_an_included_enum_and_our_annotations_are_read(tmp_path: Path) -> None:
    said = {
        "choose": "largest",
        "tolerance": 0.1,
        "applies": "paint IN ('RED')",
        "of": "colour",
        "required": True,
        "from": ["paint"],
        "expression": "paint",
        "pinned": True,
        "past": True,
    }
    read = load(_write(tmp_path, {"paint": {"range": "colour", "annotations": said}}))
    annotations = read.classes["site"].attributes["paint"].annotations
    assert annotations.model_dump(by_alias=True) == said | {"choose": Choose.LARGEST, "from": ("paint",)}


def test_an_annotation_that_is_not_ours_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="chose"):
        load(_write(tmp_path, {"paint": {"annotations": {"chose": "largest"}}}))


def test_a_name_that_an_include_gives_twice_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="colour"):
        load(_write(tmp_path, {}, enums={"colour": {"permissible_values": {}}}))


def test_the_vocabulary_is_no_input_of_the_frozen_pipeline(tmp_path: Path) -> None:
    """Its hashes of the catalogue are those of a catalogue with no vocabulary file, so no source is redone."""
    bare = tmp_path / "catalog"
    shutil.copytree(CATALOG, bare, ignore=shutil.ignore_patterns("unify"))
    assert _frozen_hashes(CATALOG) == _frozen_hashes(bare)


def _frozen_hashes(catalog: Path) -> tuple[str, ...]:
    return (
        catalogue_digest(catalog),
        *(source_catalogue_digest(catalog, m) for m in sorted((catalog / "mappings").glob("*.yaml"))),
        minetl_ingest._ontology_version(catalog),  # pyright: ignore[reportPrivateUsage]
        Catalogue(catalog).shared_sha256,
        publish_facets._catalog_hash(catalog),  # pyright: ignore[reportPrivateUsage]
    )


# A definition of ours may not say or imply that a mine is safe, open or accessible. The names of types of working are
# not such a claim, and what a publisher records is said to be the publisher's.
_CLAIM = re.compile(r"\b(safe|safely|safety|access|accessible|accessibility|open)\b", re.IGNORECASE)
_NAMES = re.compile(r"\bopen[ -](pit|cut|stope)s?\b", re.IGNORECASE)


def _descriptions(said: Any) -> Iterator[str]:
    if isinstance(said, dict):
        for key, value in cast("dict[str, Any]", said).items():
            if key == "description" and isinstance(value, str):
                yield value
            else:
                yield from _descriptions(value)


def test_no_definition_says_that_a_mine_is_safe_open_or_accessible() -> None:
    found = [
        said
        for said in _descriptions(load(FILE).model_dump())
        if not said.startswith("The publisher records ") and _CLAIM.search(_NAMES.sub("", said))
    ]
    assert found == []


def test_every_property_has_a_definition() -> None:
    classes = load(FILE).classes.items()
    assert [f"{kind}.{name}" for kind, c in classes for name, a in c.attributes.items() if not a.description] == []


def test_a_key_given_twice_in_one_file_is_refused(tmp_path: Path) -> None:
    file = _write(tmp_path, {})
    file.write_text(file.read_text() + "name: u\n")
    with pytest.raises(ValueError, match="given twice in one file: name"):
        load(file)


def test_a_section_an_include_may_not_have_is_refused(tmp_path: Path) -> None:
    file = _write(tmp_path, {})
    (tmp_path / "lists.yaml").write_text("enum: {}\n")
    with pytest.raises(ValueError, match="no section enum"):
        load(file)


@pytest.mark.parametrize(
    "said",
    [
        {"range": "float", "unit": {"ucum_code": " "}},
        {"range": "string", "unit": {"ucum_code": "m"}},
        {"range": "colour", "unit": {"ucum_code": "m"}},
    ],
)
def test_a_unit_that_is_blank_or_on_no_number_is_refused(tmp_path: Path, said: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"unit|pattern"):
        load(_write(tmp_path, {"paint": said}))


@pytest.mark.parametrize(
    ("predicate", "why"),
    [
        ("shade IN ('RED')", "names no property: shade"),
        ("paint IN ('BLUE')", "names no term: BLUE"),
        ("true", "names no property"),
        ("paint IN (", "names no property"),
    ],
)
def test_an_applies_that_names_no_property_or_term_is_refused(tmp_path: Path, predicate: str, why: str) -> None:
    said = {"paint": {"range": "colour"}, "depth": {"range": "float", "annotations": {"applies": predicate}}}
    with pytest.raises(ValueError, match=why):
        load(_write(tmp_path, said))


@pytest.mark.parametrize("range_", ["boolean", "float"])
def test_an_applies_over_a_property_with_no_list_is_refused(tmp_path: Path, range_: str) -> None:
    said = {"wet": {"range": range_}, "depth": {"range": "float", "annotations": {"applies": "wet IN ('RED')"}}}
    with pytest.raises(ValueError, match="no list of terms: wet"):
        load(_write(tmp_path, said))


@pytest.mark.parametrize(
    ("said", "why"),
    [({"of": "shade"}, "of `shade`"), ({"from": ["shade"]}, "from names no property: shade")],
)
def test_an_annotation_that_names_nothing_is_refused(tmp_path: Path, said: dict[str, Any], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        load(_write(tmp_path, {"paint": {"annotations": said}}))


def test_a_term_of_no_group_is_refused(tmp_path: Path) -> None:
    file = _write(tmp_path, {})
    lists = {"commodity": {"permissible_values": {"AU": {"annotations": {"group": "NONE"}}}}}
    (tmp_path / "lists.yaml").write_text(yaml.safe_dump({"enums": lists}))
    with pytest.raises(ValueError, match=r"commodity\.AU: group `NONE`"):
        load(file)


def test_what_computed_properties_need_of_a_term_is_that_of_todays_lists() -> None:
    enums = load(FILE).enums
    for name, keys in {
        "commodity": ["group"],
        "working_type": ["realm"],
        "mining_era": ["from_year", "to_year"],
        "period_type": ["summable"],
    }.items():
        for code, term in _yaml(CATALOG / "ontology" / f"{name}.yaml")["terms"].items():
            said = enums[name].permissible_values[str(code)].annotations
            assert {k: getattr(said, k) for k in keys} == {k: term.get(k) for k in keys}, (name, code)


def test_a_property_of_a_term_names_the_registrys_list() -> None:
    wanted = {
        (FOLDED.get(row["entity"], row["entity"]), row["id"]): row["per_term"]
        for row in _yaml(CATALOG / "model" / "attributes.yaml")["attributes"]
        if "per_term" in row
    }
    have = {
        (kind, name): said.annotations.of
        for kind, holder in load(FILE).classes.items()
        for name, said in holder.attributes.items()
        if said.annotations.of
    }
    # ruled on 2026-12-30, so that the wide table keeps what a text and an angle are about
    angles = ("dip", "dip_azimuth", "strike", "plunge")  # each of the structure it was measured on
    ruled = {("site", "narrative"): "text_kind"} | {("site", angle): "structure_kind" for angle in angles}
    ruled |= {("site", age): "age_bound" for age in ("mineralisation_age", "mineralisation_age_ma")}
    assert len(wanted) == 8 and have == wanted | ruled


def test_what_the_first_mappings_name_of_kinds_yaml_and_the_design_is_in_the_file() -> None:
    classes = load(FILE).classes
    wanted = {
        "site": "site_document site_place site_tenure tenure_party same_as",
        "working": "site_link working_document working_place length_m extent_m elevation_m legal_category"
        " working_status opening_profile",
        "event": "event_type site activity_party activity_tenure measure_document",
    }
    assert {k: set(v.split()) - classes[k].attributes.keys() for k, v in wanted.items()} == {k: set() for k in wanted}


def test_a_depth_applies_to_every_kind_of_shaft_and_winze() -> None:
    read = load(FILE)
    depth = read.classes["working"].attributes["depth_m"].annotations.applies
    shafts = [c for c in read.enums["working_type"].permissible_values if "SHAFT" in c or "WINZE" in c]
    assert depth and len(shafts) > 5 and [c for c in shafts if f"'{c}'" not in depth] == []
