"""Silver -> gold: the golden-record entity layer (one row per legacy mine site).

    python -m ama.gold

v0 resolver: every legacy silver row is its own entity (match_rule = "self"). The
cross-source resolver specified in docs/SPEC.md section 7 replaces `resolve()` only;
the survivorship and writing code below must not need to change.

Runs outside CocoIndex on purpose: it is a whole-dataset step (seconds in DuckDB),
so per-item memoisation buys nothing. Output is deterministic.
"""
from __future__ import annotations

import base64
import hashlib
import sys

import duckdb
import pyarrow as pa

from . import config, schema, transform


def ama_id(anchor_site_uid: str) -> str:
    digest = hashlib.sha1(anchor_site_uid.encode()).digest()
    return "AMA-" + base64.b32encode(digest).decode()[:10]


def load_legacy_silver(con: duckdb.DuckDBPyConnection) -> None:
    glob = str(config.DATA / "silver" / "*" / "*.parquet")
    legacy = ", ".join(f"'{s}'" for s in schema.LEGACY_STATUS)
    con.execute(
        f"CREATE TABLE silver AS SELECT * FROM read_parquet('{glob}') "
        f"WHERE status IN ({legacy}) AND lon IS NOT NULL AND lat IS NOT NULL"
    )


def resolve(con: duckdb.DuckDBPyConnection) -> None:
    """Create table members(anchor_site_uid, site_uid, match_rule, match_score)."""
    con.execute(
        "CREATE TABLE members AS "
        "SELECT site_uid AS anchor_site_uid, site_uid, 'self' AS match_rule, 1.0 AS match_score FROM silver"
    )


def build() -> tuple[pa.Table, pa.Table]:
    con = duckdb.connect()
    con.create_function("ama_id", ama_id, ["VARCHAR"], "VARCHAR")
    load_legacy_silver(con)
    resolve(con)
    # Survivorship v0: the anchor row supplies scalar values; list columns are unioned.
    sites = con.sql(
        """
        SELECT ama_id(m.anchor_site_uid) AS ama_id,
               a.name,
               list_sort(list_distinct(flatten(list(s.alt_names)))) AS alt_names,
               a.status, a.working_type,
               list_sort(list_distinct(flatten(list(s.commodity_codes)))) AS commodity_codes,
               a.primary_commodity_code, a.lon, a.lat, a.coord_accuracy_m,
               CAST(min(s.discovery_year) AS INTEGER) AS discovery_year,
               bool_or(s.has_production) AS has_production,
               a.description, a.jurisdiction,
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


def main() -> int:
    sites, members = build()
    if sites["ama_id"].null_count or len(set(sites["ama_id"].to_pylist())) != sites.num_rows:
        print("gold: ama_id is not unique", file=sys.stderr)
        return 1
    out = config.DATA / "gold"
    out.mkdir(parents=True, exist_ok=True)
    for name, table in (("sites", sites), ("site_members", members)):
        path = out / f"{name}.parquet"
        body = transform.to_parquet(table)
        if not path.exists() or path.read_bytes() != body:
            path.write_bytes(body)
    print(f"gold: sites={sites.num_rows} members={members.num_rows}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
