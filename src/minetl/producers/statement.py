"""`statement`: a source's tables expressed through its mapping, by the existing interpreter, unchanged.

One row per value a source states about a site (`sources/statements.py`). Which records are one site is the `site`
producer's to say.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

import pyarrow as pa

from minetl.contracts import Origin
from minetl.producers.spec import Output, ProducerSpec
from minetl.sources.catalogue import SourceEntry
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.harmonise import harmonise
from minetl.sources.statements import STATEMENT_SCHEMA

STATEMENT = ProducerSpec(
    id="statement",
    version=2,  # jobs/harmonise.py HARMONISE_VERSION: the interpreter this calls
    outputs=(
        Output("statement", id=("statement_id",), unhashed=("retrieved_at",), origin=Origin.SOURCE, is_base=True),
    ),
    cost="cpu",
)
TABLE_KEY = b"minetl.table"  # the publisher's own name for a table, in its file's metadata


def mapping_tables(
    tables: Mapping[str, pa.Table], entry: SourceEntry, mapping: Mapping[str, Any]
) -> dict[str, pa.Table]:
    """Each table by the mapping table it holds: the Access table it was exported from, its own name when the
    mapping has a table of that name, else the layer the entry's URL names (the rule of `jobs.harmonise.table_names`).
    """
    declared = cast("dict[str, Any]", mapping.get("tables") or {})
    out: dict[str, pa.Table] = {}
    for resource, table in tables.items():
        meta = table.schema.metadata or {}
        own = (meta.get(TABLE_KEY) or resource.encode()).decode()
        access = meta.get(b"access_table")
        out[access.decode() if access else own if own in declared else entry.mapping_table(own)] = table
    return out


def statement_rows(
    tables: Mapping[str, pa.Table],
    entry: SourceEntry,
    mapping: Mapping[str, Any],
    *,
    retrieved_at: datetime,
    vocabs: Vocabularies,
) -> dict[str, pa.Table]:
    result = harmonise(
        mapping_tables(tables, entry, mapping),
        cast("Any", mapping),
        source_id=entry.source_id,
        retrieved_at=retrieved_at,
        vocabs=vocabs,
        crs=entry.crs,
    )
    return {"statement": result.statements.cast(STATEMENT_SCHEMA).replace_schema_metadata(None)}
