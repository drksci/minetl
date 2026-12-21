"""The identity job: collapse a source's layers to sites and list the keys it shares, from its catalogue entry.

Writes `identity/<source_id>/sites.parquet`, `links.parquet` and `report.json`. The rules (key, ordering column,
sources to compare with) are the entry's `identity:` block; the functions are `registry/identity.py`.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
import json
from pathlib import Path
from typing import Any, cast

import pyarrow as pa

from minetl.core.arrow import parquet_bytes, read_parquet
from minetl.core.errors import ChangedShapeError
from minetl.registry.identity import shared_keys, site_identity
from minetl.sources.catalogue import load_entry


def read_source(out_dir: Path, source_id: str) -> dict[str, pa.Table]:
    """The tables of a source by name (`2`, `data`, ...)."""
    return {p.stem: read_parquet(p) for p in sorted((out_dir / "source" / source_id).glob("*.parquet"))}


def run_identity(out_dir: Path, catalog_dir: Path, source_id: str) -> dict[str, Any]:
    """Write `identity/<source_id>/sites.parquet` and `links.parquet`; return the counts (aggregates only)."""
    rules = load_entry(catalog_dir, source_id).identity
    if rules is None or rules.key is None:
        raise ChangedShapeError(f"{source_id} declares no `identity.key` in its catalogue entry")
    key = rules.key
    tables = read_source(out_dir, source_id)
    if not tables:
        raise ChangedShapeError(f"no source/{source_id} under {out_dir}: extract it first")
    peers: dict[str, dict[str, pa.Table]] = {}
    columns: dict[str, str] = {}
    for peer in rules.compare_with:
        held = read_source(out_dir, peer.source)
        if held:
            peers[peer.source] = held
            columns[peer.source] = peer.column or key
    sites = site_identity(tables, oid=rules.object_id, column=key)
    links = shared_keys(source_id, tables, peers, column=key, peer_columns=columns)
    folder = out_dir / "identity" / source_id
    folder.mkdir(parents=True, exist_ok=True)
    meta = {"minetl.source_id": source_id, "minetl.key": rules.key}
    (folder / "sites.parquet").write_bytes(parquet_bytes(sites, meta))
    (folder / "links.parquet").write_bytes(parquet_bytes(links, meta))
    shared = cast("list[str]", links["other_source_id"].to_pylist())
    keys = cast("list[str]", links["key"].to_pylist())
    report: dict[str, Any] = {
        "source_id": source_id,
        "records": sum(t.num_rows for t in tables.values()),
        "sites": sites.num_rows,
        "sites_in_more_than_one_layer": sum(1 for n in cast("list[int]", sites["records"].to_pylist()) if n > 1),
        "shared_keys_by_source": {
            o: len({k for k, s in zip(keys, shared, strict=True) if s == o}) for o in sorted(peers)
        },
        "compared_with": sorted(peers),
    }
    (folder / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report
