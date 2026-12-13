"""The explorer's facet file (src/ama/explore.py -> data/gold/explore/, docs/SPEC-UX.md section 9)."""
import json
from collections import Counter

import duckdb
import pyarrow as pa

from ama import config, explore, schema

GOLD = config.DATA / "gold"
FILES = str(GOLD / "sites" / "*" / "*.parquet")


def _load():
    index = json.loads((GOLD / "index.json").read_text())
    ex_index = json.loads((GOLD / "explore" / "index.json").read_text())
    return index, ex_index, json.loads((GOLD / ex_index["all"]["path"]).read_text())


def test_explore_aligned_with_points():
    index, ex_index, ex = _load()
    pts = json.loads((GOLD / index["points"]["all"]["path"]).read_text())
    n = ex["n"]
    assert ex_index["all"]["n"] == n == pts["n"]
    assert ex["id"] == pts["id"] and ex["lon"] == pts["lon"] and ex["lat"] == pts["lat"]
    for col in ("name", "legacy", "year"):
        assert len(ex[col]) == n, col
    for col in ("status", "country", "admin1", "production", "working_type"):
        assert len(ex[col]["i"]) == n and max(ex[col]["i"]) < len(ex[col]["values"]), col
    c = ex["commodity"]
    assert len(c["n"]) == n and sum(c["n"]) == len(c["v"]) and max(c["v"]) < len(c["values"])


def test_committed_explore_file_is_current():
    """The committed file is what `python -m ama.explore` writes from the committed gold."""
    index, ex_index, ex = _load()
    files = [str(GOLD / e["path"]) for e in index["sites"]]
    sites = duckdb.connect().sql(f"SELECT * FROM read_parquet({files!r})").to_arrow_table()
    fresh = explore.body(sites, explore.region_names(GOLD, index), config.ontology("site_status")["terms"], config.ontology("commodity")["terms"])
    assert fresh == ex, "data/gold/explore is stale: run `python -m ama.explore`"


def test_explore_counts_match_gold():
    """Every facet total in the file equals the same count taken from the gold Parquet."""
    _, _, ex = _load()
    con = duckdb.connect()
    con.execute(f"CREATE VIEW g AS SELECT * FROM read_parquet('{FILES}') WHERE country IS NOT NULL")

    def gold_counts(expr):
        return {k: v for k, v in con.execute(f"SELECT {expr}, count(*) FROM g GROUP BY 1").fetchall()}

    def file_counts(col):
        vals = ex[col]["values"]
        return {vals[k]: v for k, v in Counter(ex[col]["i"]).items()}

    for col, expr in (("status", "status"), ("admin1", "admin1"), ("country", "country"), ("production", "has_production"), ("working_type", "working_type")):
        assert file_counts(col) == gold_counts(expr), col
    assert sum(ex["legacy"]) == con.execute("SELECT count(*) FROM g WHERE is_legacy").fetchone()[0]
    assert Counter(y for y in ex["year"] if y) == {k: v for k, v in gold_counts("discovery_year").items() if k is not None}
    leg = ex["status"]["legacy"]
    assert all(bool(l) == leg[s] for l, s in zip(ex["legacy"], ex["status"]["i"]))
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


def test_region_names_come_from_gold_regions_file():
    index, _, ex = _load()
    reg = json.loads((GOLD / index["regions"]).read_text())
    names = {r["code"]: r["name"] for r in reg["regions"]}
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
    values, pos = explore.commodity_values(["GOLD", "AU", "ZZ", "CU", "AU"], terms)
    assert [v["code"] for v in values] == ["AU", "CU", "ZZ"]
    assert values[0]["raw"] == ["AU", "GOLD"] and values[2]["category"] == "unmapped"
    assert pos == {"AU": 0, "GOLD": 0, "CU": 1, "ZZ": 2}


def _sites(rows):
    cols = {f.name: [] for f in schema.GOLD_SITES}
    for r in rows:
        for f in schema.GOLD_SITES:
            cols[f.name].append(r.get(f.name))
    return pa.table(cols, schema=schema.GOLD_SITES)


def test_explore_deterministic_and_order_independent():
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
    terms = {"AU": {"name": "Gold", "category": "precious"}, "CU": {"name": "Copper", "category": "base"}}
    names = {"AU": "Australia", "AU-QLD": "Queensland"}
    a = explore.body(_sites(rows), names, {}, terms)
    assert json.dumps(a, sort_keys=True) == json.dumps(explore.body(_sites(rows[::-1]), names, {}, terms), sort_keys=True)
    assert a["n"] == 2 and a["id"] == ["A", "B"] and a["year"] == [0, 1890] and a["legacy"] == [0, 1]
    assert a["admin1"]["values"] == ["AU-QLD", None] and a["admin1"]["names"] == ["Queensland", None]
    assert [v["code"] for v in a["commodity"]["values"]] == ["AU", "XYZ"]   # CU is only on the overseas site
    assert a["commodity"]["n"] == [0, 2] and a["commodity"]["v"] == [0, 1]
