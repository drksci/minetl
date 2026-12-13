"""Acceptance tests for committed data. They run over EVERY source in the catalogue, so
adding a source needs no new test code: if these pass, the source meets the contract in
docs/SPEC.md. Do not weaken or skip these to make a source pass; fix the source."""
import glob
import os

import duckdb
import pyarrow.parquet as pq
import pytest

from ama import config, schema

SOURCES = config.sources()
REQUIRED_KEYS = {
    "title", "publisher", "jurisdiction", "priority", "kind", "url", "native_id", "buckets",
    "crs", "cadence", "licence", "licence_url", "attribution", "redistribute",
}
ENUMS = {"status": set(schema.STATUS), "working_type": set(schema.WORKING_TYPE)}
MAX_FILE_BYTES = 25 * 1024 * 1024


def files(layer: str, source_id: str) -> list[str]:
    return sorted(glob.glob(str(config.DATA / layer / source_id / "*.parquet")))


@pytest.mark.parametrize("sid", sorted(SOURCES))
def test_catalogue_entry_is_complete(sid):
    src = SOURCES[sid]
    assert REQUIRED_KEYS <= set(src), f"missing keys: {REQUIRED_KEYS - set(src)}"
    assert sid.startswith("au_") and sid == sid.lower()
    assert src["redistribute"] is True, "data for a non-redistributable source must not be committed"
    assert src["licence"] and src["licence_url"].startswith("http") and src["attribution"]


def test_priorities_are_unique():
    pr = [s["priority"] for s in SOURCES.values()]
    assert len(pr) == len(set(pr))


@pytest.mark.parametrize("sid", sorted(SOURCES))
def test_mapping_is_valid(sid):
    m = config.mapping(sid)
    assert m["source_id"] == sid
    derived = {"site_uid", "source_id", "native_id", "source_rows", "row_hash"}
    targets = set(m["fields"]) | set(m.get("constants", {}))
    assert targets <= set(schema.SILVER.names) - derived, f"not silver columns: {targets - set(schema.SILVER.names)}"
    assert {"name", "status", "status_raw", "lon", "lat"} <= set(m["fields"])
    assert {"jurisdiction", "coord_crs_src", "licence"} <= set(m.get("constants", {}))
    for name, spec in m["fields"].items():
        assert isinstance(spec.get("confidence"), (int, float)) and "pinned" in spec, name
        if spec.get("op") == "map":
            values = set(m["maps"][spec["map"]].values())
            assert values <= ENUMS[name], f"{name}: {values - ENUMS[name]} not in enum"
    manifest = config.manifest(sid)
    froms = set()
    for spec in m["fields"].values():
        froms |= set(spec["from"]) if isinstance(spec["from"], list) else {spec["from"]}
    assert froms <= set(manifest["schema"]) | {"_lon", "_lat"}


@pytest.mark.parametrize("sid", sorted(SOURCES))
def test_bronze_and_silver_match_manifest(sid):
    manifest = config.manifest(sid)
    bronze, silver = files("bronze", sid), files("silver", sid)
    assert len(bronze) == len(silver) == SOURCES[sid]["buckets"]
    assert sum(pq.read_metadata(f).num_rows for f in bronze) == manifest["rows"]
    assert sum(pq.read_metadata(f).num_rows for f in silver) == manifest["sites"]
    for f in silver:
        assert pq.read_schema(f).equals(schema.SILVER), f
        uids = pq.read_table(f, columns=["site_uid"])["site_uid"].to_pylist()
        assert uids == sorted(set(uids)), f"{f}: site_uid not sorted/unique"
    for f in bronze:
        assert set(manifest["schema"]) <= set(pq.read_schema(f).names), f


@pytest.mark.parametrize("sid", sorted(SOURCES))
def test_silver_quality(sid):
    g = str(config.DATA / "silver" / sid / "*.parquet")
    n, n_uid, bad_status, in_bbox, unknown, named = duckdb.execute(
        f"""SELECT count(*), count(DISTINCT site_uid),
                   count(*) FILTER (status NOT IN ({", ".join(repr(s) for s in schema.STATUS)})),
                   count(*) FILTER (lon BETWEEN 96 AND 168 AND lat BETWEEN -55 AND -8),
                   count(*) FILTER (status = 'UNKNOWN'), count(name)
            FROM read_parquet('{g}')"""
    ).fetchone()
    assert n == n_uid and bad_status == 0
    assert in_bbox >= 0.99 * n, "more than 1% of sites have no usable coordinates"
    assert named >= 0.9 * n
    if SOURCES[sid].get("status_available", True):
        assert unknown <= 0.10 * n, "too many UNKNOWN statuses: the status map is incomplete"


@pytest.mark.parametrize("sid", sorted(SOURCES))
def test_every_enum_value_is_mapped(sid):
    m = config.mapping(sid)
    g = str(config.DATA / "bronze" / sid / "*.parquet")
    for name, spec in m["fields"].items():
        if spec.get("op") != "map":
            continue
        col = spec["from"]
        seen = {r[0] for r in duckdb.execute(f"SELECT DISTINCT trim(\"{col}\") FROM read_parquet('{g}') WHERE \"{col}\" IS NOT NULL").fetchall()}
        assert seen <= set(m["maps"][spec["map"]]), f"{name}: unmapped source values {sorted(seen - set(m['maps'][spec['map']]))}"


def test_gold_contract():
    sites = pq.read_table(config.DATA / "gold" / "sites.parquet")
    members = pq.read_table(config.DATA / "gold" / "site_members.parquet")
    assert sites.schema.equals(schema.GOLD_SITES) and members.schema.equals(schema.GOLD_MEMBERS)
    ids = sites["ama_id"].to_pylist()
    assert ids == sorted(set(ids))
    assert set(sites["status"].to_pylist()) <= set(schema.LEGACY_STATUS)
    silver = str(config.DATA / "silver" / "*" / "*.parquet")
    gm = str(config.DATA / "gold" / "site_members.parquet")
    gs = str(config.DATA / "gold" / "sites.parquet")
    orphans, dup_member, multi_source, anchors, bad_count = duckdb.execute(
        f"""SELECT
          (SELECT count(*) FROM '{gm}' m ANTI JOIN read_parquet('{silver}') s USING (site_uid)),
          (SELECT count(*) FROM (SELECT site_uid FROM '{gm}' GROUP BY 1 HAVING count(*) > 1)),
          (SELECT count(*) FROM (SELECT ama_id, source_id FROM '{gm}' WHERE match_rule <> 'pin' GROUP BY ALL HAVING count(*) > 1)),
          (SELECT count(*) FROM (SELECT ama_id FROM '{gm}' GROUP BY 1 HAVING count(*) FILTER (is_anchor) <> 1)),
          (SELECT count(*) FROM '{gs}' g JOIN (SELECT ama_id, count(*) c FROM '{gm}' GROUP BY 1) USING (ama_id) WHERE g.member_count <> c)"""
    ).fetchone()
    assert (orphans, dup_member, multi_source, anchors, bad_count) == (0, 0, 0, 0, 0)


def test_no_oversized_files():
    for root, _, names in os.walk(config.DATA):
        for n in names:
            p = os.path.join(root, n)
            assert os.path.getsize(p) <= MAX_FILE_BYTES, f"{p} exceeds 25 MB: raise `buckets` for that source"
