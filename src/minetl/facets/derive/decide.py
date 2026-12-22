"""`rule:decide`: a cited rules file applied to facts about each site (no model, D134).

The rules are data: a catalogue file (bound as a `catalogue:` input, so an edited rule reruns the facet) lists ordered
rules, each with an id, the citation it rests on, a `when` over facts, a `sentence` and what it contributes:

    rules:
      - id: protected_area
        cite: "Fossicking Act 1994 (Qld) s 9"
        when: {protected_classes: {any_in: [national_park]}}
        sentence: "Inside {protected_names}: the Act does not apply."
        set: {access_class: prohibited}      # the first rule to set a key decides it
        add: {methods: [detector]}           # every fired rule's items are collected, in rule order, once each
    summaries: {prohibited: "one sentence with {facts}"}   # keyed by a decided value

The facts come from the facet's inputs, declared in its params (`facts:`), one value per site:

    {name: protected_classes, binding: land, column: class, where: {layer: protected_area}, agg: list}
    {name: slope, binding: terrain, column: slope_max_deg, agg: first}
    {name: order, binding: streams, column: stream_order, key: objectid, via: {binding: near, column: feature_id}}
    {name: as_of, binding: land, column: retrieved, agg: min, scope: all}     # one value for every site

`agg` is `list` (distinct, in order), `first`, `min`, `max`, `count` or `exists`; `where` keeps rows whose column is
the value or in the list; `via` looks the value up in the bound table by the id another table names for the site.
Conditions on a rule: `equals`, `in`, `any_in`, `not_any_in`, `exists`, `lt`, `lte`, `gt`, `gte`, `regex` (case
insensitive, on a text or any item of a list). A fact that is absent fails every condition except `exists: false`.

`columns:` maps each output column to what fills it: `{decision: key, default: x}`; `{fired: id | sentence | cite |
advice, having: key}` (a list, from the fired rules that have `key`); `{add: key}` (a list); `{summary: key}` (the
`summaries` text of the decided value, facts filled in); `{fact: name}`; `{rules_version: true}`; `{constant: x}`.
`site_id` is always the subject's. A fact's `column` may be a list of columns (their values are pooled).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa
import yaml

from minetl.core.errors import FacetFailedError
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

Fact = object  # None, a scalar or a list of scalars


def _matches(row: Mapping[str, Any], where: Mapping[str, Any]) -> bool:
    for col, want in where.items():
        allowed = cast("list[Any]", want if isinstance(want, list) else [want])
        if row.get(col) not in allowed:
            return False
    return True


def _aggregate(values: list[Any], agg: str) -> Fact:
    present = [v for v in values if v is not None]
    if agg == "count":
        return len(present)
    if agg == "exists":
        return bool(present)
    if not present:
        return None
    if agg == "list":
        return list(dict.fromkeys(present))
    if agg == "first":
        return present[0]
    if agg == "min":
        return min(present)
    if agg == "max":
        return max(present)
    raise FacetFailedError(f"decide: unknown agg {agg!r}")


def _facts(ctx: RunContext, inputs: Mapping[str, pa.Table], site_ids: list[str]) -> dict[str, dict[str, Fact]]:
    facts: dict[str, dict[str, Fact]] = {sid: {} for sid in site_ids}
    for spec in cast("list[Mapping[str, Any]]", ctx.params["facts"]):
        name = str(spec["name"])
        columns = cast("list[str]", spec["column"] if isinstance(spec["column"], list) else [spec["column"]])
        column = columns[0]
        rows = inputs[str(spec["binding"])].to_pylist()
        where = cast("Mapping[str, Any]", spec.get("where") or {})
        agg = str(spec.get("agg", "first"))
        via = cast("Mapping[str, Any] | None", spec.get("via"))
        if via is not None:  # the bound table is looked up by the id another table gives each site
            lookup = {str(r[str(spec["key"])]): r[column] for r in rows if _matches(r, where)}
            names = inputs[str(via["binding"])].to_pylist()
            by_site: dict[str, list[Any]] = defaultdict(list)
            for r in names:
                by_site[str(r["site_id"])].append(lookup.get(str(r[str(via["column"])])))
        else:
            by_site = defaultdict(list)
            key = str(spec.get("key", "site_id"))
            for r in rows:
                if _matches(r, where):
                    for c in columns:
                        value = r.get(c)
                        by_site[str(r[key])].extend(cast("list[Any]", value) if isinstance(value, list) else [value])
        if spec.get("scope") == "all":
            every = _aggregate([v for vs in by_site.values() for v in vs], agg)
            for sid in site_ids:
                facts[sid][name] = every
            continue
        for sid in site_ids:
            facts[sid][name] = _aggregate(by_site.get(sid, []), agg)
    return facts


def _holds(value: Fact, conditions: Mapping[str, Any]) -> bool:
    items: list[Any] = (
        [] if value is None or value is False else (cast("list[Any]", value) if isinstance(value, list) else [value])
    )
    for op, operand in conditions.items():
        if op == "exists":
            if bool(items) != bool(operand):
                return False
        elif not items or not _test(op, operand, items):
            return False
    return True


def _test(op: str, operand: Any, items: list[Any]) -> bool:
    if op == "equals":
        return any(str(i) == str(operand) for i in items)
    if op == "in":
        return any(str(i) in {str(o) for o in operand} for i in items)
    if op == "any_in":
        return any(str(i) in {str(o) for o in operand} for i in items)
    if op == "not_any_in":
        return not any(str(i) in {str(o) for o in operand} for i in items)
    if op == "regex":
        return any(re.search(str(operand), str(i), re.I) for i in items)
    number = items[0]
    if op == "lt":
        return number < operand
    if op == "lte":
        return number <= operand
    if op == "gt":
        return number > operand
    if op == "gte":
        return number >= operand
    raise FacetFailedError(f"decide: unknown condition {op!r}")


class _Filled(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return ""


def _fill(text: str, facts: Mapping[str, Fact]) -> str:
    shown = _Filled(
        {
            k: ", ".join(map(str, cast("list[Any]", v))) if isinstance(v, list) else ("" if v is None else v)
            for k, v in facts.items()
        }
    )
    return text.format_map(shown)


@executor(
    "rule",
    "decide",
    uses=lambda p: [
        "sites",
        str(p["rules"]),
        *{str(f["binding"]) for f in p["facts"]},
        *{str(f["via"]["binding"]) for f in p["facts"] if f.get("via")},
    ],
)
def decide(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    catalogue = inputs[str(p["rules"])]
    files = dict(
        zip(
            cast("list[str]", catalogue["file"].to_pylist()),
            cast("list[str]", catalogue["text"].to_pylist()),
            strict=True,
        )
    )
    if p["file"] not in files:
        raise FacetFailedError(f"decide: no rules file {p['file']!r} in the catalogue binding")
    doc = cast("dict[str, Any]", yaml.safe_load(files[p["file"]]))
    rules = cast("list[dict[str, Any]]", doc["rules"])
    summaries = cast("dict[str, str]", doc.get("summaries") or {})
    site_ids = [str(s) for s in inputs["sites"]["site_id"].to_pylist()]
    facts = _facts(ctx, inputs, site_ids)
    spec = cast("dict[str, Mapping[str, Any]]", p["columns"])
    out: dict[str, list[Any]] = {"site_id": site_ids, **{c: [] for c in spec}}
    for sid in site_ids:
        f = facts[sid]
        fired = [
            r
            for r in rules
            if all(_holds(f.get(k), cond) for k, cond in cast("Mapping[str, Any]", r.get("when") or {}).items())
        ]
        decided: dict[str, Any] = {}
        added: dict[str, list[Any]] = defaultdict(list)
        for r in fired:
            for k, v in cast("Mapping[str, Any]", r.get("set") or {}).items():
                decided.setdefault(k, v)
            for k, items in cast("Mapping[str, list[Any]]", r.get("add") or {}).items():
                added[k] += [i for i in items if i not in added[k]]
        for column, how in spec.items():
            if "decision" in how:
                value: Any = decided.get(str(how["decision"]), how.get("default"))
            elif "fired" in how:
                field, having = str(how["fired"]), how.get("having")
                value = [
                    (_fill(r[field], f) if field in ("sentence", "advice") else r.get(field))
                    for r in fired
                    if having is None or having in r
                ]
            elif "add" in how:
                value = list(added.get(str(how["add"]), []))
            elif "summary" in how:
                key = decided.get(str(how["summary"]), how.get("default"))
                value = _fill(summaries[str(key)], f) if key in summaries else None
            elif "fact" in how:
                value = f.get(str(how["fact"]))
            elif "rules_version" in how:
                value = f"{doc['id']}@{doc['version']}"
            else:
                value = how["constant"]
            out[column].append(value)
    types = cast(
        "dict[str, pa.DataType]", {c: pa.list_(pa.string()) for c, h in spec.items() if "fired" in h or "add" in h}
    )
    return pa.Table.from_pydict({c: pa.array(v, type=types.get(c, pa.string())) for c, v in out.items()})
