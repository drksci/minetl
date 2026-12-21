"""Mapping format 2 (SPEC-MODEL 6): parse, resolve templates, validate against staged schemas and the registry.

A format-1 file (`fields`, `maps`, `constants`) is not read here: it keeps running through `transform`.
"""

from __future__ import annotations

import copy
import pathlib
import re
from typing import Iterable

import yaml

from .. import config
from . import crosswalk
from .registry import Registry

DISPOSITIONS = ("key", "map", "part_of", "relate", "text", "exclude")
TABLE_DISPOSITIONS = ("map", "staged_only", "exclude")
EXCLUDE_REASONS = (
    "system_id",
    "projection_of",
    "repeated_from",
    "code_of",
    "duplicate_of",
    "constant",
    "empty",
    "geometry_metric",
    "not_published",
)
ADDED_COLUMNS = (
    "_row",
    "_ord",
    "_geometry",
    "_crs",
    "_lon",
    "_lat",
)  # columns staging adds; they are not the publisher's
GEOMETRY_COLUMN = "shape"
ROW_KIND_ENTITY = {"site": "site", "working": "working", "activity": "activity", "measure": "measure", "place": "place"}


class MappingError(ValueError):
    pass


def mappings_dir(root: pathlib.Path | None = None) -> pathlib.Path:
    return (pathlib.Path(root) if root else config.CATALOG) / "mappings"


def is_format2(path: pathlib.Path) -> bool:
    return (yaml.safe_load(path.read_text()) or {}).get("format") == 2


def table_key(staged_table_id: str) -> str:
    """The last segment of a staged table id (an Access table is `<file>/<table>`, a service table its layer id)."""
    return str(staged_table_id).rsplit("/", 1)[-1]


class Mapping:
    """A resolved format-2 mapping: `tables[key]` are specs with templates applied."""

    def __init__(self, raw: dict, path: str = ""):
        self.raw = raw
        self.path = path
        self.product: str = raw["product"]
        self.version: int = raw["mapping_version"]
        self.jurisdiction: str = raw.get("jurisdiction", "")
        self.release: dict = raw.get("release") or {}
        self.namespaces: dict = raw.get("namespaces") or {}
        self.crosswalks: dict[str, str] = raw.get("crosswalks") or {}
        self.defaults: dict = raw.get("defaults") or {}
        self.units: dict = raw.get("units") or {}
        self.joins: list = raw.get("joins") or []
        self.overlap: list = raw.get("overlap") or []
        self.templates: dict = raw.get("templates") or {}
        self.tables: dict[str, dict] = {}
        for tid, spec in (raw.get("tables") or {}).items():
            self.tables[str(tid)] = self._resolve(str(tid), spec or {})

    def _resolve(self, tid: str, spec: dict) -> dict:
        spec = copy.deepcopy(spec)
        use = spec.pop("use", None)
        if not use:
            return spec
        if use not in self.templates:
            raise MappingError(f"{self.product} table {tid}: template {use!r} does not exist")
        out = copy.deepcopy(self.templates[use])
        cols = out.get("columns", {})
        cols.update(spec.pop("columns", {}) or {})
        out.update(spec)
        out["columns"] = cols
        out["use"] = use
        return out

    def table_for(self, staged_table_id: str) -> dict | None:
        return self.tables.get(table_key(staged_table_id))

    def spec_for(self, staged_table_id: str) -> tuple[str, dict]:
        k = table_key(staged_table_id)
        if k not in self.tables:
            raise MappingError(f"{self.product}: no disposition for staged table {staged_table_id!r}")
        return k, self.tables[k]

    def crosswalk_stem(self, local: str) -> str:
        try:
            return self.crosswalks[local]
        except KeyError:
            raise MappingError(f"{self.product}: crosswalk {local!r} is not declared") from None


def line_disposition(line: dict) -> list[str]:
    return [d for d in DISPOSITIONS if d in line]


def load(product: str, root: pathlib.Path | None = None) -> Mapping:
    path = mappings_dir(root) / f"{product}.yaml"
    raw = yaml.safe_load(path.read_text())
    if raw.get("format") != 2:
        raise MappingError(f"{path.name} is not a format-2 mapping")
    return Mapping(raw, str(path))


def format2_products(root: pathlib.Path | None = None) -> list[str]:
    return sorted(p.stem for p in mappings_dir(root).glob("*.yaml") if is_format2(p))


# ---------------------------------------------------------------------------------------------------------------
# validation


def _refs(obj, key: str) -> Iterable:
    """Every value of `key` anywhere in a nested structure (a line's `crosswalk`, `rule`, `size_crosswalk` ...)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                yield v
            yield from _refs(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from _refs(v, key)


def staged_columns(columns: list[str]) -> list[str]:
    """The publisher's columns of a staged table: without the added ones and the `<name>__raw` misfit siblings."""
    return [c for c in columns if c not in ADDED_COLUMNS and not c.endswith("__raw")]


def validate(m: Mapping, staged: dict[str, list[str]] | None, reg: Registry) -> list[str]:
    """Problems of a mapping against the registry and (when given) the staged schemas: {staged table id: column names}.

    Exactly one disposition per staged column, a disposition for every staged table, excluded reasons from the closed
    list, crosswalks and rules resolvable, attributes in the registry."""
    out: list[str] = []
    p = m.product
    for local, stem in m.crosswalks.items():
        try:
            crosswalk.load(stem)
        except FileNotFoundError:
            out.append(f"{p}: crosswalk {local} -> {stem}: no such file")
    for tid, spec in m.tables.items():
        disp = spec.get("disposition")
        if disp not in TABLE_DISPOSITIONS:
            out.append(f"{p} {tid}: disposition {disp!r}")
            continue
        if disp != "map":
            if not spec.get("reason"):
                out.append(f"{p} {tid}: {disp} needs a reason")
            if spec.get("columns"):
                out.append(f"{p} {tid}: {disp} has columns")
            continue
        for c in spec.get("checks") or []:
            if c not in reg.rules:
                out.append(f"{p} {tid}: check {c} does not exist")
        for local, line in (spec.get("columns") or {}).items():
            if not isinstance(line, dict) or len(line_disposition(line)) != 1:
                out.append(
                    f"{p} {tid}.{local}: needs exactly one disposition, has {line_disposition(line) if isinstance(line, dict) else line!r}"
                )
                continue
            if "exclude" in line:
                reason = (line["exclude"] or {}).get("reason")
                if reason not in EXCLUDE_REASONS:
                    out.append(f"{p} {tid}.{local}: exclude reason {reason!r}")
            for name in _refs(line, "crosswalk"):
                if isinstance(name, str) and name not in m.crosswalks:
                    out.append(f"{p} {tid}.{local}: crosswalk {name!r} is not declared")
            for name in _refs(line, "size_crosswalk"):
                if isinstance(name, str) and name not in m.crosswalks:
                    out.append(f"{p} {tid}.{local}: crosswalk {name!r} is not declared")
            for name in _refs(line, "rule"):
                if isinstance(name, str) and name not in reg.rules:
                    out.append(f"{p} {tid}.{local}: rule {name!r} does not exist")
            part = line.get("part_of")
            if part is not None:
                for target in [part] if isinstance(part, str) else part:
                    if target not in spec["columns"]:
                        out.append(f"{p} {tid}.{local}: part_of {target!r} is not a column of the table")
    if staged is not None:
        by_key: dict[str, list[str]] = {}
        for tid in staged:
            by_key.setdefault(table_key(tid), []).append(tid)
        for k, tids in by_key.items():
            if len(tids) > 1:
                out.append(f"{p}: staged tables {sorted(tids)} share the last segment {k!r}")
        for k, tids in by_key.items():
            if k not in m.tables:
                out.append(f"{p}: staged table {tids[0]!r} has no disposition")
        for k in m.tables:
            if k not in by_key:
                out.append(f"{p}: mapping table {k!r} is not staged")
        for k, tids in by_key.items():
            spec = m.tables.get(k)
            if not spec or spec.get("disposition") != "map" or len(tids) != 1:
                continue
            have = staged_columns(staged[tids[0]])
            if "_geometry" in staged[tids[0]]:
                have.append(
                    GEOMETRY_COLUMN
                )  # the layer's geometry field: staged as `_geometry`, named `shape` by the mappings
            declared = list((spec.get("columns") or {}).keys())
            for c in have:
                if c not in declared:
                    out.append(f"{p} {k}: staged column {c!r} has no disposition")
            for c in declared:
                if c not in have:
                    out.append(f"{p} {k}: mapped column {c!r} is not in the staged table")
    return out
