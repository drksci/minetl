"""`rule:project`: a harmonised table from a source table, by a column map declared in the facet file.

For a gazetteer, a list of records, any table whose meaning is a rename, a value map and a constant: `columns` maps each
output column to a source column, `value_maps` translates coded values (the publisher's `POPL` to `town`), `constants`
fills a column with one value. Rows whose `drop_when` column holds one of the listed values are left out. Nothing is
computed from the data; this is the place a new source's mapping is configuration and not code.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext


@executor("rule", "project", uses=lambda p: [str(p["records"])])
def project(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    table = inputs[str(p["records"])]
    columns = cast("dict[str, str]", p.get("columns") or {})
    value_maps = cast("dict[str, dict[str, str]]", p.get("value_maps") or {})
    constants = cast("dict[str, Any]", p.get("constants") or {})
    drop = cast("dict[str, list[str]]", p.get("drop_when") or {})
    n = table.num_rows
    keep = [True] * n
    for col, values in drop.items():
        for i, v in enumerate(table[col].to_pylist()):
            if v in values:
                keep[i] = False
    out: dict[str, list[Any]] = {}
    for name, source in columns.items():
        values = cast("list[Any]", table[source].to_pylist())
        mapping = value_maps.get(name)
        out[name] = [(mapping.get(v, v) if mapping else v) for v in values]
    for name, const in constants.items():
        out[name] = [const] * n
    types = cast("dict[str, str]", p.get("types") or {})
    arrays = {
        c: _array([v for v, k in zip(vals, keep, strict=True) if k], types.get(c, "string")) for c, vals in out.items()
    }
    return pa.Table.from_pydict(arrays)


def _array(values: list[Any], kind: str) -> pa.Array[Any]:
    """Text for `string` whatever the publisher typed (a number, a timestamp); numbers stay numbers otherwise."""
    if kind == "string":
        return pa.array([None if v is None else str(v) for v in values], type=pa.string())
    return pa.array(values, type=_TYPE[kind])


_TYPE = {"string": pa.string(), "float": pa.float64(), "int": pa.int64()}
