"""The explorer's facet file (gold.write -> explore/all.json, docs/SPEC-UX.md section 9)."""
import json
from collections import Counter

import duckdb
import pyarrow as pa

from ama import config, gold, schema

GOLD = config.DATA / "gold"
FILES = str(GOLD / "sites" / "*" / "*.parquet")


def _load():
    index = json.loads((GOLD / "index.json").read_text())
    return index, json.loads((GOLD / index["explore"]["all"]["path"]).read_text())


def test_explore_listed_and_aligned_with_points():
    index, ex = _load()
    pts = json.loads((GOLD / index["points"]["all"]["path"]).read_text())
    n = ex["n"]
    assert index["explore"]["all"]["n"] == n == pts["n"]
    assert ex["id"] == pts["id"] and ex["lon"] == pts["lon"] and ex["lat"] == pts["lat"]
    for col in ("name", "legacy", "year"):
        assert len(ex[col]) == n, col
    for col in ("status", "country", "admin1", "production", "working_type"):
        assert len(ex[col]["i"]) == n and max(ex[col]["i"]) < len(ex[col]["values"]), col
    c = ex["commodity"]
    assert len(c["n"]) == n and sum(c["n"]) == len(c["v"]) and max(c["v"]) < len(c["values"])


def test_explore_counts_match_gold():
    """Every facet total in the file equals the same count taken from the gold Parquet."""
    _, ex = _load()
    con = duckdb.connect()
    con.execute(f"CREATE VIEW g AS SELECT * FROM read_parquet('{FILES}') WHERE country IS NOT NULL")

    def gold_counts(expr):
        return {k: v for k, v in con.execute(f"SELECT {expr}, count(*) FROM g GROUP BY 1").fetchall()}

    def file_counts(col):
        vals = ex[col]["values"]
        return {vals[k]: v for k, v in Counter(ex[col]["i"]).items()}

    assert file_counts("status") == gold_counts("status")
    assert file_counts("admin1") == gold_counts("admin1")
    assert file_counts("country") == gold_counts("country")
    assert file_counts("production") == gold_counts("has_production")
    assert file_counts("working_type") == gold_counts("working_type")
    assert sum(ex["legacy"]) == con.execute("SELECT count(*) FROM g WHERE is_legacy").fetchone()[0]
    years = Counter(y for y in ex["year"] if y)
    assert years == {k: v for k, v in gold_counts("discovery_year").items() if k is not None}
    # legacy flag agrees with the status dictionary
    leg = ex["status"]["legacy"]
    assert all(bool(l) == leg[s] for l, s in zip(ex["legacy"], ex["status"]["i"]))
    # commodities: every raw gold code, counted per site, lands on exactly one facet value
    raw_counts = gold_counts("unnest(list_distinct(commodity_codes))")
    values = ex["commodity"]["values"]
    owner = {r: i for i, v in enumerate(values) for r in v["raw"]}
    assert set(owner) == {k for k in raw_counts if k is not None}
    per_value = Counter(ex["commodity"]["v"])
    for i, v in enumerate(values):
        if len(v["raw"]) == 1:   # a value that folds several raw codes can count a site once for two codes
            assert per_value[i] == raw_counts[v["raw"][0]], v
    (with_any,) = con.execute("SELECT count(*) FROM g WHERE len(commodity_codes) > 0").fetchone()
    assert sum(1 for k in ex["commodity"]["n"] if k) == with_any


def test_explore_names_come_from_the_catalogue():
    _, ex = _load()
    names = {k: v for c in config.countries().values() for k, v in (c.get("admin1") or {}).items()}
    for code, name in zip(ex["admin1"]["values"], ex["admin1"]["names"]):
        assert name == (names.get(code, code) if code else None)
    terms = config.ontology("commodity")["terms"]
    for v in ex["commodity"]["values"]:
        if v["category"] != "unmapped":
            assert v["code"] in terms and v["name"] == terms[v["code"]]["name"] and v["category"] == terms[v["code"]]["category"]
        else:
            assert v["raw"] == [v["code"]] and v["code"] not in terms


def test_commodity_values_folding():
    terms = {"AU": {"name": "Gold", "category": "precious"}, "CU": {"name": "Copper", "category": "base"}}
    values, pos = gold.commodity_values(["GOLD", "AU", "ZZ", "CU", "AU"], terms)
    assert [v["code"] for v in values] == ["AU", "CU", "ZZ"]
    assert values[0]["raw"] == ["AU", "GOLD"] and values[2]["category"] == "unmapped"
    assert pos == {"AU": 0, "GOLD": 0, "CU": 1, "ZZ": 2}


def _sites(rows):
    cols = {f.name: [] for f in schema.GOLD_SITES}
    for r in rows:
        for f in schema.GOLD_SITES:
            cols[f.name].append(r.get(f.name))
    return pa.table(cols, schema=schema.GOLD_SITES)


def test_explore_deterministic_and_order_independent(tmp_path):
    base = dict(alt_names=[], working_type=None, coord_accuracy_m=None, description=None, primary_commodity_code=None,
                anchor_site_uid="x:1", member_count=1, sources=["x"], licences=["L"])
    rows = [
        {**base, "ama_id": "AMA-B", "name": "Bee", "status": "CLOSED", "is_legacy": True, "lon": 140.0, "lat": -30.0,
         "country": "AU", "admin1": "AU-QLD", "discovery_year": 1890, "has_production": True, "commodity_codes": ["AU", "GOLD", "XYZ"]},
        {**base, "ama_id": "AMA-A", "name": "Ay", "status": "OPERATING", "is_legacy": False, "lon": 141.0, "lat": -31.0,
         "country": "AU", "admin1": None, "discovery_year": None, "has_production": None, "commodity_codes": []},
        {**base, "ama_id": "AMA-C", "name": "Sea", "status": "ABANDONED", "is_legacy": True, "lon": 1.0, "lat": 1.0,
         "country": None, "admin1": None, "discovery_year": None, "has_production": False, "commodity_codes": ["CU"]},
    ]
    members = pa.table({f.name: [] for f in schema.GOLD_MEMBERS}, schema=schema.GOLD_MEMBERS)
    i1 = gold.write(_sites(rows), members, tmp_path / "a")
    gold.write(_sites(rows[::-1]), members, tmp_path / "b")
    a = (tmp_path / "a" / "explore" / "all.json").read_bytes()
    assert a == (tmp_path / "b" / "explore" / "all.json").read_bytes()
    ex = json.loads(a)
    assert i1["explore"]["all"] == {"path": "explore/all.json", "n": 2}
    assert ex["id"] == ["A", "B"] and ex["year"] == [0, 1890] and ex["legacy"] == [0, 1]
    assert ex["admin1"]["values"] == ["AU-QLD", None] and ex["admin1"]["names"] == ["Queensland", None]
    assert [v["code"] for v in ex["commodity"]["values"]] == ["AU", "XYZ"]   # CU is only on the overseas site
    assert ex["commodity"]["n"] == [0, 2] and ex["commodity"]["v"] == [0, 1]
