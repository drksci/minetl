"""The gold superset (SPEC-MODEL 9.2): every site attribute the canonical model carries reaches gold, or the registry
(catalog/model/attributes.yaml, `gold:`) says why not and where it is shown instead. Runs offline over the reference
records (tests/fixtures/reference), which hold the statements the model writes for 163 chosen Queensland records."""

import glob
import json
import pathlib

import pyarrow.parquet as pq

from ama import attributes, config, schema

SITE_NAMESPACES = ("au_qld_minocc", "au_qld_coal", "au_qld_minocc_db")


def _site_attributes_with_statements() -> set[str]:
    out = set()
    for f in glob.glob(str(config.ROOT / "tests" / "fixtures" / "reference" / "au_qld" / "[0-9]*.json")):
        for s in json.loads(pathlib.Path(f).read_text())["expected"]["statements"]:
            if s["subject_id"].split(":", 1)[0] in SITE_NAMESPACES:
                out.add(s["attribute"])
    return out


def _model() -> dict[str, dict]:
    return {a["id"]: a for a in attributes._model_registry()["attributes"] if a["entity"] == "site"}


def test_every_site_attribute_with_statements_reaches_gold_or_says_why():
    model, onto = _model(), {a["id"] for a in attributes.registry()["attributes"] if a["entity"] == "site"}
    seen = _site_attributes_with_statements()
    assert len(seen) > 30, "the reference records should cover most site attributes"
    missing = []
    for attr in sorted(seen):
        a = model.get(attr)
        assert a is not None, f"{attr}: statements of an attribute the model registry does not declare"
        if a.get("existing"):
            assert attr in onto or attr in ("position",), f"{attr}: existing attribute not in the gold registry"
            continue
        g = a.get("gold")
        if g is None:
            missing.append(attr)
        elif "omit" in g:
            assert g["omit"] in attributes.GOLD_OMIT_REASONS and g.get("where"), (
                f"{attr}: omitted without a reason and a place"
            )
        else:
            assert g.get("column", attr) in schema.GOLD_SITES.names, (
                f"{attr}: declared gold column absent from the schema"
            )
    assert not missing, f"site attributes with statements but no gold declaration: {missing}"


def test_every_new_site_attribute_is_declared():
    """Not only those the reference records happen to cover: every non-existing site attribute of the model."""
    undeclared = [i for i, a in _model().items() if not a.get("existing") and "gold" not in a]
    assert not undeclared, undeclared


def test_gold_columns_have_companions_and_follow_the_base():
    names = schema.GOLD_SITES.names
    base = schema.GOLD_SITES_BASE.names
    assert names[: len(base)] == base, "SPEC-MODEL 9.2: the new columns are appended; existing columns keep their order"
    for f in schema.model_fields():
        a = next(x for x in attributes.entries("site", "gold") if f.name in attributes.columns(x))
        for n in attributes.companion_names(a, "site", "gold"):
            assert n in names, n
    for c in (
        "primary_commodity",
        "site_kind",
        "commodity_symbols",
        "commodity_groups",
        "working_types",
        "working_realms",
        "size_class",
        "size_basis",
        "era",
        "exploration_status",
        "first_worked_year",
        "last_worked_year",
        "has_resource",
        "document_count",
        "host_lithology",
        "deposit_model",
    ):
        assert c in names, f"SPEC-MODEL 9.2 column {c} missing"


def test_committed_gold_has_the_superset_for_queensland():
    """Committed Queensland gold carries values in the new columns (not only the schema)."""
    path = config.DATA / "gold" / "sites" / "AU" / "AU-QLD.parquet"
    t = pq.read_table(
        path, columns=["host_lithology", "deposit_model", "commodity_symbols", "first_worked_year", "document_count"]
    )
    filled = {c: sum(1 for v in t[c].to_pylist() if v) for c in t.column_names}
    assert all(n > 1000 for n in filled.values()), filled


def test_explorer_registry_facets_claim_nothing_outside_the_model_sources():
    """The explorer's registry facets (explore.registry_facets) for sites outside Queensland hold only values their own
    silver gives (has_resource) or gold derives from their own columns (era); every model column is unknown there."""
    from ama import explore

    d = json.loads((config.DATA / "gold" / "explore" / "all.json").read_text())
    facets = d["facets"]
    assert facets, "the explorer facet file carries the registry facets"
    own = {"has_resource", "era"}
    qld = d["admin1"]["values"].index("AU-QLD")
    for name, f in facets.items():
        if name in own:
            continue
        for row, a in enumerate(d["admin1"]["i"]):
            if a == qld:
                continue
            if "i" in f:
                assert f["values"][f["i"][row]] is None, (name, row)
            elif "n" in f:
                assert f["n"][row] == 0, (name, row)
            else:
                assert f["v"][row] is None, (name, row)
    assert set(facets) == {
        a["id"] for a in attributes.attributes("site", "gold") if a.get("facet") and a["id"] not in explore.HAND_FACETS
    }
