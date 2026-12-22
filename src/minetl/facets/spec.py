"""The facet file: `catalog/minetl/facets/<group>/<name>.yaml`, loaded, validated and ordered (D151).

A facet declares its subject, its input bindings (a table of a layer, or a source), its dependencies on other facets,
its executors in the order `rule`, `gis`, `library`, `api`, `infer`, its output table and columns, eval samples, a
budget and
its presentation. Validation fails loudly: an unknown dependency, a cycle, executors out of order, an output key that
is not a column, and an input binding that no executor uses (a binding that never runs is a bug, not documentation).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from minetl.core.errors import MinetlError
from minetl.facets.ports import EXECUTOR_KINDS

_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_TYPES: dict[str, pa.DataType] = {
    "string": pa.string(),
    "int": pa.int64(),
    "float": pa.float64(),
    "bool": pa.bool_(),
    "list_string": pa.list_(pa.string()),
    "binary": pa.binary(),  # an encoded payload, e.g. a site scene's heightmap PNG
    "list_float": pa.list_(pa.float64()),
}
STAMP_COLUMNS = ("facet", "facet_version", "inputs_id", "origin", "executor", "model", "adapter")


class FacetSpecError(MinetlError):
    """A facet file is invalid; the message names the file and the rule."""


class Binding(BaseModel):
    """One input: a layer table (`registry/sites`), a source (`au_qld_minocc`) or another facet's output."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    table: str | None = None
    source: str | None = None
    part: str | None = (
        None  # one table of a multi-table source (`source/<id>/<part>.parquet`), e.g. an Access database's
    )
    facet: str | None = None
    catalogue: str | None = (
        None  # a glob under the catalogue folder (the ontology's vocabularies): hashed, read as files
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    optional: bool = False  # a table that may not exist yet (an enhancement written on demand): read as empty

    @model_validator(mode="after")
    def _one_kind(self) -> Binding:
        if sum(x is not None for x in (self.table, self.source, self.facet, self.catalogue)) != 1:
            raise ValueError(f"binding {self.name!r} names exactly one of table, source, facet, catalogue")
        if self.part is not None and self.source is None:
            raise ValueError(f"binding {self.name!r}: `part` belongs to a source")
        return self


class ExecutorRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: str
    name: str
    params: dict[str, Any] = Field(default_factory=lambda: {})

    @model_validator(mode="after")
    def _kind(self) -> ExecutorRef:
        if self.kind not in EXECUTOR_KINDS:
            raise ValueError(f"executor kind {self.kind!r} is not one of {EXECUTOR_KINDS}")
        return self


class Outputs(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    table: str
    key: tuple[str, ...]  # an earlier executor's row wins over a later one's for the same key
    columns: dict[str, str]  # name -> string | int | float | bool | list_string | list_float | binary
    layer: str = "derived"
    # an accumulating table (D79 caching of a pure function of its key, such as OCR of a file by its SHA-256): one file
    # for every scope, rows kept from run to run at this facet version, and the executor given the rows so far
    # (`RunContext.prior`) so it computes only the keys not yet there
    accumulate: bool = False
    # an incremental table (D79 caching of a costly per-key function of many inputs): the executor is given this
    # facet's rows so far at its version for the same scope (`RunContext.prior`), returns every row, and reuses a row
    # whose inputs, by a hash it keeps in the row, are unchanged. Rows it does not return are dropped.
    incremental: bool = False

    @model_validator(mode="after")
    def _columns(self) -> Outputs:
        bad = [c for c, t in self.columns.items() if t not in _TYPES]
        if bad:
            raise ValueError(f"unknown column types for {bad}; use {sorted(_TYPES)}")
        missing = [k for k in self.key if k not in self.columns]
        if missing:
            raise ValueError(f"key columns {missing} are not output columns")
        if self.accumulate and self.incremental:
            raise ValueError("a table either accumulates or is incremental, not both")
        clash = set(self.columns) & set(STAMP_COLUMNS)
        if clash:
            raise ValueError(f"{sorted(clash)} are stamped by the runner and cannot be declared")
        return self

    def arrow_schema(self) -> pa.Schema:
        fields = [pa.field(c, _TYPES[t]) for c, t in self.columns.items()]
        fields += [pa.field(c, pa.string()) for c in STAMP_COLUMNS]
        return pa.schema(fields)


class Budget(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    level: str | None = None  # a level of budgets.yaml, when the facet spends


class FacetSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    group: str
    version: str
    title: str
    subject: str = "site"
    stage: int = 1
    inputs: tuple[Binding, ...]
    depends_on: tuple[str, ...] = ()
    executors: tuple[ExecutorRef, ...]
    outputs: Outputs
    samples: dict[str, Any] = Field(default_factory=lambda: {})
    budget: Budget = Field(default_factory=Budget)
    presentation: dict[str, Any] = Field(default_factory=lambda: {})
    spec_sha256: str = ""

    @model_validator(mode="after")
    def _shape(self) -> FacetSpec:
        for label, value in (("id", self.id), ("group", self.group)):
            if not _NAME.match(value):
                raise ValueError(f"{label} {value!r} must match [a-z][a-z0-9_]*")
        names = [b.name for b in self.inputs]
        if len(set(names)) != len(names):
            raise ValueError("input binding names must be distinct")
        ranks = [EXECUTOR_KINDS.index(e.kind) for e in self.executors]
        if ranks != sorted(ranks):
            raise ValueError(f"executors must be in the order {EXECUTOR_KINDS}, procedural first")
        if not self.executors:
            raise ValueError("a facet has at least one executor")
        return self

    @property
    def facet_id(self) -> str:
        return f"{self.group}/{self.id}"

    @property
    def output_path(self) -> str:
        return f"{self.outputs.layer}/{self.group}/{self.id}/{self.outputs.table}.parquet"


def _with_shared_columns(path: Path, body: dict[str, Any]) -> dict[str, Any]:
    """`outputs.columns_from: links` takes the columns of `<facets>/_schemas/links.yaml`, so every facet that
    produces the same kind of table declares it once."""
    outputs = cast("dict[str, Any] | None", body.get("outputs"))
    name = outputs.pop("columns_from", None) if outputs else None
    if name is None or outputs is None:
        return body
    shared = path.parent.parent / "_schemas" / f"{name}.yaml"
    if not shared.exists():
        raise FacetSpecError(f"{path}: columns_from {name!r}: no {shared}")
    columns = cast("dict[str, str]", cast("dict[str, Any]", yaml.safe_load(shared.read_text()))["columns"])
    return {
        **body,
        "outputs": {**outputs, "columns": {**columns, **cast("dict[str, str]", outputs.get("columns") or {})}},
    }


def _load_one(path: Path) -> FacetSpec:
    raw = cast("object", yaml.safe_load(path.read_text()))
    if not isinstance(raw, dict):
        raise FacetSpecError(f"{path}: not a mapping")
    body = _with_shared_columns(path, cast("dict[str, Any]", raw))
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
    try:
        spec = FacetSpec.model_validate({**body, "spec_sha256": digest})
    except ValidationError as exc:
        first = exc.errors()[0]
        raise FacetSpecError(f"{path}: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}") from None
    if path.parent.name != spec.group or path.stem != spec.id:
        raise FacetSpecError(f"{path}: the file must be <group>/<id>.yaml = {spec.group}/{spec.id}.yaml")
    return spec


# Groups still declared in the document stream's own dialect and run by `jobs/document_facets.py`; they move onto this
# runner when that bootstrap is retired (per-source inputs and an ObjectStore-backed output are what it lacks).
BOOTSTRAP_GROUPS = frozenset({"documents"})
# Groups that run only when a request names them (the dossier's model-read facets): a run of "all facets", as the
# scheduled edition chain makes, never includes them, so nothing scheduled calls the model (owner, 2026-12-22).
REQUEST_GROUPS = frozenset({"dossier"})


def load_facets(directory: Path) -> dict[str, FacetSpec]:
    """Every `<group>/<name>.yaml` under `directory`, keyed by `group/name`."""
    specs: dict[str, FacetSpec] = {}
    for path in sorted(directory.glob("*/*.yaml")):
        if path.parent.name.startswith("_") or path.parent.name in BOOTSTRAP_GROUPS:
            continue
        spec = _load_one(path)
        specs[spec.facet_id] = spec
    return specs


def order(specs: dict[str, FacetSpec]) -> list[FacetSpec]:
    """Dependencies first (a stable topological order). Raises on an unknown dependency or a cycle."""
    deps: dict[str, set[str]] = {}
    for fid, spec in specs.items():
        needs = set(spec.depends_on) | {b.facet for b in spec.inputs if b.facet}
        unknown = needs - specs.keys()
        if unknown:
            raise FacetSpecError(f"{fid}: depends on unknown facets {sorted(unknown)}")
        undeclared = {b.facet for b in spec.inputs if b.facet} - set(spec.depends_on)
        if undeclared:
            raise FacetSpecError(f"{fid}: reads facets {sorted(undeclared)} that it does not list in depends_on")
        deps[fid] = needs
    done: list[str] = []
    remaining = dict(deps)
    while remaining:
        ready = sorted(f for f, d in remaining.items() if d <= set(done))
        if not ready:
            raise FacetSpecError(f"a cycle among facets {sorted(remaining)}")
        done += ready
        for f in ready:
            del remaining[f]
    return [specs[f] for f in done]
