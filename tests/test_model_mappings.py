"""Format-2 mappings against the registry and the staged schemas (SPEC-MODEL 6). Generated from the catalogue and the
committed stage manifests (`data/manifests/stage/`), so a new table or column without a disposition fails here."""

from __future__ import annotations

import json

import pytest

from ama import config
from ama.model import mapping2, registry

REG = registry.load()
PRODUCTS = mapping2.format2_products()

KNOWN: dict[
    str, set[str]
] = {}  # problems accepted per product (none: the empty layers 202 to 204 now stage, unit key = table id + objects)


def staged_schemas(product: str) -> dict[str, list[str]]:
    mf = json.loads((config.MANIFESTS / "stage" / f"{product}.json").read_text())
    return {
        tid: [c["name"] for c in t["columns"]] + (["_geometry"] if t.get("geometry") else [])
        for tid, t in mf["tables"].items()
    }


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
    assert (
        "map" in m.tables["2"]["columns"]["site_type"]
        and m.tables["2"]["columns"]["occur_name"] == m.tables["12"]["columns"]["occur_name"]
    )


def test_a_broken_mapping_is_reported():
    m = mapping2.Mapping(
        {
            "format": 2,
            "product": "p",
            "mapping_version": 1,
            "tables": {
                "t": {
                    "disposition": "map",
                    "columns": {"a": {"map": "name", "key": "native_id"}, "b": {"exclude": {"reason": "because"}}},
                }
            },
        }
    )
    out = mapping2.validate(m, {"t": ["a", "b", "c", "_row"]}, REG)
    assert (
        any("exactly one disposition" in p for p in out)
        and any("exclude reason" in p for p in out)
        and any("'c' has no disposition" in p for p in out)
    )


# ---------------------------------------------------------------------------------------------- the engine runs them

# What a rule may leave unhandled, as rules.yaml or the mapping declares it (counted, never dropped):
DECLARED_UNHANDLED = {
    ("au_qld_minocc_db", "Explorer", "tenure_ref_v1"): 13,  # rules.yaml tenure_ref_v1 unhandled 13
    ("au_qld_minocc_db", "Production", "production_items_v1"): 2,  # rules.yaml production_items_v1 unparsed_rows 2
    ("au_qld_minocc_db", "OreObs", "route_null:VALUE"): 29,  # mapping: "29 null (no statement, counted)"
}


@pytest.fixture(scope="module")
def queensland():
    import glob

    if not glob.glob(str(config.ROOT / "stage" / "au_qld_minocc_db" / "*")):
        pytest.skip("the Queensland products are not staged on this machine")
    from ama.model import engine

    return engine.run_products(write=False)


def test_every_queensland_table_maps_with_only_declared_unhandled(queensland):
    seen = {}
    for p, res in queensland.items():
        m = mapping2.load(p)
        mapped = {k for k, s in m.tables.items() if s.get("disposition") == "map"}
        assert mapped == set(res.tables), p
        for k, mt in res.tables.items():
            for rule, n in mt.unhandled.items():
                seen[(p, k, rule)] = n
            assert not mt.drift, (p, k, mt.drift)
    assert seen == DECLARED_UNHANDLED


def test_row_kinds_build_their_entities_and_relations(queensland):
    db = queensland["au_qld_minocc_db"].tables
    assert (
        db["Production"].entities["activity"].num_rows == 7408 and db["Resources"].entities["measure"].num_rows == 1467
    )
    assert db["Biblio"].entities["document"].num_rows == 7013  # 62,045 rows cite 7,013 BR documents: one entity each
    assert db["Company reports"].entities["document"].num_rows == 8366
    assert {r["relation"] for r in db["Tenure"].relations.to_pylist()} == {"site_tenure", "tenure_party"}
    texts = [r for r in db["Text"].statements.to_pylist() if r["attribute"] == "narrative"]
    assert len({(r["subject_id"], r["x_kind"]) for r in texts}) <= 35794
    withheld = [r for r in texts if r["note"] == "publish:false"]
    assert 0 < len(withheld) <= 131 and {r["x_kind"] for r in withheld} <= {
        "FIELD_RECORD",
        "SIGNIFICANCE",
    }  # PERSONAL NOTES (130 rows), ABORIGINAL SIGNIFICANT SITE (1)
    am = queensland["au_qld_abandonedmines"].tables
    assert (
        am["44"].statements.num_rows > 0
        and am["60"].statements.num_rows > 0
        and am["14"].entities["place"].num_rows == 99
    )


def test_overlap_and_checks(queensland):
    db = queensland["au_qld_minocc_db"]
    loc = db.overlap["Location"]
    assert loc["name:differ"] == 102  # the 2017 names that differ become former names (SPEC-MODEL 7.2)
    names = [r for r in db.tables["Location"].statements.to_pylist() if r["attribute"] == "name"]
    assert sum(r["n_kind"] == "former" for r in names) == 102 and all(r["rank"] == "normal" for r in names)
    dc = db.checks["depth_consistency_v1"]
    assert "au_qld_minocc:578045" in dc["failing_subjects"]  # Albion
