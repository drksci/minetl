"""L4a: the search modes of the `package` adapter (CKAN, DSpace), the WFS `include` list, and the catalogue of
Australian products as a whole (every product loads, declares its exclusions with reasons, and says what it needs)."""

from __future__ import annotations

import pytest

from acquire_server import Upstream
from ama.acquire import adapters, catalog, evidence
from ama.acquire.adapters import package
from ama.acquire.ladder import Http
from ama import sync
from ama.store import local_layer


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "127.0.0.1")


@pytest.fixture
def up():
    with Upstream() as u:
        yield u


def http(**kw) -> Http:
    return Http(pause=0, backoff=0, sleep=lambda s: None, **kw)


CKAN = {"reports": {"fq": "type:report"}, "map_collections": {"fq": "type:map-collection"}}


def test_ckan_search_discovers_each_search_with_the_portal_count(up):
    p = up.product("package", mode="ckan_search", searches=CKAN)
    t = {t.id: t for t in adapters.get("package").discover(p, http())}
    assert {k: v.rows for k, v in t.items()} == {"reports": 7, "map_collections": 2}


def test_ckan_search_pages_every_record_once_in_id_order(up):
    p = up.product("package", mode="ckan_search", searches=CKAN, page_size=3)
    a = adapters.get("package")
    t = {t.id: t for t in a.discover(p, http())}["reports"]
    rows = list(a.fetch(p, t, http()).rows)
    assert [r["id"] for r in rows] == [f"r{i:02d}" for i in range(7)]
    assert "resources" in rows[0]  # the record as the portal gives it; no file is fetched


def test_a_portal_that_repeats_a_record_fails_the_table(up):
    up.ckan_repeat = True
    p = up.product("package", mode="ckan_search", searches=CKAN, page_size=3)
    a = adapters.get("package")
    t = {t.id: t for t in a.discover(p, http())}["reports"]
    with pytest.raises(ValueError, match="repeated"):
        list(a.fetch(p, t, http()).rows)


def test_ckan_pages_by_key_so_a_record_added_before_the_cursor_neither_repeats_nor_shifts_a_page(up):
    # run 49191178838 failed here: offset paging (`start`) repeated a record when the portal gained one mid-read
    up.ckan_insert = 1
    p = up.product("package", mode="ckan_search", searches=CKAN, page_size=3, snapshot_lag_hours=2)
    a = adapters.get("package")
    t = {t.id: t for t in a.discover(p, http())}["reports"]
    rows = [r["id"] for r in a.fetch(p, t, http()).rows]
    assert rows == [f"r{i:02d}" for i in range(7)] and len(rows) == t.rows


def test_ckan_snapshot_keeps_records_created_during_the_read_out_of_the_count_and_the_rows(up):
    up.ckan_insert = 1
    a = adapters.get("package")
    live = up.product("package", mode="ckan_search", searches=CKAN, page_size=3)
    t = {t.id: t for t in a.discover(live, http())}["reports"]
    assert "z0" in [r["id"] for r in a.fetch(live, t, http()).rows]  # without a snapshot the read outgrows its count
    up.ckan_pages = 0
    snap = up.product("package", mode="ckan_search", searches=CKAN, page_size=3, snapshot_lag_hours=2)
    t = {t.id: t for t in a.discover(snap, http())}["reports"]
    assert t.extra["cut"] and t.rows == 7
    assert len(list(a.fetch(snap, t, http()).rows)) == 7


def test_ckan_filter_requires_every_clause():
    assert package.ckan_fq("type:report") == "type:report"
    assert (
        package.ckan_fq("type:report", "2026-12-16T00:00:00Z", "6a4d")
        == '+(type:report) +metadata_created:[* TO 2026-12-16T00:00:00Z] +id:{"6a4d" TO *]'
    )


def test_dspace_search_pages_a_collection(up):
    p = up.product("package", mode="dspace_search", searches={"reports": {"scope": "abc"}}, page_size=2)
    a = adapters.get("package")
    (t,) = a.discover(p, http())
    assert t.rows == 5 and t.key == "uuid"
    assert [r["uuid"] for r in a.fetch(p, t, http()).rows] == [f"u{i}" for i in range(5)]


def test_a_dspace_snapshot_counts_and_fetches_the_same_items_while_the_collection_grows(up):
    up.dspace_grow = 3
    p = up.product(
        "package", mode="dspace_search", searches={"reports": {"scope": "abc"}}, page_size=2, snapshot_lag_hours=1
    )
    a = adapters.get("package")
    (t,) = a.discover(p, http())
    assert t.rows == 5 and len(list(a.fetch(p, t, http()).rows)) == 5
    live = up.product("package", mode="dspace_search", searches={"reports": {"scope": "abc"}}, page_size=2)
    assert a.discover(live, http())[0].rows == 8  # without a snapshot the count is the live one


def test_a_search_product_lands_counted_and_a_rerun_skips_it(up, tmp_path):
    p = up.product("package", mode="ckan_search", searches=CKAN, page_size=3, family="documents")
    store = evidence.evidence_store(str(tmp_path / "ev"))
    r = sync.sync_product(p["id"], p, store, http=http(), root=tmp_path, out=lambda *_: None)
    assert (r["status"], r["landed"]) == ("complete", 2)
    again = sync.sync_product(p["id"], p, store, http=http(), root=tmp_path, out=lambda *_: None)
    assert again["skipped"] == 2  # same count and date, younger than max_age: not fetched again
    import json

    doc = json.loads((tmp_path / f"{p['id']}.json").read_text())
    assert doc["store"] == "local" and doc["tables"]["reports"]["rows_landed"] == 7


def test_a_search_product_without_searches_is_refused(up):
    p = up.product("package", mode="ckan_search")
    with pytest.raises(catalog.CatalogError, match="searches"):
        catalog.validate(p["id"], p)


def test_wfs_include_list_describes_only_the_named_types(up):
    p = up.product("wfs_service", include=["Beta"])
    assert [t.id for t in adapters.get("wfs_service").discover(p, http())] == ["ns_Beta"]
    assert up.hits.get("/wfs", 0) == 3  # capabilities, describe and hits for the one type; Alpha was never described


def test_arcgis_include_list_describes_only_the_named_layers(up):
    p = up.product("arcgis_service", include=[3])
    assert [t.id for t in adapters.get("arcgis_service").discover(p, http())] == ["3"]
    assert (
        up.hits.get("/arc/MapServer/1", 0) == 0 and up.hits.get("/arc/MapServer/3", 0) == 1
    )  # layer 1 never described


def test_every_australian_product_loads_and_every_exclusion_has_a_reason():
    products = catalog.load()
    assert len(products) >= 20
    for pid, p in products.items():
        assert p["family"] in catalog.FAMILIES
        for table, reason in (p.get("exclude") or {}).items():
            assert len(str(reason)) > 20, (pid, table)
        if p["licence_evidence"] != "confirmed":
            assert len(str(p["licence_statement"])) > 40, f"{pid}: say what was read"


def _root(tmp_path, store):
    import json

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/completeness-known.yaml").write_text("preamble: '# T'\nsections: []\n")
    d = tmp_path / "data/manifests/products"
    d.mkdir(parents=True)
    entry = {
        "objects": [{"role": "data", "uri": "u", "sha256": "a" * 64, "bytes": 1, "rows": 5}],
        "rows_landed": 5,
        "rows_published": 5,
        "fields": [{"name": "a", "type": "t"}],
        "geometry": None,
        "crs": None,
        "access_step": 1,
        "fetched": "2026-12-13T00:00:00Z",
        "key": "a",
    }
    doc = {
        "product": "xx_t_p",
        "adapter": "arcgis_service",
        "tables": {"1": entry},
        "discovered": {
            "1": {"name": "A", "rows": 5, "excluded": None},
            "2": {"name": "B", "rows": 9, "excluded": None},
            "3": {"name": "C", "rows": 4, "excluded": "context"},
        },
    }
    if store:
        doc["store"] = store
    (d / "xx_t_p.json").write_text(json.dumps(doc))
    return tmp_path


def test_completeness_marks_a_table_landed_in_a_session_and_lists_discovered_ones(tmp_path):
    from ama import completeness

    text = completeness.generate(_root(tmp_path, "local"))
    rows = {l.split(" | ")[1]: l.split(" | ") for l in text.splitlines() if "xx_t_p:" in l}
    assert rows["xx_t_p: `1`"][4] == "partial (landed in a session; not yet in the evidence store)"
    assert (
        rows["xx_t_p: `2`"][2] == "9"
        and rows["xx_t_p: `2`"][4] == "not started"
        and "not yet landed" in rows["xx_t_p: `2`"][-1]
    )
    assert "excluded: context" in rows["xx_t_p: `3`"][-1]


def test_completeness_says_done_for_a_table_whose_objects_are_on_the_hub(tmp_path):
    from ama import completeness

    text = completeness.generate(_root(tmp_path, "hub"))
    assert next(l for l in text.splitlines() if "xx_t_p: `1`" in l).split(" | ")[4] == "done"
