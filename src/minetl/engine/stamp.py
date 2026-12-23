"""The common columns (NAMING.md section 4) and the row hash, added to what a producer returned."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc

from minetl.contracts import COMMON_COLUMNS, RowStatus
from minetl.contracts.keys import _number, jcs, plain  # pyright: ignore[reportPrivateUsage]
from minetl.producers.spec import Output

_dumps: Callable[[str], str] = json.JSONEncoder(ensure_ascii=False).encode


def _fragment(value: Any) -> str:
    """One cell as the canonical JSON `contracts.row_hash` hashes (`contracts.plain`, then RFC 8785)."""
    if value is None:
        return "null"
    if isinstance(value, str):
        return _dumps(value)
    if isinstance(value, float):
        return _number(value)
    return jcs(plain(value)).decode()


def row_hashes(table: pa.Table) -> list[str]:
    """`contracts.row_hash` of every row, column by column: the same bytes as hashing each row's canonical JSON,
    without building a dict per row. Keys are ordered as RFC 8785 orders them."""
    names = sorted(table.schema.names, key=lambda s: s.encode("utf-16-be"))
    columns: list[list[str]] = []
    for name in names:
        prefix = _dumps(name) + ":"
        memo: dict[Any, str] = {}
        out: list[str] = []
        for value in table[name].to_pylist():
            try:
                text = memo.get(value)
            except TypeError:  # a list: not hashable, never repeated enough to matter
                out.append(prefix + _fragment(value))
                continue
            if text is None:
                text = memo[value] = prefix + _fragment(value)
            out.append(text)
        columns.append(out)
    sha = hashlib.sha256
    return [sha(("{" + ",".join(cells) + "}").encode()).hexdigest() for cells in zip(*columns, strict=True)]


def content_hash(hashes: list[str]) -> str:
    """One hash for a set of rows in order: what a later producer names as its input."""
    return hashlib.sha256("\n".join(hashes).encode()).hexdigest()


def table_hash(table: pa.Table) -> str:
    """The content hash of a table resource: its columns, types and rows, whatever the bytes they arrived in. A
    publisher that stamps the time on every response (GeoServer's `timeStamp`) gives new bodies and the same table."""
    columns = "\n".join(f"{f.name}:{f.type}" for f in table.schema)
    return hashlib.sha256((columns + "\n\n" + content_hash(row_hashes(table))).encode()).hexdigest()


def stamp(
    table: pa.Table,
    output: Output,
    *,
    producer: str,
    producer_version: int,
    input_hash: str,
    source: str | None,
    licence: str | None,
    unit_id: str | None = None,
) -> tuple[pa.Table, str]:
    """The producer's rows with the common columns appended, and the content hash of the rows.

    A common column the producer wrote itself (`origin` on a statement, `licence` on a site) is kept as written; the
    row hash covers every column the producer returned, under the producer's names, but those the facet declares
    `unhashed`, and nothing the engine adds.
    """
    n = table.num_rows
    hashes = row_hashes(table.drop_columns(list(output.unhashed)))
    ids: pa.Array | pa.ChunkedArray | None = None
    if len(output.id) == 1:  # the facet's own identity is published once, as `id`, where the producer had it
        own = output.id[0]
        if table[own].null_count:
            raise ValueError(f"{output.name}: {table[own].null_count} rows have no {own}")
        table = table.rename_columns(["id" if c == own else c for c in table.schema.names])
    else:
        parts = [table[c].cast(pa.string()) for c in output.id]
        parts = [
            (pc.fill_null(p, "") if c in output.optional_id else p).to_pylist()
            for c, p in zip(output.id, parts, strict=True)
        ]
        if any(v is None or "|" in v for column in parts for v in column):
            raise ValueError(f"{output.name}: an id part ({', '.join(output.id)}) is missing or holds '|'")
        ids = pa.array(["|".join(row) for row in zip(*parts, strict=True)], pa.string())
    distinct = pc.count_distinct(table["id"] if ids is None else ids).as_py()
    if distinct != n:
        raise ValueError(f"{output.name}: {n - distinct} rows repeat an id")

    def const(value: Any, kind: pa.DataType | None = None) -> pa.Array:
        return pa.array([value] * n, kind or pa.string())

    stamped: dict[str, pa.Array | pa.ChunkedArray] = {
        **({"id": ids} if ids is not None else {}),
        "row_hash": pa.array(hashes, pa.string()),
        "source": const(source),
        "licence": const(licence),
        "origin": const(output.origin.value),
        "producer": const(producer),
        "producer_version": const(producer_version, pa.int32()),
        "input_hash": const(input_hash),
        "row_status": const(RowStatus.CURRENT.value),
    }
    if output.is_base:
        stamped["unit_id"] = const(unit_id)
    for name, column in stamped.items():
        if name not in table.schema.names:
            table = table.append_column(name, column)
    return table, content_hash(hashes)


def unstamp(table: pa.Table, output: Output, keep: tuple[str, ...] = ()) -> pa.Table:
    """A facet's rows as their producer returned them, for a producer that reads a facet (or its own earlier
    output). `keep` names the common columns that producer wrote itself."""
    own = output.id[0] if len(output.id) == 1 else None
    drop = [
        c for c in (*COMMON_COLUMNS, "unit_id") if c in table.schema.names and c not in keep and not (c == "id" and own)
    ]
    table = table.drop_columns(drop)
    return table.rename_columns([own if c == "id" and own else c for c in table.schema.names])
