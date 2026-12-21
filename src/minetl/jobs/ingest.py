"""The ingest job: one source's tables, optionally scoped, through `sources.ingest` with the one HTTP client."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import yaml

from minetl.core.paths import SOURCES
from minetl.facets.documents_link import norm
from minetl.jobs.wiring import load_fetch_config, local_buckets
from minetl.services.http import Client
from minetl.sources.ingest import IngestSummary, Scope, ingest


def run_ingest(
    *, root: Path, catalog: Path, source_id: str, sites_file: Path | None = None, bbox: list[str] | None = None
) -> IngestSummary:
    """With `sites_file` the run is scoped to a title query per named site; each `bbox` (`lon0,lat0,lon1,lat1`) adds
    a footprint scope."""
    scopes: list[Scope] = []
    if sites_file:
        data = cast("dict[str, Any]", yaml.safe_load(sites_file.read_text()))
        for site in cast("list[dict[str, Any]]", data["sites"]):
            name = site.get("name")
            if name and not str(name).upper().startswith("UNNAMED"):
                scopes.append(Scope(q=f'title:"{norm(str(name))}"'))
    scopes += [Scope(extra={"ext_bbox": b}) for b in bbox or []]
    return ingest(
        source_id=source_id,
        catalog=catalog,
        http=Client(config=load_fetch_config(catalog)),
        sources=local_buckets(root)[SOURCES],
        cache_root=root / "cache",
        scopes=scopes,
    )
