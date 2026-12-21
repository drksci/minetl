"""Cross-layer identity of a source whose layers can hold the same site (slices 6 and 7).

A publisher's site number may appear in more than one layer of a service (a coal mine that is also listed as a
project) and may be held by another source as well. Nothing here names a source: the entry's `identity:` block says
which column is the key and which sources to compare with. Two questions, both answered from `source/` tables alone,
with nothing read from the network or a clock:

* **Within a source**: which rows are one site? `site_identity` collapses rows with the same normal-form key into one
  site, the kept row being the first by layer order, then object id (the rule the earlier silver used, so counts agree).
  The other rows stay in `source/`; nothing is dropped, they are listed on the site.
* **Between sources**: which keys does a source share with another? `shared_keys` lists them. A shared key is not
  silently merged: it is reported, and the registry decides what it means. Sources measured disjoint make a first
  overlap news.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportMissingTypeStubs=false
from collections import defaultdict
from collections.abc import Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.core.keys import int_text

KEY = "site_no"
SITES_SCHEMA = pa.schema(
    [
        pa.field("key", pa.string()),
        pa.field("kept_layer", pa.string()),
        pa.field("kept_objectid", pa.int64()),
        pa.field("layers", pa.list_(pa.string())),
        pa.field("records", pa.int32()),
    ]
)
LINKS_SCHEMA = pa.schema(
    [
        pa.field("key", pa.string()),
        pa.field("source_id", pa.string()),
        pa.field("layer", pa.string()),
        pa.field("other_source_id", pa.string()),
        pa.field("other_layer", pa.string()),
    ]
)


def layer_order(layer: str) -> tuple[int, str]:
    """Layers by their number (2, 101, ...); a name that is not a number sorts after, by name."""
    return (int(layer), "") if layer.isdigit() else (1 << 30, layer)


def keys_of(table: pa.Table, column: str = KEY) -> list[str | None]:
    return [int_text(v) for v in table[column].to_pylist()]


def site_identity(tables: Mapping[str, pa.Table], *, oid: str = "objectid", column: str = KEY) -> pa.Table:
    """One row per site: its key, the kept record (layer, object id), every layer that holds it, and the row count."""
    held: dict[str, list[tuple[tuple[int, str], int]]] = defaultdict(list)
    for layer, table in tables.items():
        if column not in table.column_names:
            continue
        for key, ident in zip(keys_of(table, column), cast("list[int]", table[oid].to_pylist()), strict=True):
            if key is not None:
                held[key].append((layer_order(layer), int(ident)))
    names = {layer_order(layer): layer for layer in tables}
    rows: list[dict[str, Any]] = []
    for key in sorted(held, key=lambda k: (len(k), k)):
        records = sorted(held[key])
        (kept_order, kept_oid) = records[0]
        rows.append(
            {
                "key": key,
                "kept_layer": names[kept_order],
                "kept_objectid": kept_oid,
                "layers": sorted({names[o] for o, _ in records}, key=layer_order),
                "records": len(records),
            }
        )
    return pa.Table.from_pylist(rows, schema=SITES_SCHEMA)


def shared_keys(
    source_id: str,
    tables: Mapping[str, pa.Table],
    others: Mapping[str, Mapping[str, pa.Table]],
    *,
    column: str = KEY,
    peer_columns: Mapping[str, str] | None = None,
) -> pa.Table:
    """Every (key, layer) of `source_id` that another source also holds, with where, sorted for stable bytes."""
    rows: list[dict[str, Any]] = []
    for layer, table in tables.items():
        if column not in table.column_names:
            continue
        mine_here = {k for k in keys_of(table, column) if k}
        for other_id, other_tables in others.items():
            for other_layer, other in other_tables.items():
                theirs = (peer_columns or {}).get(other_id, column)
                if theirs not in other.column_names:
                    continue
                for key in mine_here & {k for k in keys_of(other, theirs) if k}:
                    rows.append(
                        {
                            "key": key,
                            "source_id": source_id,
                            "layer": layer,
                            "other_source_id": other_id,
                            "other_layer": other_layer,
                        }
                    )
    rows.sort(
        key=lambda r: (
            len(r["key"]),
            r["key"],
            layer_order(r["layer"]),
            r["other_source_id"],
            layer_order(r["other_layer"]),
        )
    )
    return pa.Table.from_pylist(rows, schema=LINKS_SCHEMA)
