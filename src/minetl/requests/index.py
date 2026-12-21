"""The `requests` index table: the state of every request per target URN, so a page can show 'known', 'being
researched',
'held' or 'failed' for a site or document without asking. Rows name no consumer: this table is published."""

from __future__ import annotations

from collections.abc import Iterable

import pyarrow as pa

from minetl.core.arrow import parquet_bytes
from minetl.core.objects import ObjectStore
from minetl.core.paths import REQUESTS_INDEX
from minetl.requests.model import Request

SCHEMA = pa.schema(
    [
        ("target", pa.string()),
        ("request", pa.string()),
        ("kind", pa.string()),
        ("state", pa.string()),
        ("progress", pa.float64()),
        ("updated_at", pa.timestamp("us", tz="UTC")),
        ("results", pa.list_(pa.string())),
        ("error_code", pa.string()),
        ("cost_usd", pa.string()),
        ("trace_id", pa.string()),
    ]
)


def build_index(requests: Iterable[Request]) -> pa.Table:
    rows = [
        {
            "target": target,
            "request": str(r.urn),
            "kind": r.spec.kind,
            "state": r.state.value,
            "progress": r.progress.fraction,
            "updated_at": r.updated_at,
            "results": [str(x.urn) for x in r.results],
            "error_code": r.error_code,
            "cost_usd": r.usage.cost_usd,
            "trace_id": r.trace_id,
        }
        for r in sorted(requests, key=lambda r: r.urn.id)
        for target in r.spec.sorted_targets()
    ]
    return pa.Table.from_pylist(rows, schema=SCHEMA)


def write_index(store: ObjectStore, requests: Iterable[Request]) -> int:
    table = build_index(requests)
    store.put(REQUESTS_INDEX, parquet_bytes(table, {}), overwrite=True)
    return table.num_rows
