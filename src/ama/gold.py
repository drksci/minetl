"""Silver -> gold: the golden-record entity layer (one row per real-world site).

Every site with coordinates is in gold, whatever its status. "Abandoned" is the
`is_legacy` flag, not a restriction on what is kept.

    python -m ama.gold

v0 resolver: every silver row is its own entity (match_rule = "self"). The
cross-source resolver specified in docs/SPEC.md section 7 replaces `resolve()` only;
the survivorship and writing code below must not need to change.

Runs outside CocoIndex on purpose: it is a whole-dataset step (seconds in DuckDB),
so per-item memoisation buys nothing. Output is deterministic.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys

import duckdb
import pyarrow as pa
import pyarrow.compute  # noqa: F401

from . import config, schema, transform


def ama_id(anchor_site_uid: str) -> str:
    digest = hashlib.sha1(anchor_site_uid.encode()).digest()
    return "AMA-" + base64.b32encode(digest).decode()[:10]


def load_silver(con: duckdb.DuckDBPyConnection) -> None:
    glob = str(config.DATA / "silver" / "*" / "*.parquet")
    con.execute(f"CREATE TABLE silver AS SELECT * FROM read_parquet('{glob}') WHERE lon IS NOT NULL AND lat IS NOT NULL")


def resolve(con: duckdb.DuckDBPyConnection) -> None:
    """Create table members(anchor_site_uid, site_uid, match_rule, match_score)."""
    con.execute(
        "CREATE TABLE members AS "
        "SELECT site_uid AS anchor_site_uid, site_uid, 'self' AS match_rule, 1.0 AS match_score FROM silver"
    )


def build() -> tuple[pa.Table, pa.Table]:
    con = duckdb.connect()
    con.create_function("ama_id", ama_id, ["VARCHAR"], "VARCHAR")
    load_silver(con)
    resolve(con)
    # Survivorship v0: the anchor row supplies scalar values; list columns are unioned.
    legacy = ", ".join(f"'{x}'" for x in schema.LEGACY_STATUS)
    sites = con.sql(
        f"""
        SELECT ama_id(m.anchor_site_uid) AS ama_id,
               a.name,
               list_sort(list_distinct(flatten(list(s.alt_names)))) AS alt_names,
               a.status, a.status IN ({legacy}) AS is_legacy, a.working_type,
               list_sort(list_distinct(flatten(list(s.commodity_codes)))) AS commodity_codes,
               a.primary_commodity_code, a.lon, a.lat, a.coord_accuracy_m,
               CAST(min(s.discovery_year) AS INTEGER) AS discovery_year,
               bool_or(s.has_production) AS has_production,
               a.description, a.country, a.admin1,
               m.anchor_site_uid,
               CAST(count(*) AS INTEGER) AS member_count,
               list_sort(list_distinct(list(s.source_id))) AS sources,
               list_sort(list_distinct(list(s.licence))) AS licences
        FROM members m
        JOIN silver s ON s.site_uid = m.site_uid
        JOIN silver a ON a.site_uid = m.anchor_site_uid
        GROUP BY ALL
        ORDER BY ama_id
        """
    ).to_arrow_table()
    members = con.sql(
        """
        SELECT ama_id(m.anchor_site_uid) AS ama_id, m.site_uid, s.source_id,
               m.site_uid = m.anchor_site_uid AS is_anchor, m.match_rule, m.match_score
        FROM members m JOIN silver s USING (site_uid)
        ORDER BY ama_id, site_uid
        """
    ).to_arrow_table()
    return sites.cast(schema.GOLD_SITES), members.cast(schema.GOLD_MEMBERS)


def _write(path, body: bytes) -> None:
    if not path.exists() or path.read_bytes() != body:
        path.write_bytes(body)


def main() -> int:
    sites, members = build()
    ids = sites["ama_id"].to_pylist()
    if sites["ama_id"].null_count or len(set(ids)) != len(ids):
        print("gold: ama_id is not unique", file=sys.stderr)
        return 1
    out = config.DATA / "gold"
    (out / "sites").mkdir(parents=True, exist_ok=True)
    # One sites file per country/region keeps every file small and lets a reader fetch one
    # region. index.json lists the files, because HTTP readers cannot glob.
    # Path is sites/<country>/<admin1>.parquet; `_` stands for unknown: a national source's
    # sites with no region yet are in sites/<country>/_.parquet, sites outside every
    # catalogued country in sites/_/_.parquet.
    keys = sorted(set(zip([c or "_" for c in sites["country"].to_pylist()], [a or "_" for a in sites["admin1"].to_pylist()])))
    admin_col = pa.compute.fill_null(sites["admin1"], "_")
    country_col = pa.compute.fill_null(sites["country"], "_")
    index = {"schema_version": schema.SCHEMA_VERSION, "sites": [], "members": "site_members.parquet"}
    keep = set()
    for country, admin1 in keys:
        mask = pa.compute.and_(pa.compute.equal(country_col, country), pa.compute.equal(admin_col, admin1))
        part = sites.filter(mask)
        rel = f"sites/{country}/{admin1}.parquet"
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        _write(out / rel, transform.to_parquet(part))
        keep.add(out / rel)
        legacy = sum(1 for v in part["is_legacy"].to_pylist() if v)
        index["sites"].append({"country": None if country == "_" else country, "admin1": None if admin1 == "_" else admin1, "path": rel, "rows": part.num_rows, "legacy": legacy})
    for stale in (out / "sites").rglob("*.parquet"):
        if stale not in keep:
            stale.unlink()
    (out / "sites.parquet").unlink(missing_ok=True)  # pre-v2 layout
    _write(out / "site_members.parquet", transform.to_parquet(members))
    _write(out / "index.json", (json.dumps(index, indent=2, sort_keys=True) + "\n").encode())
    print(f"gold: sites={sites.num_rows} legacy={sum(i['legacy'] for i in index['sites'])} members={members.num_rows}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
