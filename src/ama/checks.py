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
        retyped = sorted(k for k in set(prev) & set(m["schema"]) if prev[k] != m["schema"][k] and "null" not in (prev[k], m["schema"][k]))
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
    silver = str(config.DATA / "silver" / source_id / "*.parquet")
    bronze = str(config.DATA / "bronze" / source_id / "*.parquet")
    for name, spec in mapping["fields"].items():
        if spec.get("op") != "map":
            continue
        known = set(mapping["maps"][spec["map"]])
        seen = {r[0] for r in con.execute(f'SELECT DISTINCT trim("{spec["from"]}") FROM read_parquet(\'{bronze}\') WHERE "{spec["from"]}" IS NOT NULL').fetchall()}
        if seen - known:
            drift.append(f"`{source_id}`: unmapped `{spec['from']}` values for `{name}`: {sorted(seen - known)}")

    x0, y0, x1, y1 = config.countries()[config.sources()[source_id]["country"]]["bbox"]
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
    allowed_out = 1 - config.sources()[source_id].get("min_in_bbox", 0.99)
    if bad_xy > allowed_out * n:
        drift.append(f"`{source_id}`: {bad_xy} silver rows have coordinates outside the country's bounding box")


def main() -> int:
    errors: list[str] = []
    drift: list[str] = []
    for source_id in sorted(config.sources()):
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
        lines += ["", "Fix by editing `catalog/mappings/<source>.yaml` (see docs/SPEC.md section 6), then re-run the sync workflow."]
        report.write_text("\n".join(lines) + "\n")
    print(f"checks: errors={len(errors)} drift={len(drift)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
