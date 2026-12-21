"""Checks (SPEC-MODEL 6.8, rules.yaml `checks:`), run after every table of a product is mapped, and corrections (6.10).

A check never deletes a statement and never changes another: a failing statement's `rank`, `confidence`, `reason` and
`checks_failed` change as its `on_fail` says. Report-only checks (totals_reconcile_v1, subset_union_v1,
repeated_column_v1, commodity_in_vocabulary_v1) return measured figures for the completeness report.

Statements are handled as lists of dicts (the rows of `statements.STATEMENT`); callers convert from and to Arrow.
"""

from __future__ import annotations

import collections
import datetime as dt
import math
import pathlib

import yaml

from .. import config
from . import statements as S

CORRECTIONS = config.CATALOG / "pins" / "corrections.yaml"


def _fail(st: dict, check: str, on_fail: dict) -> None:
    if check in (st.get("checks_failed") or []):
        return
    st["checks_failed"] = list(st.get("checks_failed") or []) + [check]
    st["rank"] = on_fail.get("rank", st["rank"])
    st["reason"] = on_fail.get("reason", f"check:{check}")
    st["confidence"] = float(st["confidence"]) * float(on_fail.get("confidence_factor", 1.0))


def _q(st: dict) -> float | None:
    v = st.get("q_si") if st.get("q_si") is not None else st.get("q_value")
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)


# ------------------------------------------------------------------------------------------------ demoting checks


def depth_consistency_v1(statements: list[dict], on_fail: dict, same_publisher: dict[str, str] | None = None) -> dict:
    """rules.yaml depth_consistency_v1 over site statements of every product given. `same_publisher` maps a product to
    its publisher group: a depth from the same publisher (two releases of one database) does not corroborate."""
    same_publisher = same_publisher or {}
    by_subj: dict[str, dict[str, list[dict]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    for st in statements:
        if (
            st["subject_kind"] == "site"
            and st["attribute"] in ("depth_m", "length_m", "width_m")
            and st["rank"] != "deprecated"
        ):
            by_subj[st["subject_id"]][st["attribute"]].append(st)
    fails = []
    for subj, attrs in by_subj.items():
        dims = [_q(s) for a in ("length_m", "width_m") for s in attrs.get(a, []) if _q(s) is not None]
        other = max(dims) if dims else None
        for st in attrs.get("depth_m", []):
            d = _q(st)
            if d is None:
                continue
            bad = d >= 1500 or (d >= 500 and other is not None and other >= 10 and d > 10 * other)
            if not bad:
                continue
            prod = st["evidence"].split("/", 1)[0]
            pub = same_publisher.get(prod, prod)
            corroborated = any(
                o is not st
                and same_publisher.get(o["evidence"].split("/", 1)[0], o["evidence"].split("/", 1)[0]) != pub
                and _q(o) is not None
                and abs(_q(o) - d) <= 0.25 * d
                for o in attrs["depth_m"]
            )
            if not corroborated:
                fails.append(st)
    for st in fails:
        _fail(st, "depth_consistency_v1", on_fail)
    return {
        "depths": sum(len(a.get("depth_m", [])) for a in by_subj.values()),
        "fails": len(fails),
        "failing_subjects": sorted({s["subject_id"] for s in fails}),
    }


def period_order_v1(
    statements: list[dict], on_fail: dict, release_year: int | None, entities: dict | None = None
) -> dict:
    """An activity period whose end precedes its start, or whose year is after the release year, fails; the activity
    stays and its core period is nulled (the view shows it unknown)."""
    n = 0
    for st in statements:
        if st["subject_kind"] != "activity" or st["attribute"] != "period" or st["value_type"] != "time":
            continue
        a, b = st.get("t_from"), st.get("t_to")
        bad = a is not None and b is not None and b < a
        if release_year is not None:
            bad = bad or any(x is not None and x.year > release_year for x in (a, b))
        if bad:
            _fail(st, "period_order_v1", on_fail)
            n += 1
            ent = (entities or {}).get(st["subject_id"])
            if ent is not None:
                ent.update(t_from=None, t_to=None, t_precision="unknown")
    return {"fails": n}


# ------------------------------------------------------------------------------------------------ report-only checks


def totals_reconcile_v1(statements: list[dict], activities: dict[str, dict], site_of: dict[str, str]) -> dict:
    """Per site and commodity: the SUMMARY_TOTAL amount against the sum of the INTERVAL/UNDATED (and dated) production
    items within 1 %. Never demotes. Units must agree (kg with kg); a different unit is counted as `unit_differs`."""
    totals: dict[tuple, tuple[float, str]] = {}
    sums: dict[tuple, dict[str, float]] = collections.defaultdict(lambda: collections.defaultdict(float))
    for st in statements:
        if (
            st["attribute"] not in ("commodity_amount", "ore_amount")
            or st["subject_kind"] != "activity"
            or st["rank"] == "deprecated"
        ):
            continue
        act = activities.get(st["subject_id"])
        site = site_of.get(st["subject_id"])
        if act is None or site is None or st.get("q_value") is None:
            continue
        com = st["of_term"] if st["attribute"] == "commodity_amount" else "ORE"
        if act.get("period_type") == "SUMMARY_TOTAL":
            if act.get("ore_type") == "ALLUVIAL":
                continue  # alluvial totals are not totals of Production rows (ore in m3)
            totals[(site, com)] = (st["q_value"], st["q_unit"])
        else:
            sums[(site, com)][st["q_unit"]] += st["q_value"]
    out: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"equal": 0, "differ": 0, "no_production": 0, "unit_differs": 0}
    )
    for (site, com), (v, u) in sorted(totals.items()):
        key = com.split(":")[-1]
        s = sums.get((site, com))
        if not s:
            out[key]["no_production"] += 1
        elif u not in s:
            out[key]["unit_differs"] += 1
        elif abs(s[u] - v) <= 0.01 * max(abs(v), 1e-9):
            out[key]["equal"] += 1
        else:
            out[key]["differ"] += 1
    return {k: dict(v) for k, v in sorted(out.items())}


def subset_union_v1(layer12_sites: set[str], subsets: dict[str, set[str]], null_status: set[str]) -> dict:
    union = set().union(*subsets.values()) if subsets else set()
    return {
        "layer_12": len(layer12_sites),
        "union": len(union),
        "layer_12_not_in_subsets": len(layer12_sites - union),
        "null_status_in_12": len(null_status),
        "holds": union == layer12_sites - null_status,
    }


def repeated_column_v1(
    child_rows: list[dict], parent_by_key: dict[str, dict], key_col: str, pairs: dict[str, str]
) -> dict:
    """For each excluded column repeated from a parent column: rows compared and rows equal (values trimmed, numbers as
    numbers). `pairs`: child column -> parent column."""

    def norm(v):
        if v is None:
            return None
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        if isinstance(v, (dt.date, dt.datetime)):
            return v.isoformat()
        return " ".join(str(v).split()).upper() or None

    out = {}
    for c, pc in pairs.items():
        n = eq = 0
        for r in child_rows:
            p = parent_by_key.get(norm(r.get(key_col)))
            if p is None:
                continue
            n += 1
            eq += norm(r.get(c)) == norm(p.get(pc))
        out[c] = {"compared": n, "equal": eq}
    return out


def commodity_in_vocabulary_v1(statements: list[dict]) -> dict:
    n = unm = 0
    for st in statements:
        if st["attribute"] == "commodity" and st["value_type"] == "term":
            n += 1
            unm += st.get("term_match") == "unmapped"
        elif st["attribute"] == "commodity_amount" and st.get("of_term"):
            n += 1
            unm += not st["of_term"].startswith("commodity:")
    return {"statements": n, "not_in_vocabulary": unm}


# ------------------------------------------------------------------------------------------------ corrections


def load_corrections(path: pathlib.Path | None = None) -> list[dict]:
    p = path or CORRECTIONS
    if not p.exists():
        return []
    out = yaml.safe_load(p.read_text()) or []
    for c in out:
        for k in ("id", "subject", "attribute", "value", "reason", "author", "date"):
            if k not in c:
                raise ValueError(f"correction {c.get('id')}: {k} is required")
    return out


def apply_corrections(statements: list[dict], corrections: list[dict], basis_of=None) -> list[dict]:
    """A correction is a `preferred` statement (provenance derived, basis `correction:<id>`); the publisher's competing
    statements become `deprecated` with `reason: correction:<id>`. A null value only deprecates. Returns the new
    statements (already appended)."""
    added = []
    for c in corrections:
        comp = [
            s
            for s in statements
            if (s["subject_id"] == c["subject"] or s["record_id"] == c["subject"])
            and s["attribute"] == c["attribute"]
            and s["rank"] != "deprecated"
        ]
        for s in comp:
            s["rank"], s["reason"] = "deprecated", f"correction:{c['id']}"
        val = c.get("value") or {}
        if not comp or all(v is None for v in val.values()):
            continue
        tmpl = comp[0]
        vt = tmpl["value_type"]
        cols = {k: tmpl.get(k) for k in S.FAMILIES[S.FAMILY_OF[vt]]}
        cols.update(val)
        row = S.make(
            record_id=tmpl["record_id"],
            subject_id=tmpl["subject_id"],
            subject_kind=tmpl["subject_kind"],
            attribute=c["attribute"],
            value=(vt, cols),
            of_term=tmpl["of_term"],
            emit_key=tmpl["emit_key"],
            rank="preferred",
            reason=f"correction:{c['id']}",
            provenance="derived",
            basis=basis_of(c) if basis_of else 0,
            evidence=tmpl["evidence"],
            note=c["reason"],
        )
        statements.append(row)
        added.append(row)
    return added
