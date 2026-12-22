"""`decode`: a snapshot's stored bodies back into the source's tables, in the publisher's own columns."""

from __future__ import annotations

from collections.abc import Mapping

import pyarrow as pa

from minetl.contracts import resource_name
from minetl.producers.spec import ProducerSpec
from minetl.producers.statement import TABLE_KEY

DECODE = ProducerSpec(id="decode", version=1, outputs=(), cost="free")  # its outputs are the source's own tables


def decode_tables(decoded: Mapping[str, pa.Table]) -> dict[str, pa.Table]:
    """What an adapter parsed, as resource name -> table. The publisher's name for the table is kept in the schema
    metadata."""
    out: dict[str, pa.Table] = {}
    for name, table in decoded.items():
        meta = {**(table.schema.metadata or {}), TABLE_KEY: name.encode()}
        resource = resource_name(name)
        if resource in out:
            raise ValueError(f"two tables of the source are both the resource {resource!r}")
        out[resource] = table.replace_schema_metadata(meta)
    return out
