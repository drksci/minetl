"""`rule:site_profile`: what a site's harmonised statements, taken together, say about it, one row a site.

Each output column is a small rule over the statements of the sources the facet lists (and, for a yes/no column, over
the keys of any source table). The rules are `catalog/ontology/derivations.yaml` made executable: a list column is the
sorted distinct values; a year column the earliest or latest year; a flag is true or unknown, never false (a source that
does not mention a site has not said there was none). Where a column is a term of a vocabulary, its realm (or other
field) comes from the vocabulary file. A site with nothing to say has no row. Generic: the facet file names the
attributes; no source or attribute is known here.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc  # pyright: ignore[reportMissingTypeStubs]
import yaml

from minetl.facets.executors import executor
from minetl.facets.linkrows import int_text
from minetl.facets.ports import RunContext

CONFIDENCE = "confidence"


def _bindings(p: Mapping[str, Any]) -> list[str]:
    cols = cast("list[dict[str, Any]]", p["columns"])
    return [
        str(p["sites"]),
        str(p["members"]),
        *cast("list[str]", p["statements"]),
        *(str(c["keys"]) for c in cols if "keys" in c),
    ]


def _year(value: object) -> int | None:
    text = str(value or "")[:4]
    return int(text) if text.isdigit() else None


def _vocabulary(ctx: RunContext, name: str) -> dict[str, dict[str, Any]]:
    path = ctx.catalog_dir / "ontology" / f"{name}.yaml"
    data = cast("dict[str, Any]", yaml.safe_load(path.read_text()) or {})
    return cast("dict[str, dict[str, Any]]", data.get("terms") or {})


def _rows(tables: list[pa.Table], column: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The statements a column rests on, as dicts."""
    attributes = pa.array(cast("list[str]", column["attributes"]))
    out: list[dict[str, Any]] = []
    for table in tables:
        keep = pc.is_in(table["attribute"], value_set=attributes)  # pyright: ignore[reportUnknownMemberType]
        for field, allowed in cast("dict[str, list[str]]", column.get("where") or {}).items():
            keep = pc.and_(keep, pc.is_in(table[field], value_set=pa.array(allowed)))  # pyright: ignore[reportUnknownMemberType]
        out += table.filter(keep).to_pylist()
    return out


def _value(row: Mapping[str, Any], take: str) -> object:
    if take == "of_term_code":  # `working_type:OPEN_CUT` -> OPEN_CUT
        return str(row["of_term"]).split(":", 1)[1] if row.get("of_term") else None
    return row.get(take)


@executor("rule", "site_profile", uses=_bindings)
def site_profile(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    sites = inputs[str(p["sites"])]
    names: dict[str, str | None] = dict(
        zip(map(str, sites["site_id"].to_pylist()), sites["name"].to_pylist(), strict=True)
    )
    # every record of every site, by (namespace, key): a statement names its record, the registry says whose it is
    members = inputs[str(p["members"])]
    by_key: dict[tuple[str, str], list[str]] = {}
    for sid, ns, key in zip(
        members["site_id"].to_pylist(), members["namespace"].to_pylist(), members["key"].to_pylist(), strict=True
    ):
        k = int_text(key)
        if k and str(sid) in names:
            held = by_key.setdefault((str(ns), k), [])
            if str(sid) not in held:
                held.append(str(sid))
    statements = [inputs[n] for n in cast("list[str]", p["statements"])]
    result: dict[str, dict[str, Any]] = {}
    columns = cast("list[dict[str, Any]]", p["columns"])

    def put(site: str, name: str, value: Any) -> None:
        result.setdefault(site, {})[name] = value

    for column in columns:
        name = str(column["name"])
        agg = str(column["agg"])
        if "keys" in column:  # a flag from the presence of a site's key in a source table of that key's namespace
            table = inputs[str(column["keys"])]
            namespace = str(column["namespace"])
            for key in {int_text(k) for k in table[str(column["key_column"])].to_pylist()} - {None}:
                for sid in by_key.get((namespace, cast("str", key)), []):
                    put(sid, name, True)
            continue
        collected: dict[tuple[str, str], list[tuple[object, float, str]]] = {}
        required = column.get("term_code")
        for row in _rows(statements, column):
            if required and row.get("v_term_code") != required:
                continue
            value = _value(row, str(column.get("take", "v_text")))
            key = int_text(row.get("site_key"))
            if value is None or not key:
                continue
            collected.setdefault((str(row.get("site_namespace")), key), []).append(
                (value, float(row.get(CONFIDENCE) or 0.0), str(row.get("origin") or ""))
            )
        lookup = column.get("lookup")
        terms = _vocabulary(ctx, str(lookup["vocabulary"])) if lookup else {}
        for key, found in collected.items():
            for sid in by_key.get(key, []):
                values = [v for v, _, _ in found]
                if agg == "list":
                    shown = sorted(
                        {str(v) for v in values if not (column.get("except_name") and str(v) == names.get(sid))}
                    )
                    if lookup:
                        shown = sorted(
                            {
                                str(terms[v][lookup["field"]])
                                for v in shown
                                if v in terms and lookup["field"] in terms[v]
                            }
                        )
                    if shown:
                        put(sid, name, shown)
                elif agg in ("min_year", "max_year"):
                    years = [y for v in values if (y := _year(v)) is not None]
                    if years:
                        put(sid, name, min(years) if agg == "min_year" else max(years))
                elif agg == "positive" and any(isinstance(v, int | float) and v > 0 for v in values):
                    put(sid, name, True)  # an amount above zero; otherwise unknown
                if column.get("provenance") and name in result.get(sid, {}):
                    put(sid, f"{name}__origin", sorted({o for _, _, o in found})[0])
                    put(sid, f"{name}__confidence", max(c for _, c, _ in found))
    ordered = sorted(result)
    cols: dict[str, list[Any]] = {"site_id": ordered}
    for column in columns:
        names_out = [str(column["name"])]
        if column.get("provenance"):
            names_out += [f"{column['name']}__origin", f"{column['name']}__confidence"]
        for c in names_out:
            cols[c] = [result[s].get(c) for s in ordered]
    return pa.Table.from_pydict(cols)
