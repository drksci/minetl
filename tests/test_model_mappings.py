"""Format-2 mappings against the registry and the staged schemas (SPEC-MODEL 6). Generated from the catalogue and the
committed stage manifests (`data/manifests/stage/`), so a new table or column without a disposition fails here."""
from __future__ import annotations

import json

import pytest

from ama import config
from ama.model import mapping2, registry

REG = registry.load()
PRODUCTS = mapping2.format2_products()

# Three empty MiningResources layers (0 rows) are mapped `staged_only` but not staged: the four empty layers (202 to 205)
# share one empty evidence object, and L2 keys a unit on its objects, so only 205 is staged (reported to the lead).
KNOWN = {"au_qld_miningresources": {"au_qld_miningresources: mapping table '202' is not staged", "au_qld_miningresources: mapping table '203' is not staged",
                                    "au_qld_miningresources: mapping table '204' is not staged"}}


def staged_schemas(product: str) -> dict[str, list[str]]:
    mf = json.loads((config.MANIFESTS / "stage" / f"{product}.json").read_text())
    return {tid: [c["name"] for c in t["columns"]] + (["_geometry"] if t.get("geometry") else []) for tid, t in mf["tables"].items()}


def test_the_three_queensland_mappings_are_format_2():
    assert {"au_qld_minocc_db", "au_qld_miningresources", "au_qld_abandonedmines"} <= set(PRODUCTS)


@pytest.mark.parametrize("product", PRODUCTS)
def test_every_staged_column_has_exactly_one_disposition(product):
    m = mapping2.load(product)
    problems = set(mapping2.validate(m, staged_schemas(product), REG)) - KNOWN.get(product, set())
    assert problems == set()


@pytest.mark.parametrize("product", PRODUCTS)
def test_template_resolution_and_dispositions(product):
    m = mapping2.load(product)
    for tid, spec in m.tables.items():
        assert spec["disposition"] in mapping2.TABLE_DISPOSITIONS, tid
        for local, line in (spec.get("columns") or {}).items():
            assert len(mapping2.line_disposition(line)) == 1, (tid, local)


def test_template_columns_are_overridden_per_column():
    m = mapping2.load("au_qld_miningresources")
    assert m.tables["12"]["columns"]["site_type"]["exclude"]["reason"] == "constant"  # the template's line
    assert "map" in m.tables["2"]["columns"]["site_type"] and m.tables["2"]["columns"]["occur_name"] == m.tables["12"]["columns"]["occur_name"]


def test_a_broken_mapping_is_reported():
    m = mapping2.Mapping({"format": 2, "product": "p", "mapping_version": 1, "tables": {"t": {"disposition": "map", "columns": {"a": {"map": "name", "key": "native_id"}, "b": {"exclude": {"reason": "because"}}}}}})
    out = mapping2.validate(m, {"t": ["a", "b", "c", "_row"]}, REG)
    assert any("exactly one disposition" in p for p in out) and any("exclude reason" in p for p in out) and any("'c' has no disposition" in p for p in out)
