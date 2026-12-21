"""The feature entity (SPEC section 9): workings and hazards that link to sites.

`tests/test_data_contract.py` runs over `config.sources()`, which is the site sources only; this file
is the same contract for `config.feature_sources()` (that file is not edited), plus tests of the
pieces that are new: the `join` op, the feature silver table, the e-mail redaction and the gold link.
"""

import glob
import json
import math
import os

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ama import config, fetch, gold, schema, transform

FEATURES = config.feature_sources()
MAX_FILE_BYTES = 25 * 1024 * 1024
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
    "entity",
}
ENUMS = {"feature_type": set(schema.FEATURE_TYPE), "remediation_status": set(schema.REMEDIATION_STATUS)}


def files(layer: str, sid: str) -> list[str]:
    return sorted(glob.glob(str(config.DATA / layer / sid / "*.parquet")))


# ---------------------------------------------------------------------------- catalogue split


def test_site_and_feature_sources_are_separate():
    assert set(FEATURES) == {"au_wa_wabmines", "au_vic_shafts", "au_qld_mineopenings", "au_qld_am", "au_qld_am_ugw"}
    assert not set(FEATURES) & set(config.sources())
    assert set(config.all_sources()) == set(config.sources()) | set(FEATURES)
    pr = [s["priority"] for s in config.all_sources().values()]
    assert len(pr) == len(set(pr)), "priorities are unique across every entity"
    assert not (config.DATA / "silver" / "au_wa_wabmines").exists(), "feature silver never sits in the site layer"
    assert config.silver_dir("au_wa_wabmines") == config.DATA / "silver_features" / "au_wa_wabmines"
    assert config.silver_dir("au_sa_mindep") == config.DATA / "silver" / "au_sa_mindep"


def test_nothing_pending_is_in_the_build():
    # A source whose licence or data is not ready waits in catalog/pending (inert, read by no loader).
    pending = {p.name.split(".")[0] for p in (config.CATALOG / "pending").glob("*.source.yaml")}
    assert not pending & set(config.all_sources())
    for sid in pending:
        assert not (config.CATALOG / "mappings" / f"{sid}.yaml").exists()
        assert not (config.DATA / "manifests" / f"{sid}.json").exists()
        assert not glob.glob(str(config.DATA / "*" / sid))


# ---------------------------------------------------------------------------- the contract, per feature source


@pytest.mark.parametrize("sid", sorted(FEATURES))
def test_feature_catalogue_entry_is_complete(sid):
    src = FEATURES[sid]
    assert REQUIRED_KEYS <= set(src), f"missing keys: {REQUIRED_KEYS - set(src)}"
    assert src["entity"] == "feature" and sid.startswith(src["country"].lower() + "_")
    lo, hi = config.countries()[src["country"]]["priority_band"]
    assert lo <= src["priority"] <= hi
    assert src["redistribute"] is True, "data for a non-redistributable source must not be committed"
    assert src["licence"] and src["licence_url"].startswith("http") and src["attribution"]
    assert src["licence_evidence"] in ("confirmed", "inferred")
    assert src["licence_statement"] and src["licence_statement_url"].startswith("http") and src["licence_checked"]
    assert set(src["licence_conditions"]) <= {"attribution", "share-alike", "non-commercial", "no-derivatives"}
    assert not {"non-commercial", "no-derivatives", "share-alike"} & set(src["licence_conditions"])
    ref = src.get("site_ref_source")
    assert ref is None or (ref in config.sources() and config.sources()[ref]["admin1"] == src["admin1"])


@pytest.mark.parametrize("sid", sorted(FEATURES))
def test_feature_mapping_is_valid(sid):
    m = config.mapping(sid)
    assert m["source_id"] == sid
    derived = {"feature_uid", "source_id", "native_id", "row_hash"}
    targets = set(m["fields"]) | set(m.get("constants", {}))
    assert targets <= set(schema.SILVER_FEATURES.names) - derived, targets - set(schema.SILVER_FEATURES.names)
    assert not {"country", "admin1", "licence"} & targets, "country, admin1 and licence come from the catalogue"
    assert {"feature_type", "remediation_status", "lon", "lat"} <= targets and "coord_crs_src" in m.get("constants", {})
    assert {"lon", "lat"} <= set(m["fields"])
    for name, spec in m["fields"].items():
        assert isinstance(spec.get("confidence"), (int, float)) and "pinned" in spec, name
        if spec.get("op") == "map":
            assert set(m["maps"][spec["map"]].values()) <= ENUMS[name], name
    for name, value in m.get("constants", {}).items():
        if name in ENUMS:
            assert value in ENUMS[name]
    manifest = config.manifest(sid)
    froms = set()
    for spec in m["fields"].values():
        froms |= set(spec["from"]) if isinstance(spec["from"], list) else {spec["from"]}
    assert froms <= set(manifest["schema"]) | {"_lon", "_lat"}


@pytest.mark.parametrize("sid", sorted(FEATURES))
def test_feature_bronze_and_silver_match_manifest(sid):
    manifest = config.manifest(sid)
    bronze, silver = files("bronze", sid), files("silver_features", sid)
    assert len(bronze) == len(silver) == FEATURES[sid]["buckets"]
    assert sum(pq.read_metadata(f).num_rows for f in bronze) == manifest["rows"]
    assert sum(pq.read_metadata(f).num_rows for f in silver) == manifest["sites"]
    # Completeness: the service's own count next to the rows fetched (a written reason is the only exception).
    assert manifest["reported_rows"] == manifest["fetched_rows"] or FEATURES[sid].get("count_mismatch_reason")
    for f in silver:
        assert pq.read_schema(f).equals(schema.SILVER_FEATURES), f
        uids = pq.read_table(f, columns=["feature_uid"])["feature_uid"].to_pylist()
        assert uids == sorted(set(uids)), f"{f}: feature_uid not sorted/unique"
    for f in bronze:
        assert set(manifest["schema"]) <= set(pq.read_schema(f).names), f
    # 1,000 to 2,500 rows per bucket (SPEC section 3), so a git diff stays small.
    assert 1000 <= manifest["rows"] / FEATURES[sid]["buckets"] <= 2500


@pytest.mark.parametrize("sid", sorted(FEATURES))
def test_feature_silver_quality(sid):
    g = str(config.DATA / "silver_features" / sid / "*.parquet")
    x0, y0, x1, y1 = config.countries()[FEATURES[sid]["country"]]["bbox"]
    n, bad_enum, in_bbox, bad_prov, bad_uid, empty_type = duckdb.execute(
        f"""SELECT count(*),
                   count(*) FILTER (feature_type NOT IN ({", ".join(repr(s) for s in schema.FEATURE_TYPE)})
                                    OR remediation_status NOT IN ({", ".join(repr(s) for s in schema.REMEDIATION_STATUS)})),
                   count(*) FILTER (lon BETWEEN {x0} AND {x1} AND lat BETWEEN {y0} AND {y1}),
                   count(*) FILTER (licence IS DISTINCT FROM '{FEATURES[sid]["licence"]}'
                                    OR country IS DISTINCT FROM '{FEATURES[sid]["country"]}'
                                    OR admin1 IS DISTINCT FROM '{FEATURES[sid]["admin1"]}'),
                   count(*) FILTER (feature_uid <> source_id || ':' || native_id OR source_id <> '{sid}'),
                   count(*) FILTER (feature_type_raw IS NULL AND feature_type <> 'OTHER')
            FROM read_parquet('{g}')"""
    ).fetchone()
    assert bad_enum == 0 and bad_prov == 0 and bad_uid == 0 and empty_type == 0
    # The floors of the site contract: a lowered floor needs a written reason in the catalogue.
    src = FEATURES[sid]
    min_in_bbox = src.get("min_in_bbox", 0.99)
    assert min_in_bbox == 0.99 or src.get("min_in_bbox_reason"), "min_in_bbox needs min_in_bbox_reason"
    assert in_bbox >= min_in_bbox * n, "too many features without a position in the country"
    min_typed = src.get("min_typed", 0.9)
    assert min_typed == 0.9 or src.get("min_typed_reason"), "min_typed needs min_typed_reason"
    (typed,) = duckdb.execute(f"SELECT count(feature_type_raw) FROM read_parquet('{g}')").fetchone()
    assert typed >= min_typed * n, "too many features with no feature type in the source"


@pytest.mark.parametrize("sid", sorted(FEATURES))
def test_every_feature_enum_value_is_mapped(sid):
    m = config.mapping(sid)
    g = str(config.DATA / "bronze" / sid / "*.parquet")
    for name, spec in m["fields"].items():
        if spec.get("op") not in ("map", "lookup"):
            continue
        cols = spec["from"] if isinstance(spec["from"], list) else [spec["from"]]
        expr = "coalesce(" + ", ".join(f"nullif(trim(\"{c}\"), '')" for c in cols) + ")"
        seen = {r[0] for r in duckdb.execute(f"SELECT DISTINCT {expr} FROM read_parquet('{g}')").fetchall()} - {None}
        assert seen <= set(m["maps"][spec["map"]]), (
            f"{name}: unmapped source values {sorted(seen - set(m['maps'][spec['map']]))}"
        )


@pytest.mark.parametrize("sid", sorted(FEATURES))
def test_no_email_address_is_committed(sid):
    g = str(config.DATA / "bronze" / sid / "*.parquet")
    cols = [
        c
        for c, t in zip(pq.read_schema(files("bronze", sid)[0]).names, pq.read_schema(files("bronze", sid)[0]).types)
        if t == pa.string()
    ]
    for c in cols:
        (n,) = duckdb.execute(
            f"SELECT count(*) FROM read_parquet('{g}') WHERE regexp_matches(\"{c}\", '[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+[.][A-Za-z]')"
        ).fetchone()
        assert n == 0, f"{sid}.{c}: {n} values hold an e-mail address (use `redact_emails: true`)"


def test_feature_files_are_small():
    for root, _, names in os.walk(config.DATA):
        for n in names:
            assert os.path.getsize(os.path.join(root, n)) <= MAX_FILE_BYTES


# ---------------------------------------------------------------------------- transform


def _rec(i, props, geom=(142.0, -30.0)):
    return {"id": str(i), "geometry": list(geom) if geom else None, "properties": props}


MAPPING = {
    "fields": {
        "site_native_ref": {"from": "ref", "null_values": [0]},
        "feature_type_raw": {"from": ["ty", "sub"]},
        "feature_type": {"from": ["ty", "sub"], "op": "map", "map": "feature_type"},
        "hazard_raw": {"from": ["edge", "depth"], "op": "join", "sep": " | "},
        "remediation_status": {"from": "grp", "op": "map", "map": "remediation_status"},
        "depth_m": {"from": "d", "op": "float", "null_values": [0]},
        "lon": {"from": "_lon"},
        "lat": {"from": "_lat"},
    },
    "constants": {"coord_crs_src": "EPSG:7844"},
    "maps": {"feature_type": {"Shaft": "SHAFT", "Adit": "ADIT"}, "remediation_status": {"Done": "REMEDIATED"}},
}
SRC = {"country": "AU", "admin1": "AU-WA", "licence": "L", "bbox": [96.0, -55.0, 168.0, -8.0]}


def test_join_op_keeps_every_non_blank_value_in_order():
    spec = {"from": ["a", "b", "c"], "op": "join", "sep": " | "}
    assert transform._apply(spec, {"a": "x", "b": " ", "c": "z"}, {}) == "x | z"
    assert transform._apply(spec, {"a": None, "b": "", "c": None}, {}) is None


def test_silver_features_table():
    recs = [
        _rec(
            1, {"ty": "Shaft", "sub": "Other", "edge": "Severe", "depth": "Deep", "grp": "Done", "ref": 12345, "d": 7.5}
        ),
        _rec(2, {"ty": None, "sub": "Mystery", "edge": None, "depth": None, "grp": "Other group", "ref": 0, "d": 0}),
        _rec(3, {"ty": "Adit", "grp": None, "ref": 9.0}, geom=(10.0, 50.0)),  # outside the country box
        _rec(4, {"ty": "Adit"}, geom=None),
    ]
    t = transform.silver_features_table("au_x_f", recs, MAPPING, SRC)
    assert t.schema.equals(schema.SILVER_FEATURES)
    r = {x["native_id"]: x for x in t.to_pylist()}
    assert (
        r["1"]["feature_uid"] == "au_x_f:1"
        and r["1"]["feature_type"] == "SHAFT"
        and r["1"]["feature_type_raw"] == "Shaft"
    )
    assert r["1"]["hazard_raw"] == "Severe | Deep" and r["1"]["remediation_status"] == "REMEDIATED"
    assert r["1"]["site_native_ref"] == "12345" and r["1"]["depth_m"] == 7.5 and r["1"]["country"] == "AU"
    # Nothing is dropped: an unmapped value is OTHER / UNKNOWN with the raw text kept; zero is "not recorded".
    assert (
        r["2"]["feature_type"] == "OTHER"
        and r["2"]["feature_type_raw"] == "Mystery"
        and r["2"]["remediation_status"] == "UNKNOWN"
    )
    assert r["2"]["site_native_ref"] is None and r["2"]["depth_m"] is None and r["2"]["hazard_raw"] is None
    assert r["3"]["country"] is None and r["3"]["admin1"] is None and r["3"]["site_native_ref"] == "9"
    assert r["4"]["lon"] is None and r["4"]["lat"] is None
    assert [x["feature_uid"] for x in t.to_pylist()] == sorted(x["feature_uid"] for x in t.to_pylist())


def test_redact_emails_changes_only_email_addresses():
    recs = [
        {"properties": {"a": "found by Ray raymo@example.com.au and sent", "b": "no address", "c": 5, "d": None}},
        {"properties": {"a": "x.y+z@a-b.org", "b": "email me@here.com, or you@there.org"}},
    ]
    n = fetch.redact_emails(recs)
    assert n == 3
    assert recs[0]["properties"] == {"a": "found by Ray [email removed] and sent", "b": "no address", "c": 5, "d": None}
    assert recs[1]["properties"] == {"a": "[email removed]", "b": "email [email removed], or [email removed]"}


# ---------------------------------------------------------------------------- the gold link


LAT = -30.0
M_PER_DEG_LON = math.pi / 180 * gold.EARTH_RADIUS_M * math.cos(math.radians(LAT))


def east(lon: float, metres: float) -> float:
    return lon + metres / M_PER_DEG_LON


def _gold_fixture(tmp_path):
    sites = pa.table(
        {
            "ama_id": ["AMA-A", "AMA-B", "AMA-C", "AMA-D"],
            "lon": [140.0, 141.0, east(142.0, 0), east(142.0, 100)],
            "lat": [LAT] * 4,
        }
    )
    members = pa.table(
        {
            "ama_id": ["AMA-A", "AMA-B", "AMA-C", "AMA-D"],
            "site_uid": ["s_ref:R1", "s_ref:R2", "s_other:O1", "s_other:O2"],
        }
    )
    rows = [
        # (native id, site_native_ref, lon, lat)
        ("f1", "R2", 140.0, LAT),  # ref wins over a nearer site: B is 96 km away
        ("f2", "NOPE", east(142.0, 40), LAT),  # ref does not resolve: nearest. C is 40 m, D 60 m
        ("f3", None, east(142.0, 50), LAT),  # equidistant (50 m) from C and D: smaller ama_id, C
        ("f4", None, east(142.0, 380), LAT),  # 280 m from D: beyond 250 m, no link
        ("f5", None, None, None),  # no position, no ref: none
        ("f6", "R1", None, None),  # ref, no position: linked, no distance
        ("f7", None, east(142.0, 340), LAT),  # 240 m from D: inside the radius
    ]
    out = []
    for nid, ref, lon, lat in rows:
        out.append(
            {
                "feature_uid": f"fs:{nid}",
                "source_id": "fs",
                "native_id": nid,
                "site_native_ref": ref,
                "feature_type": "SHAFT",
                "feature_type_raw": "Shaft",
                "condition_raw": None,
                "hazard_raw": None,
                "remediation_status": "UNKNOWN",
                "depth_m": None,
                "lon": lon,
                "lat": lat,
                "coord_crs_src": "EPSG:7844",
                "country": "AU",
                "admin1": "AU-WA",
                "licence": "L",
                "row_hash": "x",
            }
        )
    d = tmp_path / "fs"
    d.mkdir()
    pq.write_table(pa.Table.from_pylist(out, schema=schema.SILVER_FEATURES), d / "bucket-00.parquet")
    return sites, members, str(tmp_path / "*" / "*.parquet"), {"fs": {"site_ref_source": "s_ref"}}


def test_link_features(tmp_path):
    sites, members, glob_, sources = _gold_fixture(tmp_path)
    t = gold.link_features(sites, members, sources, glob_)
    assert t.schema.equals(schema.GOLD_FEATURES)
    got = {r["native_id"]: (r["ama_id"], r["link_rule"], r["link_distance_m"]) for r in t.to_pylist()}
    assert got["f1"] == ("AMA-B", "ref", pytest.approx(96_300, rel=0.01))
    assert got["f2"][:2] == ("AMA-C", "nearest") and got["f2"][2] == pytest.approx(40, abs=1)
    assert got["f3"][:2] == ("AMA-C", "nearest") and got["f3"][2] == pytest.approx(50, abs=1)
    assert got["f4"] == (None, "none", None)
    assert got["f5"] == (None, "none", None)
    assert got["f6"] == ("AMA-A", "ref", None)
    assert got["f7"][:2] == ("AMA-D", "nearest")
    assert [r["feature_uid"] for r in t.to_pylist()] == sorted(r["feature_uid"] for r in t.to_pylist())


def test_link_features_is_deterministic(tmp_path):
    sites, members, glob_, sources = _gold_fixture(tmp_path)
    a = gold.link_features(sites, members, sources, glob_)
    b = gold.link_features(sites, members, sources, glob_)
    assert transform.to_parquet(a) == transform.to_parquet(b)


# ---------------------------------------------------------------------------- the committed gold


def test_committed_gold_features_are_consistent():
    gdir = config.DATA / "gold"
    index = json.loads((gdir / "index.json").read_text())
    on_disk = sorted(str(p.relative_to(gdir)) for p in (gdir / "features").rglob("*.parquet"))
    assert sorted(e["path"] for e in index["features"]) == on_disk
    sites = str(gdir / "sites" / "*" / "*.parquet")
    total = 0
    for e in index["features"]:
        t = pq.read_table(gdir / e["path"])
        assert t.schema.equals(schema.GOLD_FEATURES) and t.num_rows == e["rows"]
        assert set(t["country"].to_pylist()) == {e["country"]} and set(t["admin1"].to_pylist()) == {e["admin1"]}
        uids = t["feature_uid"].to_pylist()
        assert uids == sorted(set(uids))
        assert e["linked"] == t.num_rows - t["link_rule"].to_pylist().count("none")
        total += t.num_rows
    refs = ", ".join(f"('{sid}', '{f['site_ref_source']}')" for sid, f in FEATURES.items() if f.get("site_ref_source"))
    silver = str(config.DATA / "silver_features" / "*" / "*.parquet")
    (n_silver,) = duckdb.execute(f"SELECT count(*) FROM read_parquet('{silver}')").fetchone()
    assert total == n_silver, "every silver feature is in gold, linked or not"
    feats = str(gdir / "features" / "*" / "*.parquet")
    bad_link, orphan, far, ref_missing = duckdb.execute(
        f"""SELECT
          (SELECT count(*) FROM read_parquet('{feats}') WHERE (link_rule = 'none') <> (ama_id IS NULL)
                                                           OR link_rule NOT IN ('ref', 'nearest', 'none')),
          (SELECT count(*) FROM read_parquet('{feats}') f ANTI JOIN read_parquet('{sites}') s USING (ama_id) WHERE f.ama_id IS NOT NULL),
          (SELECT count(*) FROM read_parquet('{feats}') WHERE link_rule = 'nearest' AND link_distance_m > {gold.FEATURE_LINK_M}),
          (SELECT count(*) FROM read_parquet('{feats}') f ANTI JOIN '{gdir / "site_members.parquet"}' m
             ON m.ama_id = f.ama_id AND m.site_uid = (SELECT ref_source FROM (VALUES {refs}) t(sid, ref_source) WHERE sid = f.source_id) || ':' || f.site_native_ref
             WHERE f.link_rule = 'ref')"""
    ).fetchone()
    assert (bad_link, orphan, far, ref_missing) == (0, 0, 0, 0)
    for e in index["features"]:  # positions are counted per source; a map layer needs them complete
        assert e["positions"] == sum(x["positions"] for x in e["sources"]) and e["rows"] == sum(
            x["rows"] for x in e["sources"]
        )
        assert e["positions_complete"] == all(x["positions"] == x["rows"] for x in e["sources"])
        for x in e["sources"]:
            assert x["positions_complete"] == (x["positions"] == x["rows"])
    qld = [x for e in index["features"] for x in e["sources"] if x["source_id"] == "au_qld_mineopenings"]
    assert qld == [{"source_id": "au_qld_mineopenings", "rows": 10439, "positions": 2094, "positions_complete": False}]


def test_features_change_no_site_file(tmp_path):
    """The proof that adding the feature layer left every gold site table, id and member alone: rebuild
    the sites and members from the committed site silver, write them with and without features, and
    compare every file of the site layer byte for byte with the committed gold; the index differs by the
    `features` list alone."""
    con = gold.connect()
    sites, members = gold.survive(con)
    feats = gold.link_features(sites, members)
    out = tmp_path / "gold"
    without = gold.write(sites, members, out)
    assert "features" not in without
    with_feats = gold.write(sites, members, out, feats)
    assert {k: v for k, v in with_feats.items() if k != "features"} == without
    committed = config.DATA / "gold"

    def layer(
        root,
    ):  # the files `gold.write` owns (sources.json: `ama.licences`; explore/: `ama.explore`, Track B; views/: `ama.model`, SPEC-MODEL 10)
        return sorted(
            str(p.relative_to(root))
            for p in root.rglob("*")
            if p.is_file()
            and not str(p.relative_to(root)).startswith(("features/", "explore/", "views/"))
            and p.name != "sources.json"
        )

    assert layer(out) == layer(committed)
    for rel in layer(out):
        if rel != "index.json":
            assert (out / rel).read_bytes() == (committed / rel).read_bytes(), rel
    assert json.loads((out / "index.json").read_text()) == json.loads((committed / "index.json").read_text())
    for p in sorted((out / "features").rglob("*.parquet")):
        assert p.read_bytes() == (committed / p.relative_to(out)).read_bytes()


# ---------------------------------------------------------------------------- A1.3b


def test_wa_depth_bands_and_decline_in_committed_silver():
    g = str(config.DATA / "silver_features" / "au_wa_wabmines" / "*.parquet")
    bands = dict(
        duckdb.execute(
            f"SELECT hazard_raw, count(*) FROM read_parquet('{g}') WHERE depth_min_m IS NOT NULL GROUP BY 1"
        ).fetchall()
    )
    assert bands and all(v for v in bands.values())
    rows = duckdb.execute(
        f"SELECT depth_m, depth_min_m, depth_max_m, hazard_raw FROM read_parquet('{g}') WHERE hazard_raw LIKE '%Deep (5-10 m)%'"
    ).fetchall()
    assert rows and all(r[0] is None and r[1] == 5 and r[2] == 10 for r in rows)
    open_band = duckdb.execute(
        f"SELECT count(*) FROM read_parquet('{g}') WHERE hazard_raw LIKE '%>20 m)%' AND depth_min_m = 20 AND depth_max_m IS NULL"
    ).fetchone()[0]
    assert open_band == 715
    (n,) = duckdb.execute(
        f"SELECT count(*) FROM read_parquet('{g}') WHERE feature_type = 'DECLINE' AND feature_type_raw = 'Decline'"
    ).fetchone()
    assert n == 17
    v = str(config.DATA / "silver_features" / "au_vic_shafts" / "*.parquet")
    (bad,) = duckdb.execute(
        f"SELECT count(*) FROM read_parquet('{v}') WHERE depth_m IS DISTINCT FROM depth_min_m OR depth_m IS DISTINCT FROM depth_max_m"
    ).fetchone()
    assert bad == 0


def test_arcgis_gappy_fetch_is_attribute_complete_and_never_invents_a_position(monkeypatch):
    bad = set(range(30, 71))  # the server fails on any window that holds one of these

    def fake(src, **kw):
        w = kw["where"]
        if kw.get("returnGeometry") == "false":
            last = int(w.split(">")[1])
            ids = [i for i in range(1, 101) if i > last][: kw["resultRecordCount"]]
            return {"features": [{"attributes": {"objectid": i, "n": f"r{i}"}} for i in ids]}
        lo, hi = (int(x.split(">=")[1] if ">=" in x else x.split("<=")[1]) for x in w.split(" AND "))
        if any(lo <= b <= hi for b in bad):
            return {"error": {"code": 400}}
        return {
            "features": [
                {"attributes": {"objectid": i}, "geometry": {"x": 140.0 + i / 1000, "y": -25.0}}
                for i in range(lo, hi + 1)
            ]
        }

    monkeypatch.setattr(fetch, "_arcgis_query", fake)
    recs = fetch.fetch_arcgis_gappy({"url": "x", "page_size": 30, "geometry_window": 25})
    assert [r["properties"]["objectid"] for r in recs] == list(range(1, 101))
    have = {r["properties"]["objectid"] for r in recs if r["geometry"]}
    assert have <= set(range(1, 101)) - bad
    assert all(r["geometry"] is None for r in recs if r["properties"]["objectid"] in bad)
    assert set(range(1, 30)) <= have and set(range(71, 101)) <= have
