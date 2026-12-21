"""The data contract for evidence (SPEC-INGEST 13, items 1, 2 and 9), generated from the catalogue and the committed
manifests in data/manifests/products/. A product with no manifest yet is skipped; the contract grows as manifests land."""

import json
import pathlib
import subprocess

import pytest

from ama import config
from ama.acquire import catalog, manifest

PRODUCTS = catalog.load()
MANIFESTS = {pid: manifest.load(pid) for pid in PRODUCTS}
LANDED = [pid for pid, m in MANIFESTS.items() if m]


@pytest.mark.parametrize(
    "pid", LANDED or [pytest.param("none", marks=pytest.mark.skip(reason="no product manifest committed yet"))]
)
def test_every_discovered_table_is_landed_or_excluded_with_a_reason(pid):
    m = MANIFESTS[pid]
    for tid, d in m["discovered"].items():
        if d["excluded"]:
            assert str(d["excluded"]).strip(), f"{pid} {tid}: empty exclusion reason"
        elif m["status"] == "discovered":
            assert not m["tables"], f"{pid}: a discovery-only manifest holds no landed tables"
        elif m["status"] == "complete":
            assert tid in m["tables"], f"{pid} {tid}: discovered, not excluded and not landed"
        else:
            assert tid in m["tables"] or tid in m["missing"] or tid in m["failed"], f"{pid} {tid}: unaccounted for"


@pytest.mark.parametrize(
    "pid", LANDED or [pytest.param("none", marks=pytest.mark.skip(reason="no product manifest committed yet"))]
)
def test_rows_landed_equal_the_publishers_count_or_the_table_says_why(pid):
    for tid, t in MANIFESTS[pid]["tables"].items():
        if t["rows_landed"] is None:
            continue  # a file: its bytes are the evidence
        if t["rows_landed"] != t["rows_published"]:
            assert t.get("count_mismatch_reason"), (
                f"{pid} {tid}: landed {t['rows_landed']} of {t['rows_published']} with no written reason"
            )
            assert PRODUCTS[pid]["count_mismatch_reason"][tid] == t["count_mismatch_reason"]


@pytest.mark.parametrize(
    "pid", LANDED or [pytest.param("none", marks=pytest.mark.skip(reason="no product manifest committed yet"))]
)
def test_every_object_is_named_by_its_hash_and_listed_once(pid):
    seen = set()
    for tid, t in MANIFESTS[pid]["tables"].items():
        for o in t["objects"]:
            assert o["uri"].startswith(f"ama://evidence/{pid}/") and f"/{o['sha256']}." in o["uri"]
            assert o["uri"] not in seen
            seen.add(o["uri"])


def test_every_catalogue_product_names_a_table_exclusion_that_exists_or_is_not_yet_discovered():
    for pid, m in MANIFESTS.items():
        if m:
            unknown = set(PRODUCTS[pid]["exclude"]) - set(m["discovered"])
            assert not unknown, f"{pid}: excludes tables the publisher no longer lists: {sorted(unknown)}"


def test_no_evidence_or_ndjson_zst_file_is_tracked_by_git():
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=config.ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    bad = [f for f in tracked if f.startswith("evidence/") or f.endswith(".ndjson.zst")]
    assert not bad, bad


def test_the_only_tracked_manifests_under_products_are_json_for_catalogue_products():
    for f in (config.MANIFESTS / "products").glob("*") if (config.MANIFESTS / "products").exists() else []:
        assert f.suffix == ".json" and f.stem in PRODUCTS, f.name
