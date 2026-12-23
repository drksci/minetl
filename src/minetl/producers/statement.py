"""Turns each source's tables into one row for each value the source states about a site.

The `statement` producer, by the existing interpreter, unchanged (`sources/statements.py`). Which records are one
site is the `site` producer's to say.

The interpreter names a statement by its row number in the source table, so one inserted row would rename every later
statement. `record_ids` names it by the record it is about instead, and the row number stays on the row but out of its
hash: it says where the value was found, not what it says.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

import pyarrow as pa

from minetl.contracts import Origin
from minetl.contracts.metadata import META_TABLE
from minetl.contracts.states import Cost
from minetl.producers.spec import Output, ProducerSpec
from minetl.sources.catalogue import SourceEntry
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.features import table_spec
from minetl.sources.harmonise import harmonise
from minetl.sources.statements import STATEMENT_SCHEMA

STATEMENT = ProducerSpec(
    id="statement",
    version=3,  # 2 was the interpreter alone (jobs/harmonise.py HARMONISE_VERSION)
    outputs=(
        Output(
            "statement",
            id=("statement_id",),
            unhashed=("retrieved_at", "source_row"),
            origin=Origin.SOURCE,
            is_base=True,
        ),
    ),
    cost=Cost.CPU,
)


def mapping_tables(
    tables: Mapping[str, pa.Table], entry: SourceEntry, mapping: Mapping[str, Any]
) -> dict[str, pa.Table]:
    """Each table by the mapping table it holds: the Access table it was exported from, its own name when the
    mapping has a table of that name, else the layer the entry's URL names (the rule of `jobs.harmonise.table_names`).
    A table the mapping sets aside (`disposition: staged_only`) is kept as published and read by nothing: left out.
    """
    declared = cast("dict[str, Any]", mapping.get("tables") or {})
    out: dict[str, pa.Table] = {}
    for resource, table in tables.items():
        meta = table.schema.metadata or {}
        own = (meta.get(META_TABLE.encode()) or resource.encode()).decode()
        access = meta.get(b"access_table")
        out[access.decode() if access else own if own in declared else entry.mapping_table(own)] = table
    return {n: t for n, t in out.items() if (declared.get(n) or {}).get("disposition") != "staged_only"}


_NAMED_BY = (
    "source_id",
    "source_table",
    "site_namespace",
    "site_key",
    "source_column",
    "attribute",
    "emit_key",
    "of_term",
)


def record_ids(statements: pa.Table) -> list[str]:
    """Each statement's id: from the record's own key, what was read from it and, when a record says a thing more than
    once, which time this is in the table's order. A row added for one record leaves every other record's ids alone."""
    columns = [statements[c].to_pylist() for c in _NAMED_BY]
    seen: Counter[str] = Counter()
    out: list[str] = []
    for cells in zip(*columns, strict=True):
        base = "\x1f".join("" if c is None else str(c) for c in cells)
        n = seen[base]
        seen[base] += 1
        out.append(hashlib.sha256(f"{base}\x1f{n}".encode()).hexdigest()[:16])
    return out


def with_record_ids(statements: pa.Table) -> pa.Table:
    at = statements.schema.get_field_index("statement_id")
    return statements.set_column(at, "statement_id", pa.array(record_ids(statements), pa.string()))


def statement_rows(
    tables: Mapping[str, pa.Table],
    entry: SourceEntry,
    mapping: Mapping[str, Any],
    *,
    retrieved_at: datetime,
    vocabs: Vocabularies,
) -> dict[str, pa.Table]:
    read = mapping_tables(tables, entry, mapping)
    for name in sorted(set(read) & set(cast("dict[str, Any]", mapping.get("tables") or {}))):
        if "row" not in table_spec(cast("Any", mapping), name):  # the interpreter would not say which table
            raise KeyError(f"table {name} has no `row` and is not set aside")
    result = harmonise(
        read,
        cast("Any", mapping),
        source_id=entry.source_id,
        retrieved_at=retrieved_at,
        vocabs=vocabs,
        crs=entry.crs,
    )
    rows = result.statements.cast(STATEMENT_SCHEMA).replace_schema_metadata(None)
    return {"statement": with_record_ids(rows)}
