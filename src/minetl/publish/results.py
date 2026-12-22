"""On-demand request outputs, kept in the blob store and read back by the next edition's Job.

A request that writes a request-only table (a derived table no weekly facet produces) leaves it under its working
root. `push_result` sends that file and one small manifest to the blob store in one commit; `materialise` reads every
manifest of a table, keeps the newest row of each site across requests and writes the merge at the table's root path,
where the facets that read it as an optional input find it. Paths are built only by `publish/layout.py`; nothing in an
edition publish lists, rewrites or deletes `results/` (`layout.is_managed`).
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from minetl.core.canon import sha256_hex
from minetl.core.errors import MinetlError
from minetl.core.ids import Kind, Urn
from minetl.publish.blobs import HubResults
from minetl.publish.layout import (
    RESULTS_PREFIX,
    result_manifest_path,
    result_table_file,
    result_table_path,
)

SITE_ID = "site_id"


@dataclass(frozen=True)
class ResultPushed:
    sites: int
    added: int  # files written: 0 when the same bytes were already there, else 2 (table and manifest)


@dataclass(frozen=True)
class Materialised:
    requests: int  # manifests read for the table
    sites: int  # sites in the merged table, each from its newest request
    rows: int


def _urn(text: str, kind: Kind) -> Urn:
    urn = Urn.parse(text)
    if urn.kind is not kind:
        raise MinetlError(f"expected a {kind.value} URN, got {text}")
    return urn


def push_result(
    hub: HubResults,
    repo: str,
    *,
    root: Path,
    table: str,
    request: str,
    facet: str,
    now: datetime | None = None,
) -> ResultPushed:
    """Push `<root>/<table file>` and its manifest in one commit; a repeat with the same bytes writes nothing."""
    table_urn, request_urn = _urn(table, Kind.TABLE), _urn(request, Kind.REQUEST)
    file = root / result_table_file(table_urn)
    if not file.is_file():
        raise MinetlError(f"{file} does not exist")
    data = file.read_bytes()
    sites = sorted({str(s) for s in pq.read_table(io.BytesIO(data))[SITE_ID].to_pylist()})  # pyright: ignore[reportUnknownMemberType]
    sha = sha256_hex(data)
    table_path, manifest_path = result_table_path(table_urn, request_urn), result_manifest_path(table_urn, request_urn)
    have = hub.list_under(repo, RESULTS_PREFIX)
    if {table_path, manifest_path} <= have:
        old = cast("dict[str, Any]", json.loads(hub.read(repo, manifest_path)))
        if old.get("sha256") == sha and old.get("table") == table:
            return ResultPushed(sites=len(sites), added=0)
    manifest = {
        "request": request,
        "facet": facet,
        "table": table,
        "site_ids": sites,
        "sha256": sha,
        "created_at": (now or datetime.now(UTC)).isoformat(),
    }
    hub.add(
        repo,
        {table_path: data, manifest_path: (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()},
        f"results: {request_urn.id} {table_urn.id} ({len(sites)} sites)",
    )
    return ResultPushed(sites=len(sites), added=2)


def materialise(hub: HubResults, repo: str, *, root: Path, table: str) -> Materialised:
    """Merge every request's rows of `table` (newest request wins a site) into `<root>/<table file>`; writes nothing
    when no request has output for it."""
    table_urn = _urn(table, Kind.TABLE)
    # One manifest a request and table: the one at its own path (`result_manifest_path`). A manifest left at another
    # path by an earlier layout is read only while its request has none at its own; once the request is pushed again
    # the table's bytes are the new ones, and the old manifest's hash no longer describes them.
    found: dict[str, tuple[bool, dict[str, Any]]] = {}
    for path in sorted(p for p in hub.list_under(repo, f"{RESULTS_PREFIX}manifests/") if p.endswith(".json")):
        m = cast("dict[str, Any]", json.loads(hub.read(repo, path)))
        if m.get("table") != str(table_urn):
            continue
        own = path == result_manifest_path(table_urn, Urn.parse(str(m["request"])))
        if own or str(m["request"]) not in found:
            found[str(m["request"])] = (own, m)
    manifests = [m for own, m in found.values()]
    manifests.sort(key=lambda m: (str(m["created_at"]), str(m["request"])))  # oldest first: later rows replace
    if not manifests:
        return Materialised(0, 0, 0)
    parts: list[pa.Table] = []
    owner: dict[str, int] = {}  # site -> index of the part holding its newest row
    for i, m in enumerate(manifests):
        data = hub.read(repo, result_table_path(table_urn, Urn.parse(str(m["request"]))))
        if sha256_hex(data) != m["sha256"]:
            raise MinetlError(f"{m['request']}: the stored table does not match its manifest")
        part = pq.read_table(io.BytesIO(data))  # pyright: ignore[reportUnknownMemberType]
        parts.append(part)
        owner.update(dict.fromkeys((str(s) for s in part[SITE_ID].to_pylist()), i))  # pyright: ignore[reportUnknownMemberType]
    kept = [
        part.filter(pc.is_in(part[SITE_ID], pa.array([s for s, i in sorted(owner.items()) if i == n], pa.string())))  # pyright: ignore[reportUnknownMemberType]
        for n, part in enumerate(parts)
    ]
    merged = pa.concat_tables(kept, promote_options="default")
    out = root / result_table_file(table_urn)
    out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(merged, out)  # pyright: ignore[reportUnknownMemberType]
    return Materialised(requests=len(manifests), sites=len(owner), rows=merged.num_rows)
