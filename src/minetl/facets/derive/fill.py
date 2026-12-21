"""`rule:fill_rates`: how much of each column is filled, overall and by group (VF1, D125).

Generic over any bound table. A value is unfilled when it is null, an empty string or an empty list. The rate of a
`derived` table is how much a rule added; compare it with the same column of the table it enriches.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.facets.executors import executor
from minetl.facets.ports import RunContext

_SKIP = frozenset({"facet", "facet_version", "inputs_id", "origin", "executor", "model", "adapter"})


def _filled(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str | list):
        return len(cast("str | list[object]", value)) > 0
    return True


@executor("rule", "fill_rates", uses=lambda p: [str(t["binding"]) for t in cast("list[dict[str, Any]]", p["tables"])])
def fill_rates(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    out: dict[str, list[Any]] = {k: [] for k in ("table", "column", "group", "rows", "filled", "rate")}
    for spec in cast("list[dict[str, Any]]", ctx.params["tables"]):
        name = str(spec["binding"])
        table = inputs[name]
        group_col = spec.get("group_by")
        groups = cast("list[Any]", table[str(group_col)].to_pylist()) if group_col else [None] * table.num_rows
        for column in table.column_names:
            if column in _SKIP or column == group_col:
                continue
            counts: dict[str | None, list[int]] = {}
            for g, v in zip(groups, table[column].to_pylist(), strict=True):
                for key in {None, None if g is None else str(g)}:
                    c = counts.setdefault(key, [0, 0])
                    c[0] += 1
                    c[1] += _filled(v)
            for g, (n, f) in sorted(counts.items(), key=lambda kv: (kv[0] is not None, str(kv[0]))):
                for c, v in zip(out, (name, column, g, n, f, round(f / n, 4) if n else None), strict=True):
                    out[c].append(v)
    types = {"rows": pa.int64(), "filled": pa.int64(), "rate": pa.float64()}
    return pa.Table.from_pydict({c: pa.array(v, type=types.get(c, pa.string())) for c, v in out.items()})
