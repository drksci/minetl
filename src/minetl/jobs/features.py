"""Harmonise feature sources through their mappings and link them (RD1): `source/<id>/` to `harmonised/<id>/`.

Writes, for every source named, `harmonised/<source_id>/features.parquet` and `harmonised/<source_id>/links.parquet`
(`sources/features.py`). Which mapping a source uses is its catalogue entry's `mapping`; where a link's site is looked
up is `catalog/minetl/targets.yaml`. Nothing here names a source: a new feature source is an entry and a mapping.

Deterministic and idempotent: the same inputs give the same bytes, and an unchanged file is not rewritten.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import yaml

from minetl.core.arrow import distinct_strings, parquet_bytes, read_parquet
from minetl.core.errors import ChangedShapeError
from minetl.sources.catalogue import SourceEntry, load_entry
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.extract import source_dir
from minetl.sources.features import TargetIndex, harmonise_features, join_index, resolve_links

FEATURES_VERSION = 1  # bump when the same inputs would give different files


@dataclass
class SourceReport:
    source_id: str
    rows: int = 0
    links: Counter[str] = field(default_factory=lambda: Counter())  # "<level>/<status>" -> links
    unlinked: Counter[str] = field(default_factory=lambda: Counter())  # relation -> rows with no link to make
    drift: Counter[str] = field(default_factory=lambda: Counter())
    written: list[str] = field(default_factory=lambda: [])


def _yaml(path: Path) -> dict[str, Any]:
    data = cast("object", yaml.safe_load(path.read_text()))
    if not isinstance(data, dict):
        raise ChangedShapeError(f"{path.name} is not a mapping of keys")
    return cast("dict[str, Any]", data)


def _write(path: Path, data: bytes) -> bool:
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    return True


def _site_index(out_dir: Path, catalog_dir: Path, index: TargetIndex) -> None:
    for namespace, where in cast(
        "dict[str, dict[str, str]]", _yaml(catalog_dir / "minetl" / "targets.yaml")["site"]
    ).items():
        path = out_dir / where["file"]
        if path.exists():
            index.add("site", namespace, sorted(distinct_strings(read_parquet(path), where["column"])))


def run_features(out_dir: Path, catalog_dir: Path, source_ids: list[str]) -> list[SourceReport]:
    vocabs = Vocabularies(catalog_dir)
    entries: dict[str, SourceEntry] = {s: load_entry(catalog_dir, s) for s in source_ids}
    mappings: dict[str, dict[str, Any]] = {}
    index = TargetIndex()
    _site_index(out_dir, catalog_dir, index)
    done: dict[str, tuple[pa.Table, pa.Table, SourceReport]] = {}
    for source_id, entry in entries.items():
        if entry.mapping is None:
            raise ChangedShapeError(f"{source_id} names no mapping")
        mapping = mappings.setdefault(entry.mapping, _yaml(catalog_dir / "mappings" / f"{entry.mapping}.yaml"))
        files = sorted(source_dir(out_dir, source_id).glob("*.parquet"))
        if not files:
            raise ChangedShapeError(f"{source_id} has no source tables; extract it first")
        layers = {entry.mapping_table(f.stem): read_parquet(f) for f in files}
        result = harmonise_features(mapping, source_id, layers, vocabs)
        for kind in ("place", "working"):
            keys = [
                cast("str | None", r["native_id"])
                for r in result.features.select(["row_kind", "namespace", "native_id"]).to_pylist()
                if r["row_kind"] == kind
            ]
            for namespace in {r["namespace"] for r in result.features.select(["namespace"]).to_pylist()}:
                index.add(kind, namespace, keys)
        join_index(mapping, result.features, index)
        done[source_id] = (
            result.features,
            result.links,
            SourceReport(source_id, rows=result.features.num_rows, unlinked=result.unlinked, drift=result.drift),
        )
    reports: list[SourceReport] = []
    for source_id, (features, links, report) in done.items():
        links = resolve_links(links, index)
        mapping_sha = hashlib.sha256(
            yaml.safe_dump(mappings[entries[source_id].mapping or ""], sort_keys=False).encode()
        )
        meta = {
            "minetl.source_id": source_id,
            "minetl.features_version": str(FEATURES_VERSION),
            "minetl.mapping_sha256": mapping_sha.hexdigest(),
        }
        for name, table in (("features", features), ("links", links)):
            path = out_dir / "harmonised" / source_id / f"{name}.parquet"
            if _write(path, parquet_bytes(table, meta)):
                report.written.append(name)
        for row in links.select(["link_level", "status"]).to_pylist():
            report.links[f"{row['link_level']}/{row['status']}"] += 1
        reports.append(report)
    return reports
