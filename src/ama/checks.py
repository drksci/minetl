"""Drift and quality checks. Run after fetch + pipeline + gold.

    python -m ama.checks            # writes drift-report.md if anything needs a human

Two severities:
  * ERROR  -> exit 1, the sync must not commit (data would be wrong or broken).
  * DRIFT  -> exit 0, drift-report.md is written and the workflow opens an issue.
"""

from __future__ import annotations

import sys

import duckdb

from . import config, schema

ROW_DROP_ERROR = 0.20  # a source losing >20% of rows is treated as a broken fetch


def check_source(source_id: str, errors: list[str], drift: list[str]) -> None:
    m = config.manifest(source_id)
    if m is None:
        return
    mapping = config.mapping(source_id)

    prev = m.get("previous_schema")
    if prev is not None and prev != m["schema"]:
        added = sorted(set(m["schema"]) - set(prev))
        removed = sorted(set(prev) - set(m["schema"]))
        retyped = sorted(
            k
            for k in set(prev) & set(m["schema"])
            if prev[k] != m["schema"][k] and "null" not in (prev[k], m["schema"][k])
        )
        if added:
            drift.append(f"`{source_id}`: new source fields {added} (unmapped until added to the mapping)")
        if removed:
            drift.append(f"`{source_id}`: source fields removed {removed}")
        if retyped:
            drift.append(f"`{source_id}`: source field types changed {[(k, prev[k], m['schema'][k]) for k in retyped]}")

    used: set[str] = set()
    for spec in mapping["fields"].values():
        used |= set(spec["from"]) if isinstance(spec["from"], list) else {spec["from"]}
    missing = sorted(used - set(m["schema"]) - {"_lon", "_lat"})
    if missing:
        errors.append(f"`{source_id}`: mapping reads fields that are not in the source: {missing}")

    prev_rows = m.get("previous_rows")
    if prev_rows and m["rows"] < prev_rows * (1 - ROW_DROP_ERROR):
        errors.append(f"`{source_id}`: rows fell from {prev_rows} to {m['rows']}")

    con = duckdb.connect()
    silver = str(config.silver_dir(source_id) / "*.parquet")
    bronze = str(config.DATA / "bronze" / source_id / "*.parquet")
    for name, spec in mapping["fields"].items():
        if spec.get("op") != "map" and not (
            spec.get("op") == "lookup" and config.entity(config.all_sources()[source_id]) == "feature"
        ):
            continue  # a feature's lookup (depth bands) must be complete too; a site's (regions) may be partial by design
        known = set(mapping["maps"][spec["map"]])
        cols = (
            spec["from"] if isinstance(spec["from"], list) else [spec["from"]]
        )  # a list: the first non-blank value wins
        expr = "coalesce(" + ", ".join(f"nullif(trim(\"{c}\"), '')" for c in cols) + ")"
        seen = {r[0] for r in con.execute(f"SELECT DISTINCT {expr} FROM read_parquet('{bronze}')").fetchall()} - {None}
        if seen - known:
            drift.append(f"`{source_id}`: unmapped `{spec['from']}` values for `{name}`: {sorted(seen - known)}")

    src = config.all_sources()[source_id]
    x0, y0, x1, y1 = config.countries()[src["country"]]["bbox"]
    if config.entity(src) == "feature":
        n, n_uid, bad_enum, bad_xy = con.execute(
            f"""SELECT count(*), count(DISTINCT feature_uid),
                       count(*) FILTER (feature_type NOT IN ({", ".join(repr(s) for s in schema.FEATURE_TYPE)})
                                        OR remediation_status NOT IN ({", ".join(repr(s) for s in schema.REMEDIATION_STATUS)})),
                       count(*) FILTER (lon IS NULL OR lon NOT BETWEEN {x0} AND {x1} OR lat NOT BETWEEN {y0} AND {y1})
                FROM read_parquet('{silver}')"""
        ).fetchone()
        if n != n_uid:
            errors.append(f"`{source_id}`: feature_uid not unique in silver ({n} rows, {n_uid} ids)")
        if n != m.get("sites", n):
            errors.append(f"`{source_id}`: silver has {n} features, manifest says {m['sites']}")
        if bad_enum:
            errors.append(
                f"`{source_id}`: {bad_enum} silver rows have a feature_type or remediation_status outside the enum"
            )
        if bad_xy > (1 - src.get("min_in_bbox", 0.99)) * n:
            drift.append(
                f"`{source_id}`: {bad_xy} silver rows have no coordinates or lie outside the country's bounding box"
            )
        return
    n, n_uid, bad_status, bad_xy = con.execute(
        f"""SELECT count(*), count(DISTINCT site_uid),
                   count(*) FILTER (status NOT IN ({", ".join(repr(s) for s in schema.STATUS)})),
                   count(*) FILTER (lon NOT BETWEEN {x0} AND {x1} OR lat NOT BETWEEN {y0} AND {y1})
            FROM read_parquet('{silver}')"""
    ).fetchone()
    if n != n_uid:
        errors.append(f"`{source_id}`: site_uid not unique in silver ({n} rows, {n_uid} ids)")
    if n != m.get("sites", n):
        errors.append(f"`{source_id}`: silver has {n} sites, manifest says {m['sites']}")
    if bad_status:
        errors.append(f"`{source_id}`: {bad_status} silver rows have a status outside the enum")
    allowed_out = 1 - src.get("min_in_bbox", 0.99)
    if bad_xy > allowed_out * n:
        drift.append(f"`{source_id}`: {bad_xy} silver rows have coordinates outside the country's bounding box")


def main() -> int:
    errors: list[str] = []
    drift: list[str] = []
    for source_id in sorted(config.all_sources()):
        check_source(source_id, errors, drift)
    for e in errors:
        print(f"ERROR {e}")
    for d in drift:
        print(f"DRIFT {d}")
    report = config.ROOT / "drift-report.md"
    report.unlink(missing_ok=True)
    if errors or drift:
        lines = ["The scheduled sync found changes that need a human.", ""]
        lines += [f"- **ERROR** {e}" for e in errors] + [f"- **DRIFT** {d}" for d in drift]
        lines += [
            "",
            "Fix by editing `catalog/mappings/<source>.yaml` (see docs/SPEC.md section 6), then re-run the sync workflow.",
        ]
        report.write_text("\n".join(lines) + "\n")
    print(f"checks: errors={len(errors)} drift={len(drift)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
