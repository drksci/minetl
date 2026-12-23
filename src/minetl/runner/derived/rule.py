"""A producer for an existing rule file (`catalog/minetl/facets/<group>/<name>.yaml`): `declared(facet_id)`.

Its step binds each input of the rule file to published files, calls the rule's executors unchanged and in order, keeps
the first row of each key, casts to the declared types and stamps one licence on the file: that of every source read.
The facet, and the producer, are named by the rule file's id. While an input is not published it builds nothing, and
says which.

Inputs: `registry/sites` (the `site` facet, with the columns the old table had), a source's table, the facet of
another declared producer, and catalogue files. Another `table:` is not read yet, and raises when declared.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import numpy as np
import pyarrow as pa

from minetl.contracts import Origin, input_hash, resource_name
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.core.errors import FacetFailedError
from minetl.engine.app import Step
from minetl.engine.stamp import unstamp
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.ports import RunContext
from minetl.facets.spec import Binding, FacetSpec, FacetSpecError, load_facets
from minetl.producers.site import SITE
from minetl.producers.spec import Output, ProducerSpec
from minetl.runner.derived.reader import Reader, Registered

CATALOG = Path(__file__).resolve().parents[4] / "catalog"
SITE_TABLE = "registry/sites"
_LOG = logging.getLogger(__name__)


def _load(catalog: Path, facet_id: str) -> tuple[FacetSpec, dict[str, FacetSpec]]:
    specs = load_facets(catalog / "minetl" / "facets")
    return specs[facet_id], specs


def _facet_of(binding: Binding, specs: Mapping[str, FacetSpec]) -> Output | None:
    """The published facet a binding reads, with the columns of its identity; None for a source or catalogue files."""
    if binding.table:
        return SITE.output("site")
    if binding.facet:
        found = specs[binding.facet]
        return Output(found.id, id=found.outputs.key, origin=Origin.DERIVED)
    return None


def _columns(spec: FacetSpec, binding: str) -> list[str] | None:
    """The columns of a binding the rule's parameters name; None when the whole table is read. Only `near` names every
    column it reads."""
    wanted: set[str] = set()
    for ref in spec.executors:
        p = ref.params
        if binding not in lookup(ref.kind, ref.name).uses(p):
            continue
        if ref.name != "near":
            return None
        if binding == p["subject"]:
            wanted |= {str(p.get("subject_id", "site_id")), "lon", "lat"}
        if binding == p["target"]:
            wanted |= {str(p.get("target_id", "place_id")), "lon", "lat"}
            wanted |= set(cast("dict[str, str]", p.get("carry") or {}).values())
            wanted |= {str(p["target_name"])} if p.get("target_name") else set[str]()
            wanted |= {str(p.get("class_column", "feature_class"))} - {"none"}
            wanted |= {"population"} if p.get("min_population") is not None else set[str]()
    return sorted(wanted)


async def _read(reader: Reader, paths: Sequence[str], columns: list[str] | None, facet: Output | None) -> pa.Table:
    """A facet's rows come back as its producer returned them, with `licence` kept."""
    own = facet.id[0] if facet and len(facet.id) == 1 else None
    if columns is not None:
        columns = ["id" if c == own else c for c in columns] + (["licence"] if facet else [])
    parts = [(await reader.table(p, columns)).replace_schema_metadata(None) for p in paths]
    table = pa.concat_tables(parts, promote_options="permissive")
    return unstamp(table, facet, keep=("licence",)) if facet else table


def _first(rows: pa.Table, key: Sequence[str]) -> pa.Table:
    """The first row of each key: an earlier executor's row wins over a later one's."""
    numbered = rows.select(list(key)).append_column("_row", pa.array(np.arange(rows.num_rows)))
    kept = numbered.group_by(list(key)).aggregate([("_row", "min")])["_row_min"]
    return rows.take(pa.array(np.sort(kept.to_numpy()), pa.int64()))


def _rows(spec: FacetSpec, catalog: Path, tables: Mapping[str, pa.Table]) -> pa.Table:
    declared_schema = spec.outputs.arrow_schema()
    schema = pa.schema([declared_schema.field(c) for c in spec.outputs.columns])
    parts: list[pa.Table] = []
    for ref in spec.executors:
        ex = lookup(ref.kind, ref.name)
        ctx = RunContext(
            facet=spec.facet_id,
            catalog_dir=catalog,
            now=datetime(1970, 1, 1, tzinfo=UTC),  # a producer reads no clock
            params=ref.params,
        )
        found = ex.fn(ctx, {n: tables[n] for n in ex.uses(ref.params)})
        if set(found.column_names) - {"model", "adapter"} != set(schema.names):
            raise FacetFailedError(f"{ref.name} returned {found.column_names}; {spec.facet_id} declares {schema.names}")
        parts.append(found.select(schema.names).cast(schema))
    return _first(pa.concat_tables(parts), spec.outputs.key)


def declared(facet_id: str, catalog: Path = CATALOG) -> Registered:
    """The entry of `REGISTRY` for a rule file. `catalog` is read here for what the entry is; a step reads the run's."""
    load_builtin()
    spec, _ = _load(catalog, facet_id)
    for b in spec.inputs:
        if b.table and b.table != SITE_TABLE:
            raise FacetSpecError(f"{facet_id}: input {b.name!r} is table {b.table!r}, which no producer can read yet")
    producer = ProducerSpec(
        id=spec.id,
        version=int(spec.version),
        outputs=(Output(spec.id, id=spec.outputs.key, origin=Origin.DERIVED),),
        cost="cpu",
    )
    reads = [b.facet for b in spec.inputs if b.facet] + list(spec.depends_on)
    after = ["site"] if any(b.table for b in spec.inputs) else []
    after = tuple(dict.fromkeys(after + [r.split("/")[1] for r in reads]))

    async def steps(reader: Reader) -> Sequence[Step]:
        catalogue = reader.catalogue
        root = catalogue.root
        spec, specs = _load(root, facet_id)
        published: dict[str, Sequence[str]] = {}  # binding -> paths in the store
        files: dict[str, list[Path]] = {}  # binding -> catalogue files
        missing: list[str] = []
        for b in spec.inputs:
            if b.catalogue:
                files[b.name] = sorted(root.glob(b.catalogue))
            elif b.source:
                published[b.name] = await reader.tables(b.source, resource_name(b.part or "data"))
            else:
                of = cast("Output", _facet_of(b, specs))
                published[b.name] = [p for found in (await reader.facet(of.name)).values() for p in found]
            if not (files if b.catalogue else published)[b.name]:
                what = b.catalogue or b.facet or b.table or f"{b.source} {resource_name(b.part or 'data')}"
                missing.append(f"{b.name} ({what})")
        if missing:
            _LOG.warning("%s: not built, input not published: %s", facet_id, ", ".join(missing))
            return []

        licences = {b.source: catalogue.source(b.source).licence for b in spec.inputs if b.source}
        read_files = [root / "minetl" / "facets" / f"{facet_id}.yaml", *(f for found in files.values() for f in found)]
        for ref in spec.executors:
            if ref.name == "link_by_name":  # the one catalogue file an executor reads that no binding names
                stopwords = str(ref.params.get("stopwords", "name_stopwords.yaml"))
                read_files.append(root / "minetl" / "lexicon" / stopwords)
        hashed = input_hash(
            {p: await reader.content(p) for paths in published.values() for p in paths},
            {
                "licences": licences,
                "rule": [spec.spec_sha256, *(hashlib.sha256(f.read_bytes()).hexdigest() for f in read_files)],
            },
        )

        async def load() -> tuple[dict[str, pa.Table], set[str]]:
            tables: dict[str, pa.Table] = {}
            read = set(licences.values())
            for b in spec.inputs:
                if b.catalogue:
                    found = files[b.name]
                    tables[b.name] = pa.table({"file": [f.name for f in found], "text": [f.read_text() for f in found]})
                    continue
                facet = _facet_of(b, specs)
                table = await _read(reader, published[b.name], _columns(spec, b.name), facet)
                if facet:  # what its rows rest on
                    said = cast("list[str | None]", table["licence"].unique().to_pylist())
                    read |= {one for value in said if value for one in value.split(" AND ")}
                    table = table.drop_columns(["licence"])
                tables[b.name] = table
            return tables, read

        def compute(read: tuple[dict[str, pa.Table], set[str]]) -> dict[str, pa.Table]:
            tables, found = read
            rows = _rows(spec, root, tables)
            licence = " AND ".join(sorted(found)) or NOT_STATED_LICENCE  # none read: our own words
            return {spec.id: rows.append_column("licence", pa.repeat(pa.scalar(licence), rows.num_rows))}

        return [Step(producer=producer, partition="all", input_hash=hashed, load=load, compute=compute)]

    return Registered(producer, after, steps)
