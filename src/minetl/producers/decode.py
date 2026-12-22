"""`decode`: a snapshot's stored bodies back into the source's tables, in the publisher's own columns."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import pyarrow as pa

from minetl.connectors.ports import Connector, Page
from minetl.contracts import resource_name
from minetl.producers.spec import ProducerSpec
from minetl.producers.statement import TABLE_KEY

DECODE = ProducerSpec(id="decode", version=1, outputs=(), cost="free")  # its outputs are the source's own tables


def decode_tables(connector: Connector, pages: Iterable[Page]) -> dict[str, pa.Table]:
    """Resource name -> table. The publisher's name for the table is kept in the schema metadata."""
    out: dict[str, pa.Table] = {}
    decoded: Mapping[str, pa.Table] = connector.decode(list(pages))
    for name, table in decoded.items():
        meta = {**(table.schema.metadata or {}), TABLE_KEY: name.encode()}
        out[resource_name(name)] = table.replace_schema_metadata(meta)
    return out
