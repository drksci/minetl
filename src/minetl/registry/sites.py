"""The registry of one register that comes in two distributions: one record per site, every value with its source.

Input is the statement tables of the sources (`sources/statements.py`). Output:

* `sites`: one row per occurrence number. For each single-valued attribute the value that outranks the others
  (the source with the lowest catalogue `priority`, then the higher confidence, then the statement id), with the
  source, confidence and statement it came from. The ranking exists only here, in the view; the statements are
  untouched.
* `conflicts`: every (site, attribute) whose statements disagree, with all the values and their statements.
* `aliases`: every other name a site is known by, and every retired registry id with the id that replaced it.

The registry id of a site is minted from its anchor record (`core.keys.site_id`): the service's record when the site is
in the service, else the database's. A site that moves from one anchor to the other gets a new id, and the old one
stays as a retired alias, so a reader holding the old id is never left without an answer (`checks/harmonise.py`).
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, cast

import pyarrow as pa

from minetl.core.arrow import distinct_strings, strings, strings_or_none, where_equal, where_in
from minetl.core.keys import site_id

# attribute -> how to read a statement's value: the column that carries it
SCALAR_ATTRIBUTES: dict[str, str] = {
    "name": "v_text",
    "status": "v_term_code",
    "status_raw": "v_text",
    "position": "position",
    "size_class": "v_term_code",
    "exploration_status": "v_term_code",
    "primary_commodity_code": "v_term_code",
    "record_updated": "v_start",
    "depth_m": "v_num",
    "length_m": "v_num",
    "width_m": "v_num",
    "description": "v_text",
    "locality": "v_text",
    "work_extent": "v_text",
}
POSITION_TOLERANCE_M = 10.0  # two positions closer than this agree (the mapping measured agreement "within 10 m")
_M_PER_DEGREE = 111_320.0

SITE_SCHEMA_ID = "au_qld_minocc_registry/1"


@dataclass(frozen=True)
class RegisterSource:
    """One distribution of the register: where its sites are listed, and how it ranks."""

    source_id: str
    table: str  # the table whose rows are the register's sites ("data", "Location")
    priority: int  # lower outranks (the catalogue's `priority`)
    label: str  # "service" or "database": the column `in_<label>`


@dataclass
class Registry:
    sites: pa.Table
    conflicts: pa.Table
    aliases: pa.Table
    summary: dict[str, Any] = field(default_factory=lambda: {})
    retired_unaliased: list[str] = field(default_factory=lambda: [])


CONFLICT_SCHEMA = pa.schema(
    [
        ("site_id", pa.string()),
        ("site_key", pa.string()),
        ("attribute", pa.string()),
        ("n_values", pa.int32()),
        ("values", pa.list_(pa.string())),
        ("sources", pa.list_(pa.string())),
        ("statement_ids", pa.list_(pa.string())),
        ("cross_source", pa.bool_()),  # the values come from more than one source
    ]
)
ALIAS_SCHEMA = pa.schema(
    [
        ("alias_id", pa.string()),
        ("site_id", pa.string()),
        ("alias_kind", pa.string()),  # native | future | retired
        ("source_id", pa.string()),
        ("reason", pa.string()),
    ]
)


def _norm(attribute: str, st: dict[str, Any]) -> str | None:
    """The value of a statement in a form two sources can be compared in; None when it carries none."""
    how = SCALAR_ATTRIBUTES[attribute]
    if how == "position":
        if st["v_lat"] is None or st["v_lon"] is None:
            return None
        return f"{st['v_lat']:.6f}/{st['v_lon']:.6f}"
    value = st[how]
    if value is None:
        return None
    if how == "v_num":
        return f"{float(value):.6g}"
    if how == "v_text":
        return " ".join(str(value).casefold().split())
    return str(value)


def _metres_apart(a: dict[str, Any], b: dict[str, Any]) -> float:
    dlat = (a["v_lat"] - b["v_lat"]) * _M_PER_DEGREE
    dlon = (a["v_lon"] - b["v_lon"]) * _M_PER_DEGREE * math.cos(math.radians((a["v_lat"] + b["v_lat"]) / 2))
    return math.hypot(dlat, dlon)


def _distinct(attribute: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One representative statement per value that really differs: positions within the tolerance are one value."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for s in candidates:
        if SCALAR_ATTRIBUTES[attribute] == "position":
            if all(_metres_apart(s, o) > POSITION_TOLERANCE_M for o in out):
                out.append(s)
            continue
        key = cast("str", _norm(attribute, s))
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _display(attribute: str, st: dict[str, Any]) -> str:
    how = SCALAR_ATTRIBUTES[attribute]
    if how == "position":
        return f"{st['v_lat']:.6f}, {st['v_lon']:.6f}"
    return str(st[how])


def _site_columns() -> list[tuple[str, pa.DataType]]:
    cols: list[tuple[str, pa.DataType]] = [
        ("site_id", pa.string()),
        ("site_key", pa.string()),
        ("anchor_uid", pa.string()),
        ("in_service", pa.bool_()),
        ("in_database", pa.bool_()),
        ("sources", pa.list_(pa.string())),
    ]
    for attribute, how in SCALAR_ATTRIBUTES.items():
        if how == "position":
            cols += [("lon", pa.float64()), ("lat", pa.float64()), ("coord_accuracy_m", pa.float64())]
        elif how == "v_num":
            cols.append((attribute, pa.float64()))
            cols.append((f"{attribute}_qualifier", pa.string()))
        else:
            cols.append((attribute, pa.string()))
        cols += [
            (f"{attribute}__source_id", pa.string()),
            (f"{attribute}__origin", pa.string()),
            (f"{attribute}__confidence", pa.float64()),
            (f"{attribute}__statement_id", pa.string()),
            (f"{attribute}__n_values", pa.int32()),
        ]
    cols += [
        ("commodity_codes", pa.list_(pa.string())),
        ("n_conflicts", pa.int32()),
        ("conflict_attributes", pa.list_(pa.string())),
        ("n_statements", pa.int32()),
        ("n_documents", pa.int32()),
        ("n_narratives", pa.int32()),
    ]
    return cols


SITE_SCHEMA = pa.schema(_site_columns())


def build_registry(
    statements: pa.Table,
    register: list[RegisterSource],
    *,
    previous_sites: pa.Table | None = None,
    previous_aliases: pa.Table | None = None,
) -> Registry:
    """Merge the statements of the register's distributions into the registry. Pure; the same input, the same output."""
    by_priority = sorted(register, key=lambda r: (r.priority, r.source_id))
    rank = {r.source_id: i for i, r in enumerate(by_priority)}

    # which sites each distribution lists
    listed: dict[str, set[str]] = {r.source_id: set() for r in register}
    for r in register:
        mine = where_equal(where_equal(statements, "source_id", r.source_id), "source_table", r.table)
        listed[r.source_id] = set(distinct_strings(mine, "site_key"))
    all_keys = sorted(set().union(*listed.values()), key=lambda k: (len(k), k))

    # anchor, id
    anchor: dict[str, str] = {}
    for key in all_keys:
        first = next(r for r in by_priority if key in listed[r.source_id])
        anchor[key] = f"{first.source_id}:{key}"
    ids = {key: site_id(uid) for key, uid in anchor.items()}

    # statements of the single-valued attributes, grouped by site
    scalar = where_in(statements, "attribute", list(SCALAR_ATTRIBUTES))
    by_site: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for st in scalar.to_pylist():
        by_site[st["site_key"]][st["attribute"]].append(st)

    commodities: dict[str, set[str]] = defaultdict(set)
    commodity = where_equal(statements, "attribute", "commodity")
    for key, code in zip(
        strings_or_none(commodity, "site_key"), strings_or_none(commodity, "v_term_code"), strict=True
    ):
        if key is not None and code is not None:
            commodities[key].add(code)
    counts: dict[str, Counter[str]] = {"all": Counter(), "narratives": Counter()}
    counts["all"].update(strings(statements, "site_key"))
    docs = where_equal(statements, "attribute", "site_document")
    cited = {
        (k, r)
        for k, r in zip(strings_or_none(docs, "site_key"), strings_or_none(docs, "v_ref_key"), strict=True)
        if k is not None
    }
    narr = where_equal(statements, "attribute", "narrative")
    counts["narratives"].update(strings(narr, "site_key"))

    rows: dict[str, list[Any]] = {name: [] for name in SITE_SCHEMA.names}
    conflict_rows: list[dict[str, Any]] = []
    doc_per_site: Counter[str] = Counter(k for k, _ in cited)
    for key in all_keys:
        rows["site_id"].append(ids[key])
        rows["site_key"].append(key)
        rows["anchor_uid"].append(anchor[key])
        rows["in_service"].append(any(key in listed[r.source_id] for r in register if r.label == "service"))
        rows["in_database"].append(any(key in listed[r.source_id] for r in register if r.label == "database"))
        rows["sources"].append([r.source_id for r in by_priority if key in listed[r.source_id]])
        conflicted: list[str] = []
        for attribute, how in SCALAR_ATTRIBUTES.items():
            candidates = [s for s in by_site[key].get(attribute, []) if _norm(attribute, s) is not None]
            candidates.sort(key=lambda s: (rank.get(s["source_id"], 99), -s["confidence"], s["statement_id"]))
            best = candidates[0] if candidates else None
            if how == "position":
                rows["lon"].append(best["v_lon"] if best else None)
                rows["lat"].append(best["v_lat"] if best else None)
                rows["coord_accuracy_m"].append(best["v_accuracy_m"] if best else None)
            elif how == "v_num":
                rows[attribute].append(best["v_num"] if best else None)
                rows[f"{attribute}_qualifier"].append(best["v_qualifier"] if best else None)
            else:
                rows[attribute].append(best[how] if best else None)
            rows[f"{attribute}__source_id"].append(best["source_id"] if best else None)
            rows[f"{attribute}__origin"].append(best["origin"] if best else None)
            rows[f"{attribute}__confidence"].append(best["confidence"] if best else None)
            rows[f"{attribute}__statement_id"].append(best["statement_id"] if best else None)
            rows[f"{attribute}__n_values"].append(len(candidates))
            distinct = _distinct(attribute, candidates)
            if len(distinct) > 1:
                conflicted.append(attribute)
                conflict_rows.append(
                    {
                        "site_id": ids[key],
                        "site_key": key,
                        "attribute": attribute,
                        "n_values": len(distinct),
                        "values": [_display(attribute, s) for s in distinct],
                        "sources": sorted({s["source_id"] for s in candidates}),
                        "statement_ids": [s["statement_id"] for s in candidates],
                        "cross_source": len({s["source_id"] for s in candidates}) > 1,
                    }
                )
        rows["commodity_codes"].append(sorted(commodities.get(key, ())))
        rows["n_conflicts"].append(len(conflicted))
        rows["conflict_attributes"].append(conflicted)
        rows["n_statements"].append(counts["all"][key])
        rows["n_documents"].append(doc_per_site[key])
        rows["n_narratives"].append(counts["narratives"][key])

    sites = pa.Table.from_pydict(rows, schema=SITE_SCHEMA)
    conflicts = pa.Table.from_pylist(conflict_rows, schema=CONFLICT_SCHEMA)
    aliases, retired_unaliased = _aliases(ids, anchor, listed, register, previous_sites, previous_aliases)
    summary: dict[str, Any] = {
        "sites": len(all_keys),
        "in_both": sum(1 for k in all_keys if all(k in v for v in listed.values())),
        "only_in": {
            r.source_id: sum(
                1
                for k in all_keys
                if k in listed[r.source_id] and not any(k in listed[o.source_id] for o in register if o is not r)
            )
            for r in register
        },
        "conflicts": len(conflict_rows),
        "cross_source_conflicts": sum(1 for c in conflict_rows if c["cross_source"]),
        "conflicts_by_attribute": dict(sorted(Counter(c["attribute"] for c in conflict_rows).items())),
    }
    return Registry(sites, conflicts, aliases, summary, retired_unaliased)


def _aliases(
    ids: dict[str, str],
    anchor: dict[str, str],
    listed: dict[str, set[str]],
    register: list[RegisterSource],
    previous_sites: pa.Table | None,
    previous_aliases: pa.Table | None,
) -> tuple[pa.Table, list[str]]:
    rows: list[dict[str, str | None]] = []
    for key, sid in ids.items():
        for r in register:
            uid = f"{r.source_id}:{key}"
            if key in listed[r.source_id]:
                if uid != anchor[key]:
                    rows.append(
                        {
                            "alias_id": uid,
                            "site_id": sid,
                            "alias_kind": "native",
                            "source_id": r.source_id,
                            "reason": "the site's record in this distribution",
                        }
                    )
            elif r.priority < min(x.priority for x in register if key in listed[x.source_id]):
                # an outranking distribution that does not list the site yet: if it ever does, the anchor moves
                rows.append(
                    {
                        "alias_id": uid,
                        "site_id": sid,
                        "alias_kind": "future",
                        "source_id": r.source_id,
                        "reason": "the record the site would have if this distribution listed it",
                    }
                )
    current = set(ids.values())
    unaliased: list[str] = []
    if previous_aliases is not None:  # redirects outlive the edition that made them
        for a in previous_aliases.to_pylist():
            if a["alias_kind"] == "retired" and a["alias_id"] not in current:
                target = a["site_id"]
                rows.append({**a, "site_id": target})
    if previous_sites is not None:
        prev_key = dict(zip(previous_sites["site_id"].to_pylist(), previous_sites["site_key"].to_pylist(), strict=True))
        for old, key in sorted(prev_key.items()):
            if old in current:
                continue
            if key in ids:
                rows.append(
                    {
                        "alias_id": old,
                        "site_id": ids[key],
                        "alias_kind": "retired",
                        "source_id": None,
                        "reason": "the site's anchor record changed",
                    }
                )
            else:
                unaliased.append(str(old))
    seen: set[tuple[str, str]] = set()
    unique = []
    for r in rows:
        k = (str(r["alias_id"]), str(r["alias_kind"]))
        if k not in seen:
            seen.add(k)
            unique.append(r)
    unique.sort(key=lambda r: (str(r["alias_kind"]), str(r["alias_id"])))
    # a retired id that points at an id that was itself retired is repointed to the live one
    live = {r["alias_id"]: r["site_id"] for r in unique if r["alias_kind"] == "retired"}
    for r in unique:
        while r["alias_kind"] == "retired" and r["site_id"] in live and r["site_id"] not in current:
            r["site_id"] = live[r["site_id"]]
    return pa.Table.from_pylist(unique, schema=ALIAS_SCHEMA), unaliased
