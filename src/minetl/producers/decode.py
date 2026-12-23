"""`decode`: a snapshot's stored bodies back into the source's tables, in the publisher's own columns."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

import pyarrow as pa

from minetl.contracts import resource_name
from minetl.contracts.metadata import META_TABLE, META_TABLES
from minetl.contracts.states import Cost
from minetl.producers.spec import ProducerSpec

DECODE = ProducerSpec(id="decode", version=1, outputs=(), cost=Cost.FREE)  # its outputs are the source's own tables


def decode_tables(decoded: Mapping[str, pa.Table]) -> dict[str, pa.Table]:
    """What an adapter parsed, as resource name -> table. The publisher's name for the table is kept in the schema
    metadata, and the names of all the resources."""
    out: dict[str, pa.Table] = {}
    for name, table in decoded.items():
        meta = {**(table.schema.metadata or {}), META_TABLE.encode(): name.encode()}
        resource = resource_name(name)
        if resource in out:
            raise ValueError(f"two tables of the source are both the resource {resource!r}")
        out[resource] = table.replace_schema_metadata(meta)
    every = ",".join(sorted(out)).encode()
    return {
        r: t.replace_schema_metadata({**cast("dict[bytes, bytes]", t.schema.metadata), META_TABLES.encode(): every})
        for r, t in out.items()
    }
