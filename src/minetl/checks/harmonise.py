"""Admission checks of the harmonised layer and the registry (PIPELINE 5.2; D77, D148, D163).

They read aggregates and arrays of the tables, never print a row. A `fail` quarantines the harmonised output and keeps
the last good one, as for extraction.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import cast

import pyarrow as pa

from minetl.core.arrow import strings, where_equal
from minetl.core.ids import Kind, Urn, to_urn
from minetl.core.status import Finding, Level

ORIGINS = frozenset({"source", "derived"})
SUBJECT = Urn(kind=Kind.TABLE, id="registry/sites")


@dataclass
class HarmoniseInputs:
    statements: pa.Table
    sites: pa.Table
    conflicts: pa.Table
    aliases: pa.Table
    members: pa.Table  # registry/site_members: which records are one site, and why
    status_codes: frozenset[str]  # the codes of the site_status vocabulary
    listed: frozenset[str]  # every record a source's site tables list, `<source_id>:<namespace>:<key>`
    retired_unaliased: list[str] = field(default_factory=lambda: [])
    drift: dict[str, Counter[str]] = field(default_factory=lambda: {})
    absent_columns: dict[str, list[str]] = field(default_factory=lambda: {})  # source -> mapped columns not in the data
    previous_site_ids: frozenset[str] | None = None


Rule = Callable[[HarmoniseInputs], tuple[Level, str]]


def _status_vocabulary(i: HarmoniseInputs) -> tuple[Level, str]:
    st = where_equal(i.statements, "attribute", "status")
    codes = i.status_codes
    bad = sum(
        1
        for c, v in zip(st["v_term_code"].to_pylist(), st["v_term_vocab"].to_pylist(), strict=True)
        if c not in codes or v != "site_status"
    )
    if bad == 0:
        return Level.PASS, ""
    return Level.FAIL, f"{bad} status values are not terms of site_status"


def _provenance(i: HarmoniseInputs) -> tuple[Level, str]:
    s = i.statements
    problems: list[str] = []
    for col in ("source_id", "source_table", "source_column", "attribute", "basis", "site_key", "statement_id"):
        n = s[col].null_count
        if n:
            problems.append(f"{n} without {col}")
    origin_bad = sum(1 for o in s["origin"].to_pylist() if o not in ORIGINS)
    if origin_bad:
        problems.append(f"{origin_bad} with an unknown origin")
    conf = [c for c in s["confidence"].to_pylist()]
    bad_conf = sum(1 for c in conf if c is None or not 0.0 <= c <= 1.0)
    if bad_conf:
        problems.append(f"{bad_conf} with a confidence outside [0, 1]")
    src = where_equal(s, "origin", "source")
    if src["retrieved_at"].null_count:
        problems.append(f"{src['retrieved_at'].null_count} source values without a retrieval time")
    derived = where_equal(s, "origin", "derived")
    if derived["rule"].null_count or derived["rule_version"].null_count:
        problems.append("a derived value without its rule and version")
    return (Level.FAIL, "; ".join(problems)) if problems else (Level.PASS, "")


def _one_record_per_site(i: HarmoniseInputs) -> tuple[Level, str]:
    keys = list(zip(i.sites["site_namespace"].to_pylist(), i.sites["site_key"].to_pylist(), strict=True))
    ids = i.sites["site_id"].to_pylist()
    dup_keys, dup_ids = len(keys) - len(set(keys)), len(ids) - len(set(ids))
    if dup_keys or dup_ids:
        return Level.FAIL, f"{dup_keys} repeated anchor keys, {dup_ids} repeated site ids"
    return Level.PASS, ""


def _statement_ids_unique(i: HarmoniseInputs) -> tuple[Level, str]:
    ids = i.statements["statement_id"].to_pylist()
    n = len(ids) - len(set(ids))
    return (Level.FAIL, f"{n} repeated statement ids") if n else (Level.PASS, "")


def _disagreements_kept(i: HarmoniseInputs) -> tuple[Level, str]:
    """Every value the view shows and every value a conflict names is a statement in the table: nothing was replaced."""
    have = set(strings(i.statements, "statement_id"))
    shown = {sid for col in i.sites.column_names if col.endswith("__statement_id") for sid in strings(i.sites, col)}
    listed = {sid for ids in i.conflicts["statement_ids"].to_pylist() for sid in cast("list[str]", ids)}
    missing = len((shown | listed) - have)
    too_few = sum(
        1
        for n, ids in zip(
            cast("list[int]", i.conflicts["n_values"].to_pylist()),
            cast("list[list[str]]", i.conflicts["statement_ids"].to_pylist()),
            strict=True,
        )
        if len(ids) < n
    )
    if missing or too_few:
        return (
            Level.FAIL,
            f"{missing} statements named by the view or a conflict are missing; "
            f"{too_few} conflicts name fewer statements than values",
        )
    return Level.PASS, ""


def _no_orphan_statements(i: HarmoniseInputs) -> tuple[Level, str]:
    known = set(i.members["member_uid"].to_pylist())
    n = sum(
        1
        for ns, k in zip(i.statements["site_namespace"].to_pylist(), i.statements["site_key"].to_pylist(), strict=True)
        if f"{ns}:{k}" not in known
    )
    return (Level.WARN, f"{n} statements name a record no source lists") if n else (Level.PASS, "")


BASES = frozenset({"anchor", "key", "same_as", "position_name", "position"})


def _joins_recorded(i: HarmoniseInputs) -> tuple[Level, str]:
    """Every record of a site says why it is there: one anchor per site, a known basis, a position join its distance."""
    rows = i.members.select(["site_id", "basis", "distance_m", "linked_to", "anchor"]).to_pylist()
    anchors = Counter(r["site_id"] for r in rows if r["anchor"])
    problems = [
        f"{sum(1 for n in anchors.values() if n != 1)} sites without exactly one anchor",
        f"{sum(1 for r in rows if r['basis'] not in BASES)} with an unknown basis",
        f"{sum(1 for r in rows if not r['anchor'] and r['linked_to'] is None)} joins that name no record",
        f"{sum(1 for r in rows if str(r['basis']).startswith('position') and r['distance_m'] is None)} position joins "
        "without a distance",
    ]
    missing = len(set(i.sites["site_id"].to_pylist()) - set(anchors))
    problems.append(f"{missing} sites with no anchor record")
    bad = [p for p in problems if not p.startswith("0 ")]
    return (Level.FAIL, "; ".join(bad)) if bad else (Level.PASS, "")


def _register_complete(i: HarmoniseInputs) -> tuple[Level, str]:
    """Every record a source lists is in exactly one site, and every site holds a listed record."""
    held = Counter(
        f"{s}:{u}"
        for s, u in zip(i.members["source_id"].to_pylist(), i.members["member_uid"].to_pylist(), strict=True)
        if s is not None
    )
    missing = i.listed - set(held)
    twice = sum(1 for n in held.values() if n > 1)
    listed_sites = {
        site for site, s in zip(i.members["site_id"].to_pylist(), i.members["source_id"].to_pylist(), strict=True) if s
    }
    empty = len(set(i.sites["site_id"].to_pylist()) - listed_sites)
    if missing or twice or empty:
        return (
            Level.FAIL,
            f"{len(missing)} listed records in no site, {twice} in more than one, {empty} sites with no listed record",
        )
    return Level.PASS, ""


def _retirement_aliased(i: HarmoniseInputs) -> tuple[Level, str]:
    if i.retired_unaliased:
        return Level.FAIL, f"{len(i.retired_unaliased)} site ids left the registry with no alias"
    if i.previous_site_ids is None:
        return Level.PASS, ""
    gone = i.previous_site_ids - set(i.sites["site_id"].to_pylist()) - set(i.aliases["alias_id"].to_pylist())
    return (Level.FAIL, f"{len(gone)} site ids left the registry with no alias") if gone else (Level.PASS, "")


def _unmapped_values(i: HarmoniseInputs) -> tuple[Level, str]:
    total = sum(sum(c.values()) for c in i.drift.values())
    if not total:
        return Level.PASS, ""
    worst = ", ".join(f"{k}: {sum(v.values())}" for k, v in sorted(i.drift.items()))
    return Level.WARN, f"{total} values have no term ({worst})"


def _mapping_columns_present(i: HarmoniseInputs) -> tuple[Level, str]:
    gone = {s: cols for s, cols in i.absent_columns.items() if cols}
    if not gone:
        return Level.PASS, ""
    return Level.FAIL, "; ".join(f"{s}: {', '.join(cols)}" for s, cols in sorted(gone.items()))


def _no_legacy_flag(i: HarmoniseInputs) -> tuple[Level, str]:
    named = [n for t in (i.statements, i.sites) for n in t.column_names if "legacy" in n]
    named += [a for a in set(i.statements["attribute"].to_pylist()) if a and "legacy" in a]
    return (Level.FAIL, f"minetl has no legacy flag, found: {', '.join(named)}") if named else (Level.PASS, "")


def _check(name: str, rule: Rule) -> tuple[Urn, Rule]:
    return Urn(kind=Kind.CHECK, id=f"harmonise/{name}"), rule


HARMONISE_CHECKS: tuple[tuple[Urn, Rule], ...] = (
    _check("status-vocabulary", _status_vocabulary),
    _check("provenance", _provenance),
    _check("one-record-per-site", _one_record_per_site),
    _check("statement-ids-unique", _statement_ids_unique),
    _check("disagreements-kept", _disagreements_kept),
    _check("no-orphan-statements", _no_orphan_statements),
    _check("register-complete", _register_complete),
    _check("joins-recorded", _joins_recorded),
    _check("retirement-aliased", _retirement_aliased),
    _check("unmapped-values", _unmapped_values),
    _check("mapping-columns-present", _mapping_columns_present),
    _check("no-legacy-flag", _no_legacy_flag),
)


def run_harmonise_checks(inputs: HarmoniseInputs) -> list[Finding]:
    out: list[Finding] = []
    for urn, rule in HARMONISE_CHECKS:
        level, message = rule(inputs)
        out.append(Finding(check=urn, subject=SUBJECT, level=level, message=message))
    return out


def source_subject(source_id: str) -> Urn:
    return to_urn(Kind.SOURCE, source_id)
