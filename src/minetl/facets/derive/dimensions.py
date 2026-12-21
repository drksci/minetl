"""`rule:dimensions`: depth, length and width out of a publisher's work-extent text, by `core.measure.parse_dimensions`.

The one parser of the data layer (`dimensions_v1`): the harmonise mapping and this facet call the same function, so a
rule's change is one change. The qualifier (`at_least`, `approx`, `range`, ...) is kept beside each value, a value above
`max_valid` is dropped, and the publisher's own columns are never overwritten (D77, D125).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.core.measure import dimension
from minetl.facets.executors import executor
from minetl.facets.linkrows import int_text
from minetl.facets.ports import RunContext


@executor("rule", "dimensions", uses=["sites", "texts"])
def dimensions(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    p = ctx.params
    axes = cast("list[str]", p.get("axes") or ["depth", "length", "width"])
    max_valid = cast("dict[str, float]", p.get("max_valid") or {})
    by_key: dict[str, list[str]] = {}
    for sid, key in zip(inputs["sites"]["site_id"].to_pylist(), inputs["sites"]["site_key"].to_pylist(), strict=True):
        k = int_text(key)
        if k:
            by_key.setdefault(k, []).append(str(sid))
    texts = inputs["texts"]
    cols: dict[str, list[Any]] = {"site_id": [], "source_text": []}
    for a in axes:
        cols[f"{a}_m"], cols[f"{a}_qualifier"] = [], []
    for key, text in zip(
        texts[str(p["key_column"])].to_pylist(), texts[str(p["text_column"])].to_pylist(), strict=True
    ):
        k = int_text(key)
        if not text or k not in by_key:
            continue
        found = {a: dimension(str(text), a, max_valid.get(a)) for a in axes}
        if all(v is None for v in found.values()):
            continue
        for sid in by_key[k]:
            cols["site_id"].append(sid)
            cols["source_text"].append(str(text))
            for a, v in found.items():
                cols[f"{a}_m"].append(None if v is None else v.metres)
                cols[f"{a}_qualifier"].append(None if v is None else (v.qualifier or "exact"))
    return pa.Table.from_pydict(
        {c: pa.array(v, type=pa.float64() if c.endswith("_m") else pa.string()) for c, v in cols.items()}
    )
