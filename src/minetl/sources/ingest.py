"""Ingest a source's named tables through a connector's `decode`: pages in, upserted source-layer tables out.

Generic over connector kinds that decode to named tables with key columns (`ckan` today). A source's tables are
`source/<source_id>/<name>.parquet` in the `sources` store (`core.paths.source_table`). A scoped run (a narrower
query) upserts
by key, so one command serves the full scheduled harvest and a targeted one. `extract.py` is arcgis-only on main; when
it runs
every kind this module is deleted and `kind: ckan` goes through it."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Protocol, cast

import pyarrow as pa
import yaml
from pydantic import BaseModel, ConfigDict

from minetl.connectors.ckan import TABLES as CKAN_TABLES
from minetl.connectors.ckan import CkanConnector, CkanOptions
from minetl.connectors.pagecache import DirPageCache
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page
from minetl.core.arrow import parquet_bytes, read_parquet_bytes, sort_by
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.core.paths import source_table
from minetl.core.telemetry import span


class Decoding(Protocol):
    def pages(self) -> Iterable[Page]: ...

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]: ...


class Scope(BaseModel):
    """A narrowing of a source's own query: extra Solr `q`/`where` (`fq`) and portal extension parameters."""

    model_config = ConfigDict(frozen=True)

    q: str | None = None
    where: str | None = None
    extra: Mapping[str, str] = {}


class IngestSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    scopes: int
    rows: dict[str, int]
    requests: int
    bytes: int


def source_entry(catalog: Path, source_id: str) -> dict[str, Any]:
    for path in sorted((catalog / "sources").glob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        if isinstance(data, dict) and source_id in data:
            return cast("dict[str, Any]", data[source_id])
    raise ChangedShapeError(f"no catalogue entry for {source_id}")


def connector_for(
    source_id: str, entry: dict[str, Any], context: ConnectorContext, scope: Scope | None, cache_dir: Path
) -> CkanConnector:
    if entry.get("kind") != "ckan":
        raise ChangedShapeError(f"{source_id}: kind {entry.get('kind')!r} does not decode to named tables here yet")
    options = CkanOptions.model_validate(entry["options"])
    if scope is not None:
        options = options.model_copy(
            update={
                "q": scope.q or options.q,
                "where": " AND ".join(x for x in (options.where, scope.where) if x) or None,
                "extra": {**options.extra, **scope.extra},
            }
        )
    spec = ConnectorSpec(source_id=source_id, kind="ckan", url=str(entry["url"]))
    connector = CkanConnector(spec, options, context)
    connector.cache = DirPageCache(cache_dir)
    return connector


def upsert(existing: pa.Table | None, new: pa.Table, key: tuple[str, ...]) -> pa.Table:
    if existing is None or existing.num_rows == 0:
        return new
    fresh = {tuple(r[k] for k in key) for r in new.to_pylist()}
    kept = [r for r in existing.to_pylist() if tuple(r[k] for k in key) not in fresh]
    merged = pa.Table.from_pylist([*kept, *new.to_pylist()], schema=new.schema)
    return sort_by(merged, key)


def ingest(
    *,
    source_id: str,
    catalog: Path,
    http: HttpClient,
    sources: ObjectStore,
    cache_root: Path,
    scopes: Iterable[Scope] = (),
) -> IngestSummary:
    entry = source_entry(catalog, source_id)
    chosen: list[Scope | None] = list(scopes) or [None]
    merged: dict[str, pa.Table] = {}
    before = http.stats()
    for scope in chosen:
        key = hashlib.sha256(json.dumps(scope.model_dump() if scope else {}, sort_keys=True).encode()).hexdigest()[:12]
        connector = connector_for(
            source_id, entry, ConnectorContext(http, sources), scope, cache_root / source_id / key
        )
        with span("ingest scope", **{"minetl.source": source_id, "minetl.scope": key}):
            for name, table in connector.decode(connector.pages()).items():
                merged[name] = upsert(merged.get(name), table, CKAN_TABLES[name])
    rows: dict[str, int] = {}
    for name, table in merged.items():
        path = source_table(source_id, name)
        stored = sources.get(path)
        final = upsert(read_parquet_bytes(stored) if stored else None, table, CKAN_TABLES[name])
        sources.put(path, parquet_bytes(final, {}), overwrite=True)
        rows[name] = final.num_rows
    after = http.stats()
    return IngestSummary(
        source_id=source_id,
        scopes=len(chosen),
        rows=rows,
        requests=sum(s.requests for s in after.values()) - sum(s.requests for s in before.values()),
        bytes=sum(s.bytes for s in after.values()) - sum(s.bytes for s in before.values()),
    )
