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
    "title",
    "publisher",
    "country",
    "admin1",
    "priority",
    "kind",
    "url",
    "native_id",
    "buckets",
    "crs",
    "cadence",
    "licence",
    "licence_url",
    "attribution",
    "redistribute",
}
ENUMS = {"status": set(schema.STATUS), "working_type": set(schema.WORKING_TYPE)}
MAX_FILE_BYTES = 25 * 1024 * 1024


def files(layer: str, source_id: str) -> list[str]:
    return sorted(glob.glob(str(config.DATA / layer / source_id / "*.parquet")))


@pytest.mark.parametrize("sid", sorted(SOURCES))
def test_catalogue_entry_is_complete(sid):
    src = SOURCES[sid]
    assert REQUIRED_KEYS <= set(src), f"missing keys: {REQUIRED_KEYS - set(src)}"
    assert sid == sid.lower() and sid.startswith(src["country"].lower() + "_")
    assert src["country"] in config.countries()
    assert src["admin1"] is None or src["admin1"].startswith(src["country"] + "-")
    lo, hi = config.countries()[src["country"]]["priority_band"]
    assert lo <= src["priority"] <= hi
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
    assert "coord_crs_src" in m.get("constants", {})
    assert not {"country", "admin1", "licence"} & targets, "country, admin1 and licence come from the catalogue"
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
    x0, y0, x1, y1 = config.countries()[SOURCES[sid]["country"]]["bbox"]
    n, n_uid, bad_status, in_bbox, unknown, named, bad_prov = duckdb.execute(
        f"""SELECT count(*), count(DISTINCT site_uid),
                   count(*) FILTER (status NOT IN ({", ".join(repr(s) for s in schema.STATUS)})),
                   count(*) FILTER (lon BETWEEN {x0} AND {x1} AND lat BETWEEN {y0} AND {y1}),
                   count(*) FILTER (status = 'UNKNOWN' AND status_raw IS NOT NULL), count(name),
                   count(*) FILTER (licence IS DISTINCT FROM '{SOURCES[sid]["licence"]}'
                                    OR (country IS DISTINCT FROM '{SOURCES[sid]["country"]}'
                                        AND lon BETWEEN {x0} AND {x1} AND lat BETWEEN {y0} AND {y1}))
            FROM read_parquet('{g}')"""
    ).fetchone()
    assert n == n_uid and bad_status == 0
    assert bad_prov == 0, "every silver row must carry its country and licence"
    # Default 99% inside the country's box; a source may lower it with a written reason.
    min_in_bbox = SOURCES[sid].get("min_in_bbox", 0.99)
    assert min_in_bbox == 0.99 or SOURCES[sid].get("min_in_bbox_reason"), "min_in_bbox needs min_in_bbox_reason"
    assert in_bbox >= min_in_bbox * n, "too many sites without usable coordinates in the country"
    min_named = SOURCES[sid].get("min_named", 0.9)
    assert min_named == 0.9 or SOURCES[sid].get("min_named_reason"), "min_named needs min_named_reason"
    assert named >= min_named * n, "too many unnamed sites"
    if SOURCES[sid].get("status_available", True):
        # Rows whose source gives no status are honestly UNKNOWN; this guards the map itself.
        assert unknown <= 0.10 * n, "too many source statuses map to UNKNOWN: the status map is incomplete"


@pytest.mark.parametrize("sid", sorted(SOURCES))
def test_every_enum_value_is_mapped(sid):
    m = config.mapping(sid)
    g = str(config.DATA / "bronze" / sid / "*.parquet")
    for name, spec in m["fields"].items():
        if spec.get("op") != "map":
            continue
        col = spec["from"]
        seen = {
            r[0]
            for r in duckdb.execute(
                f'SELECT DISTINCT trim("{col}") FROM read_parquet(\'{g}\') WHERE "{col}" IS NOT NULL'
            ).fetchall()
        }
        assert seen <= set(m["maps"][spec["map"]]), (
            f"{name}: unmapped source values {sorted(seen - set(m['maps'][spec['map']]))}"
        )


def test_gold_contract():
    import json

    gold = config.DATA / "gold"
    index = json.loads((gold / "index.json").read_text())
    on_disk = sorted(str(p.relative_to(gold)) for p in (gold / "sites").rglob("*.parquet"))
    assert sorted(e["path"] for e in index["sites"]) == on_disk
    all_ids = []
    for e in index["sites"]:
        t = pq.read_table(gold / e["path"])
        assert t.schema.equals(schema.GOLD_SITES), e["path"]
        assert t.num_rows == e["rows"] and set(t["country"].to_pylist()) == {e["country"]}
        assert set(t["admin1"].to_pylist()) == {e["admin1"]}
        ids = t["ama_id"].to_pylist()
        assert ids == sorted(set(ids))
        all_ids += ids
        for status, is_legacy, sources, licences in zip(
            *(t[c].to_pylist() for c in ("status", "is_legacy", "sources", "licences"))
        ):
            assert status in schema.STATUS and is_legacy == (status in schema.LEGACY_STATUS)
            assert sources and licences, "every gold row must carry its sources and licences"
    assert len(all_ids) == len(set(all_ids))
    members = pq.read_table(gold / "site_members.parquet")
    assert members.schema.equals(schema.GOLD_MEMBERS)
    silver = str(config.DATA / "silver" / "*" / "*.parquet")
    gm = str(gold / "site_members.parquet")
    gs = str(gold / "sites" / "*" / "*.parquet")
    orphans, dup_member, multi_source, anchors, bad_count, missing = duckdb.execute(
        f"""SELECT
          (SELECT count(*) FROM '{gm}' m ANTI JOIN read_parquet('{silver}') s USING (site_uid)),
          (SELECT count(*) FROM (SELECT site_uid FROM '{gm}' GROUP BY 1 HAVING count(*) > 1)),
          (SELECT count(*) FROM (SELECT ama_id, source_id FROM '{gm}' WHERE match_rule <> 'pin' GROUP BY ALL HAVING count(*) > 1)),
          (SELECT count(*) FROM (SELECT ama_id FROM '{gm}' GROUP BY 1 HAVING count(*) FILTER (is_anchor) <> 1)),
          (SELECT count(*) FROM read_parquet('{gs}') g JOIN (SELECT ama_id, count(*) c FROM '{gm}' GROUP BY 1) USING (ama_id) WHERE g.member_count <> c),
          (SELECT count(*) FROM read_parquet('{silver}') s ANTI JOIN '{gm}' m USING (site_uid) WHERE s.lon IS NOT NULL AND s.lat IS NOT NULL)"""
    ).fetchone()
    assert (orphans, dup_member, multi_source, anchors, bad_count, missing) == (0, 0, 0, 0, 0, 0)


def test_no_oversized_files():
    for root, _, names in os.walk(config.DATA):
        for n in names:
            p = os.path.join(root, n)
            assert os.path.getsize(p) <= MAX_FILE_BYTES, f"{p} exceeds 25 MB: raise `buckets` for that source"


@pytest.mark.parametrize("sid", sorted(SOURCES))
def test_licence_bibliography_entry(sid):
    src = SOURCES[sid]
    assert src["licence_evidence"] in ("confirmed", "inferred")
    assert src["licence_statement"] and src["licence_statement_url"].startswith("http") and src["licence_checked"]
    allowed = {"attribution", "share-alike", "non-commercial", "no-derivatives"}
    assert set(src["licence_conditions"]) <= allowed
    # Restrictive sources must not be mixed into the permissive committed layers.
    assert (
        not {"non-commercial", "no-derivatives", "share-alike"} & set(src["licence_conditions"])
        or not src["redistribute"]
    )


def test_generated_licence_files_are_current():
    from ama import licences

    for path, gen in licences.TARGETS:
        assert path.read_text() == gen(), f"{path.name} is stale: run `python -m ama.licences`"


def test_gold_points_and_extent():
    """The map's first paint: an extent and compact point files limited to catalogued countries."""
    import json

    import duckdb

    from ama import config

    gold = config.DATA / "gold"
    index = json.loads((gold / "index.json").read_text())
    x0, y0, x1, y1 = index["extent"]
    boxes = [c["bbox"] for c in config.countries().values()]
    assert any(b[0] <= x0 and b[1] <= y0 and x1 <= b[2] and y1 <= b[3] for b in boxes), index["extent"]
    files = str(gold / "sites" / "*" / "*.parquet")
    for name, cond in (("legacy", "is_legacy AND country IS NOT NULL"), ("all", "country IS NOT NULL")):
        pts = json.loads((gold / index["points"][name]["path"]).read_text())
        (expected,) = duckdb.execute(f"SELECT count(*) FROM read_parquet('{files}') WHERE {cond}").fetchone()
        assert (
            pts["n"] == index["points"][name]["n"] == expected == len(pts["id"]) == len(pts["lon"]) == len(pts["lat"])
        )
        assert pts["id"] == sorted(pts["id"])
        assert x0 <= min(pts["lon"]) and max(pts["lon"]) <= x1 and y0 <= min(pts["lat"]) and max(pts["lat"]) <= y1
