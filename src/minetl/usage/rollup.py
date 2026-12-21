"""Deterministic roll-ups of the ledger with DuckDB: per request (with its sub-requests), artifact, site, source,
handler, facet, consumer, edition and day. One SQL statement per dimension, ordered, so the same ledger always
gives the same rows."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast

import duckdb
import pyarrow as pa

_GROUPS = {
    "request": "root_request",
    "artifact": "artifact",
    "source": "source_id",
    "handler": "handler",
    "facet": "facet",
    "consumer": "consumer",
    "edition": "edition",
    "day": "CAST(at AS DATE)",
    "meter": "meter",
}
DIMENSIONS = (*_GROUPS, "site")


def rollup(ledger: pa.Table, by: str, *, value: str | None = None) -> list[dict[str, Any]]:
    """Totals per meter within each group: quantity, events, cost (null when no event of the group was priced) and the
    count of unpriced events. `value` narrows it to one group (`by="request", value="<urn>"`)."""
    if by not in DIMENSIONS:
        raise ValueError(f"cannot roll up by {by!r}; one of {', '.join(DIMENSIONS)}")
    con = duckdb.connect()
    try:
        con.register("ledger", ledger)
        if by == "site":
            source = "(SELECT *, unnest(targets) AS target FROM ledger)"
            key = "target"
            filt = "WHERE target LIKE 'urn:minetl:site:%'"
        else:
            source, key, filt = "ledger", _GROUPS[by], ""
        if value is not None:
            filt += (" AND " if filt else "WHERE ") + f"{key} = ?"
        sql = (
            f'SELECT {key} AS "group", meter, sum(quantity) AS quantity, any_value(unit) AS unit, count(*) AS events, '
            f"sum(cost) AS cost, count(*) FILTER (WHERE cost IS NULL) AS unpriced FROM {source} {filt} "
            f"GROUP BY 1, 2 ORDER BY 1, 2"
        )
        cursor = con.execute(sql, [value] if value is not None else [])
        names = [d[0] for d in cast("list[Any]", cursor.description)]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    finally:
        con.close()


def total_cost(ledger: pa.Table, request: str) -> tuple[str, int]:
    """(priced cost as text, count of unpriced events) of a request and its sub-requests."""
    rows = rollup(ledger, "request", value=request)
    cost = sum((r["cost"] for r in rows if r["cost"] is not None), start=Decimal(0))
    return format(cost, "f"), sum(int(r["unpriced"]) for r in rows)
