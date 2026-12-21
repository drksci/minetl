"""The product catalogue loader (src/ama/acquire/catalog.py)."""

import copy

import pytest
import yaml

from ama.acquire import catalog

SIX = {
    "au_qld_miningresources",
    "au_qld_abandonedmines",
    "au_qld_minocc_db",
    "au_nsw_gs",
    "au_nsw_public_gs",
    "au_nat_earthresource",
}


def one(**over) -> dict:
    p = next(iter(catalog.load().values()))
    p = {k: copy.deepcopy(v) for k, v in p.items() if k != "id"}
    p.update(over)
    return p


def test_the_catalogue_holds_the_first_six_products_and_every_product_has_its_licence_fields():
    products = catalog.load()
    assert SIX <= set(products)
    for pid, p in products.items():
        assert all(k in p for k in catalog.LICENCE_FIELDS), pid
        assert p["family"] in catalog.FAMILIES and (p["tables"] == "all" or isinstance(p["tables"], list)), pid
        assert p.get("access_step", 1) in (1, 2, 3, 4), pid


def test_the_queensland_zip_is_pinned_and_starts_at_the_browser_step():
    p = catalog.load()["au_qld_minocc_db"]
    assert p["pin"] == {"sha256": "6ad8fef2b4e8d0b41b2d6ade205c6a1b26f4e3531e43a3ee6e23aa78a780fe43", "bytes": 44594759}
    assert p["access_step"] == 3 and p["metadata_url"].endswith("package_show?id=ds000004")


def test_an_unknown_adapter_is_rejected():
    with pytest.raises(catalog.CatalogError, match="unknown adapter"):
        catalog.validate("au_x_y", one(adapter="ftp_service"))


@pytest.mark.parametrize("field", ["licence", "licence_statement_url", "licence_checked", "budget", "url"])
def test_a_missing_field_is_rejected(field):
    p = one()
    del p[field]
    with pytest.raises(catalog.CatalogError, match=field):
        catalog.validate("au_x_y", p)


def test_an_exclusion_needs_a_written_reason():
    with pytest.raises(catalog.CatalogError, match="written reason"):
        catalog.validate("au_x_y", one(exclude={"t": "  "}))


def test_a_bad_pin_or_budget_is_rejected():
    with pytest.raises(catalog.CatalogError, match="pin"):
        catalog.validate("au_x_y", one(adapter="package", pin={"sha256": "abc", "bytes": 1}))
    with pytest.raises(catalog.CatalogError, match="budget.bytes"):
        catalog.validate("au_x_y", one(budget={"requests": 1, "bytes": 0, "minutes": 1}))


def test_a_product_id_must_start_with_its_file_country(tmp_path):
    f = tmp_path / "au.yaml"
    f.write_text(yaml.safe_dump({"nz_x_y": one()}))
    with pytest.raises(catalog.CatalogError, match="country code"):
        catalog.load(f)


def test_safe_id_keeps_names_apart_in_paths():
    assert catalog.safe_id("erl:MineView") == "erl_MineView"
    assert catalog.safe_id("a b/c") == "a_b_c"
