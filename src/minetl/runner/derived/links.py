"""`document_extent` and `site_document` in `run`: what every report source's published tables state.

A report source is a catalogued source of the `documents` stream whose terms do not rule out redistribution. Both
producers build one partition, `all`, from published files only, read a part and a column at a time.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc

from minetl.connectors.ckan import DOCUMENT_FILES, DOCUMENTS
from minetl.contracts import input_hash
from minetl.contracts.paths import ALL
from minetl.engine.app import Step
from minetl.producers.extent import COLUMNS as EXTENT_COLUMNS
from minetl.producers.extent import EXTENT, extent_rows
from minetl.producers.resolve import RESOLVE, Resolver, load_params, params_files
from minetl.runner.catalogue import document, is_on_demand
from minetl.runner.derived.reader import Reader
from minetl.runner.report_files import REPORT_MAIN

DOCUMENT_COLUMNS = ("urn", "native_id", "title", "permits", "geometry_wkb", "geometry_field", "crs")
SITE_COLUMNS = ("id", "name", "lon", "lat", "licence")
STATEMENT_COLUMNS = ("id", "source_table", "site_namespace", "site_key", "attribute", "v_ref_kind", "v_ref_key")


@dataclass(frozen=True)
class _Source:
    source_id: str
    licence: str
    documents: Sequence[str]  # paths, in part order
    document_files: Sequence[str]
    report_main: Sequence[str]


async def _sources(reader: Reader) -> list[_Source]:
    out: list[_Source] = []
    files_of_entries = (reader.catalogue.root / "sources").glob("*.yaml")
    named = {s for f in files_of_entries for s in cast("dict[str, Any]", document(f) or {})}
    for source_id in sorted(named):
        entry = reader.catalogue.raw_entry(source_id)
        is_barred = entry.get("redistribute") is False or is_on_demand(entry)  # the publisher's terms (D177), ours
        if entry.get("stream") != "documents" or is_barred:
            continue
        documents = await reader.tables(source_id, DOCUMENTS)
        files = await reader.tables(source_id, DOCUMENT_FILES)
        main = await reader.tables(source_id, REPORT_MAIN)
        if documents or main:
            licence = reader.catalogue.source(source_id).licence
            out.append(_Source(source_id, licence, documents, files, main))
    return out


async def _paths(reader: Reader, facet: str) -> list[str]:
    return [p for found in (await reader.facet(facet)).values() for p in found]


async def _contents(reader: Reader, paths: Sequence[str]) -> dict[str, str]:
    return {p: await reader.content(p) for p in paths}


async def extent_steps(reader: Reader) -> Sequence[Step]:
    sources = [s for s in await _sources(reader) if s.documents]
    if not sources:
        return []
    inputs = await _contents(reader, [p for s in sources for p in s.documents])
    licences = {s.source_id: s.licence for s in sources}

    async def load() -> list[tuple[pa.Table, str]]:
        return [(await reader.table(p, EXTENT_COLUMNS), s.licence) for s in sources for p in s.documents]

    def compute(read: list[tuple[pa.Table, str]]) -> dict[str, pa.Table]:
        return {"document_extent": pa.concat_tables(extent_rows(t, licence=of) for t, of in read)}

    hashed = input_hash(inputs, {"licences": licences})
    return [Step(producer=EXTENT, partition=ALL, input_hash=hashed, load=load, compute=compute)]


@dataclass
class _Read:
    sites: pa.Table
    members: pa.Table
    statements: pa.Table
    documents: list[tuple[_Source, list[pa.Table]]]
    named: dict[str, str]  # report urn -> the mines its own record names


async def _named(reader: Reader, sources: Sequence[_Source], field: str, separator: str) -> dict[str, str]:
    """The publisher's file list says which report a `report_main` file is of."""
    written: dict[str, list[str]] = {}  # file id -> what its rows name
    for source in sources:
        for path in source.report_main:
            part = await reader.table(path, ("file_id", field))
            ids, mines = (cast("list[str | None]", part[c].to_pylist()) for c in ("file_id", field))
            for file_id, names in zip(ids, mines, strict=True):
                if file_id and names:
                    written.setdefault(file_id, []).append(names)
    if not written:
        return {}
    wanted = pa.array(list(written), pa.string())
    out: dict[str, list[str]] = {}
    for source in sources:
        for path in source.document_files:
            part = await reader.table(path, ("file_id", "document_urn"))
            part = part.filter(pc.is_in(part["file_id"], value_set=wanted))
            ids, urns = (cast("list[str]", part[c].to_pylist()) for c in ("file_id", "document_urn"))
            for file_id, urn in zip(ids, urns, strict=True):
                out.setdefault(urn, []).extend(written[file_id])
    return {urn: separator.join(names) for urn, names in out.items()}


async def link_steps(reader: Reader) -> Sequence[Step]:
    sources = await _sources(reader)
    sites, members = await _paths(reader, "site"), await _paths(reader, "site_member")
    if not any(s.documents for s in sources) or not sites or not members:
        return []
    statements = await _paths(reader, "statement")
    params = load_params(reader.catalogue.root)
    tables = [p for s in sources for p in (*s.documents, *s.document_files, *s.report_main)]
    inputs = await _contents(reader, [*statements, *sites, *members, *tables])
    hashed = {
        "licences": {s.source_id: s.licence for s in sources},
        "catalogue": [hashlib.sha256(f.read_bytes()).hexdigest() for f in params_files(reader.catalogue.root)],
    }

    async def load() -> _Read:
        kept: list[pa.Table] = []
        kinds = pa.array(["tenure", "document"])
        for path in statements:  # only what names a tenement or a report
            part = await reader.table(path, STATEMENT_COLUMNS)
            kept.append(part.filter(pc.is_in(part["v_ref_kind"].cast(pa.string()), value_set=kinds)))
        site = pa.concat_tables([await reader.table(p, SITE_COLUMNS) for p in sites])
        return _Read(
            sites=site.rename_columns(["site_id", *SITE_COLUMNS[1:]]),
            members=pa.concat_tables([await reader.table(p, ("namespace", "key", "site_id")) for p in members]),
            statements=pa.concat_tables(kept).rename_columns(["statement_id", *STATEMENT_COLUMNS[1:]]),
            documents=[(s, [await reader.table(p, DOCUMENT_COLUMNS) for p in s.documents]) for s in sources],
            named=await _named(reader, sources, params.stated_names_field, params.stated_names_separator),
        )

    def compute(read: _Read) -> dict[str, pa.Table]:
        resolver = Resolver(read.sites, read.members, read.statements, params)
        systems = {source: system for system, source in params.reference_systems.items()}
        out = [
            resolver.rows(part, licence=s.licence, reference_system=systems.get(s.source_id), named=read.named)
            for s, parts in read.documents
            for part in parts
        ]
        return {"site_document": pa.concat_tables(out)}

    return [Step(producer=RESOLVE, partition=ALL, input_hash=input_hash(inputs, hashed), load=load, compute=compute)]
