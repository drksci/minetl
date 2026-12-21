"""`rule:union`: the rows of several bound tables with the same columns, one table (a stack, not a join)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

import pyarrow as pa

from minetl.core.errors import FacetFailedError
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext


@executor("rule", "union", uses=lambda p: cast("list[str]", p["tables"]))
def union(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    names = cast("list[str]", ctx.params["tables"])
    first = inputs[names[0]]
    parts: list[pa.Table] = []
    for n in names:
        t = inputs[n]
        if set(t.column_names) - {
            "facet",
            "facet_version",
            "inputs_id",
            "origin",
            "executor",
            "model",
            "adapter",
        } != set(first.column_names) - {
            "facet",
            "facet_version",
            "inputs_id",
            "origin",
            "executor",
            "model",
            "adapter",
        }:
            raise FacetFailedError(f"union: {n} has different columns from {names[0]}")
        parts.append(
            t.drop(
                [
                    c
                    for c in ("facet", "facet_version", "inputs_id", "origin", "executor", "model", "adapter")
                    if c in t.column_names
                ]
            )
        )
    base = parts[0].column_names
    return pa.concat_tables([p.select(base) for p in parts])
