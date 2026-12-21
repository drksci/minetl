"""The value-model contract (docs/SPEC-UOD.md section 10), on the committed data.

Stands beside tests/test_data_contract.py and tests/test_feature_contract.py, which it does not touch. Points 1 to 7
follow the specification; the recount in point 6 is written independently of `ama.attributes.coverage` (SQL, not Python).
"""

import json

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ama import attributes, config, gold, schema, values

GOLD = config.DATA / "gold"
INDEX = json.loads((GOLD / "index.json").read_text())
BASES = json.loads((GOLD / "basis.json").read_text())["bases"]
RULES = attributes.rules()
P, C, B, M, N = attributes.PROV, attributes.CONF, attributes.BASIS, attributes.MEMBER, attributes.NOTE

TABLES = {  # (entity, table) -> (files, arrow schema)
    ("site", "silver"): (sorted((config.DATA / "silver").glob("*/*.parquet")), schema.SILVER),
    ("site", "gold"): ([GOLD / e["path"] for e in INDEX["sites"]], schema.GOLD_SITES),
    ("feature", "silver"): (sorted((config.DATA / "silver_features").glob("*/*.parquet")), schema.SILVER_FEATURES),
    ("feature", "gold"): ([GOLD / e["path"] for e in INDEX["features"]], schema.GOLD_FEATURES),
}
KEYS = [k for k in TABLES]


def rel(key):
    return f"read_parquet({[str(f) for f in TABLES[key][0]]!r})"


def known_sql(a):
    cols = [f'"{c}"' for c in attributes.value_columns(a)]
    if a["type"] in ("texts", "terms"):
        return f"coalesce(len({cols[0]}), 0) > 0"
    sql = " AND ".join(f"{c} IS NOT NULL" for c in cols)
    if a.get("unknown_value") is not None:
        sql += f" AND {cols[0]} <> '{a['unknown_value']}'"
    return sql


def one(sql):
    return duckdb.sql(sql).fetchall()[0][0]


# 1. every attribute is a column of its tables with its companions; no attribute column lacks an entry
@pytest.mark.parametrize("key", KEYS)
def test_registry_and_tables_agree(key):
    entity, table = key
    files, sch = TABLES[key]
    declared = attributes.base_columns(entity, table) + attributes.all_companions(entity, table)
    assert sorted(declared) == sorted(sch.names), "registry and schema.py disagree"
    assert len(set(declared)) == len(declared)
    for f in files:
        assert pq.read_schema(f).equals(sch), f
    registered = {a["id"] for a in attributes.attributes(entity, table)}
    assert registered and all(a["entity"] == entity for a in attributes.entries(entity, table))
    for a in attributes.attributes(entity, table):
        assert set(attributes.companion_names(a, entity, table)) <= set(sch.names), a["id"]
    unregistered = {c for c in sch.names if "__" not in c} - set(attributes.base_columns(entity, table))
    assert not unregistered


# 2. provenance is one of five codes, confidence is in [0, 1] and never null
@pytest.mark.parametrize("key", KEYS)
def test_provenance_and_confidence_are_valid(key):
    codes = ", ".join(repr(c) for c in values.PROVENANCE)
    for a in attributes.attributes(*key):
        p, c = f'"{a["id"]}{P}"', f'"{a["id"]}{C}"'
        bad = one(
            f"SELECT count(*) FROM {rel(key)} WHERE {p} IS NULL OR {p} NOT IN ({codes}) OR {c} IS NULL OR {c} < 0 OR {c} > 1"
        )
        assert bad == 0, (key, a["id"])


# 3. unknown has confidence 0 and an UNKNOWN or null value; a known value is never unknown
@pytest.mark.parametrize("key", KEYS)
def test_unknown_is_stated_and_known_is_not_unknown(key):
    for a in attributes.attributes(*key):
        p, c = f'"{a["id"]}{P}"', f'"{a["id"]}{C}"'
        k = known_sql(a)
        assert one(f"SELECT count(*) FROM {rel(key)} WHERE {p} = 'unknown' AND ({k} OR {c} <> 0)") == 0, (key, a["id"])
        assert (
            one(f"SELECT count(*) FROM {rel(key)} WHERE {p} IN ('source', 'derived', 'inferred') AND NOT ({k})") == 0
        ), (key, a["id"])
        assert (
            one(f"SELECT count(*) FROM {rel(key)} WHERE {p} = 'not_applicable'") == 0
        )  # no attribute has an applies_when rule yet


# 4. source values have a member (gold sites) and a basis naming a mapping field; derived values a current rule
@pytest.mark.parametrize("key", KEYS)
def test_basis_backs_every_value(key):
    by_kind = {
        k: sorted(int(i) for i, b in BASES.items() if b["kind"] == k)
        for k in ("source", "catalogue", "rule", "unknown")
    }
    source_like = by_kind["source"] + by_kind["catalogue"]
    current = [
        int(i) for i, b in BASES.items() if b["kind"] == "rule" and RULES[b["rule_id"]]["version"] == b["version"]
    ]
    for i, b in BASES.items():
        assert b["fields"] if b["kind"] in ("source", "catalogue") else True, b
        assert b["kind"] != "rule" or b["rule_id"] in RULES, b
    for a in attributes.attributes(*key):
        p, bs = f'"{a["id"]}{P}"', f'"{a["id"]}{B}"'
        assert (
            one(
                f"SELECT count(*) FROM {rel(key)} WHERE {p} = 'source' AND {bs} NOT IN ({', '.join(map(str, source_like))})"
            )
            == 0
        ), (key, a["id"])
        assert (
            one(
                f"SELECT count(*) FROM {rel(key)} WHERE {p} = 'derived' AND {bs} NOT IN ({', '.join(map(str, current))})"
            )
            == 0
        ), (key, a["id"])
        assert (
            one(
                f"SELECT count(*) FROM {rel(key)} WHERE {p} = 'unknown' AND {bs} NOT IN ({', '.join(map(str, by_kind['unknown']))})"
            )
            == 0
        ), (key, a["id"])
        if key == ("site", "gold"):
            m = f'"{a["id"]}{M}"'
            assert one(f"SELECT count(*) FROM {rel(key)} WHERE {p} = 'source' AND {m} IS NULL") == 0, a["id"]
            assert one(f"SELECT count(*) FROM {rel(key)} WHERE {p} = 'unknown' AND {m} IS NOT NULL") == 0, a["id"]
            # the member is a member of the site: its site_uid is in site_members for that site
            assert (
                one(f"""SELECT count(*) FROM {rel(key)} g WHERE {m} IS NOT NULL AND NOT EXISTS
                           (SELECT 1 FROM read_parquet('{GOLD / "site_members.parquet"}') x WHERE x.ama_id = g.ama_id AND x.site_uid = g.{m})""")
                == 0
            ), a["id"]


def test_basis_json_is_what_the_catalogue_gives():
    assert json.loads((GOLD / "basis.json").read_text()) == attributes.basis_json(attributes.all_bases())
    assert json.loads((GOLD / "attributes.json").read_text()) == attributes.attributes_json()
    assert all(INDEX[k] == f"{k}.json" for k in ("attributes", "basis", "coverage"))
    assert len({b["analysis_id"] for b in BASES.values()}) == len(BASES)


# 5. no main column holds a value supported only by inference
@pytest.mark.parametrize("key", KEYS)
def test_main_columns_hold_no_inferred_value(key):
    for a in attributes.attributes(*key):
        assert one(f"SELECT count(*) FROM {rel(key)} WHERE \"{a['id']}{P}\" = 'inferred'") == 0, (key, a["id"])
    assert not [
        c for c in TABLES[key][1].names if "__inferred" in c
    ]  # the inferred set is U-last; none is published yet


# 6. coverage.json equals a recount of the tables
def grade_sql(c):
    return f"CASE WHEN {c} >= 0.8 THEN 'high' WHEN {c} >= 0.5 THEN 'medium' ELSE 'low' END"


def recount(rel_sql, entity, table, where="TRUE"):
    out = {}
    for a in attributes.attributes(entity, table):
        p, c = f'"{a["id"]}{P}"', f'"{a["id"]}{C}"'
        prov = dict(duckdb.sql(f"SELECT {p}, count(*) FROM {rel_sql} WHERE {where} GROUP BY 1").fetchall())
        grade = dict(
            duckdb.sql(
                f"SELECT {grade_sql(c)}, count(*) FROM {rel_sql} WHERE {where} AND {p} IN ('source', 'derived', 'inferred') GROUP BY 1"
            ).fetchall()
        )
        out[a["id"]] = {
            "n": sum(prov.values()),
            "provenance": {k: prov[k] for k in values.PROVENANCE if k in prov},
            "grade": {k: grade[k] for k in values.GRADES if k in grade},
        }
    return out


def test_coverage_equals_a_recount():
    cov = json.loads((GOLD / "coverage.json").read_text())
    region = "coalesce(admin1, CASE WHEN country IS NULL THEN 'outside' ELSE country || ':unplaced' END)"
    for entity in ("site", "feature"):
        key = (entity, "gold")
        assert cov["gold"][entity]["all"] == recount(rel(key), entity, "gold")
        regions = [r for (r,) in duckdb.sql(f"SELECT DISTINCT {region} FROM {rel(key)} ORDER BY 1").fetchall()]
        assert sorted(cov["gold"][entity]["region"]) == regions
        for r in regions:
            assert cov["gold"][entity]["region"][r] == recount(rel(key), entity, "gold", f"{region} = '{r}'"), (
                entity,
                r,
            )
    for entity, layer in (("site", "silver"), ("feature", "silver_features")):
        sources = sorted(p.name for p in (config.DATA / layer).iterdir())
        assert sorted(cov["silver"][entity]) == sources
        for sid in sources:
            files = [str(f) for f in sorted((config.DATA / layer / sid).glob("*.parquet"))]
            assert cov["silver"][entity][sid] == recount(f"read_parquet({files!r})", entity, "silver"), sid


# 7. companions add columns and change nothing else: a rebuild from silver reproduces every committed gold file
def _concat(files):
    return pa.concat_tables([pq.read_table(f) for f in files]).sort_by(
        [("ama_id" if "sites" in str(files[0]) else "feature_uid", "ascending")]
    )


def test_gold_rebuild_matches_the_committed_files_and_ids_and_members_are_stable():
    sites, members = gold.survive(gold.connect())
    committed_sites = _concat(TABLES[("site", "gold")][0])
    assert sites.sort_by("ama_id").equals(committed_sites)
    assert members.equals(pq.read_table(GOLD / "site_members.parquet"))
    assert len(set(sites["ama_id"].to_pylist())) == sites.num_rows
    feats = gold.link_features(sites, members)
    assert feats.equals(_concat(TABLES[("feature", "gold")][0]))


@pytest.mark.parametrize("entity, layer", [("site", "silver"), ("feature", "silver_features")])
def test_silver_companions_are_a_function_of_the_base_row_and_its_mapping(entity, layer):
    for d in sorted((config.DATA / layer).iterdir()):
        mapping = config.mapping(d.name)
        for f in sorted(d.glob("*.parquet")):
            t = pq.read_table(f)
            assert attributes.add_companions(t, entity, d.name, mapping).equals(t), f
