"""The prints contract (docs/minetl/PRINTS.md): the fixture a consumer builds against is valid, and the dossier knows
the section type."""

import json
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "catalog/minetl/schemas"


def _schema(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text())


def test_posters_fixture_matches_the_section_schema() -> None:
    schema = _schema("plan_prints.schema.json")
    fixture = json.loads((ROOT / "tests/fixtures/minetl/prints/posters_section.json").read_text())
    section = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/posters_section"}
    jsonschema.validate(fixture, section)
    assert len(fixture["items"]) == 2
    for item in fixture["items"]:
        assert [v["order"] for v in item["variants"]] == list(range(9))
        assert len({v["key"] for v in item["variants"]}) == 9


def test_dossier_schema_admits_the_posters_section() -> None:
    dossier = _schema("site_dossier.schema.json")
    types = dossier["properties"]["sections"]["items"]["properties"]["type"]["enum"]
    assert "posters" in types


def test_a_prints_row_validates() -> None:
    schema = _schema("plan_prints.schema.json")
    h = "0" * 64
    row = {
        "site_id": "kdcnueqviu",
        "sheet_id": f"urn:minetl:original:sha256/{h}",
        "file_urn": "urn:minetl:document:x",
        "source_sha256": h,
        "vector_sha256": h,
        "variant": "original",
        "label": "Original",
        "variant_kind": "colour",
        "order": 0,
        "poster_score": 0.8,
        "prescore": 0.7,
        "svg_sha256": h,
        "print_sha256": h,
        "print_w": 3600,
        "print_h": 3300,
        "preview_sha256": h,
        "preview_w": 1200,
        "preview_h": 1100,
        "title": "Great Southern Tin Mine",
        "plan": "Longitudinal projection",
        "date": "August 1966",
        "credit": "Source: CR 19584, Geological Survey of Queensland",
        "licence": "CC-BY-4.0",
        "style_version": "1",
        "renderer_version": "1",
        "tuning_basis": "rule:defaults",
        "print_size": "A2",
        "print_dpi": 300,
        "orientation": "landscape",
        "heat": None,
        "palette": '{"paper": "#FFFFFF", "line": "#000000", "line2": "#000000", '
        '"accent": "#000000", "text": "#000000"}',
    }
    jsonschema.validate(row, schema)
