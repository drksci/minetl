"""The only place that reads L1's product manifest (`data/manifests/products/<product>.json`).

If L1's real manifest differs in detail from the contract this was built against, change this module.

    {"product", "adapter",
     "tables": {<table id>: {"name", "objects": [sha256...], "rows", "publisher_rows",
                             "fields": [{"name", "type"}...], "geometry_type", "crs",
                             "access_step", "fetched_at"}},
     "originals": [{"sha256", "ext", "bytes", "name"}],
     "excluded": {<table id>: reason}}

Optional keys this layer uses when present: per table `key` (declared composite or single key
columns), `count_mismatch_reason`, `partial`; per product `relationships` (declared ones).
"""
from __future__ import annotations

import dataclasses
import json
import re

from . import Context, canonical, sha256_hex


@dataclasses.dataclass(frozen=True)
class Unit:
    """One piece of evidence to stage: a service table's objects, or one original file."""

    product: str
    kind: str  # "service" | "original"
    key: str  # 16 hex characters of the hash of the object hashes
    objects: tuple[str, ...]
    table: str | None = None  # service: the table id
    name: str | None = None
    ext: str | None = None  # original: file extension without the dot
    original_name: str | None = None
    fields: tuple[tuple[str, str], ...] = ()  # declared (name, type), publisher's order
    geometry_type: str | None = None
    crs: str | None = None
    publisher_rows: int | None = None
    rows: int | None = None
    key_columns: tuple[str, ...] = ()
    table_prefix: str = ""  # original: prefixed to the table ids it yields, when a product has several originals
    reason: str | None = None  # written reason a count differs (count_mismatch_reason) or "budget_reached"

    def uris(self) -> list[str]:
        if self.kind == "service":
            return [f"ama://evidence/{self.product}/{self.table}/{h}.ndjson.zst" for h in self.objects]
        return [f"ama://evidence/{self.product}/{self.objects[0]}.{self.ext}"]

    def to_json(self) -> str:
        return canonical(dataclasses.asdict(self)).decode()

    @staticmethod
    def from_json(text: str) -> "Unit":
        d = json.loads(text)
        d["objects"] = tuple(d["objects"])
        d["fields"] = tuple(tuple(f) for f in d["fields"])
        d["key_columns"] = tuple(d["key_columns"])
        return Unit(**d)


def products(ctx: Context) -> list[str]:
    d = ctx.products_dir()
    return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []


def read(ctx: Context, product: str) -> dict:
    return json.loads((ctx.products_dir() / f"{product}.json").read_text())


def normalise_crs(crs) -> str | None:
    """`EPSG:n` for anything that names an EPSG code (4326, "4326", "EPSG:4326", {"wkid": 4326}); else the text."""
    if crs in (None, "", 0):
        return None
    if isinstance(crs, dict):
        crs = crs.get("latestWkid") or crs.get("wkid") or crs.get("code") or json.dumps(crs, sort_keys=True)
    text = str(crs)
    if re.fullmatch(r"\d{4,6}", text):
        return f"EPSG:{text}"
    m = re.search(r"EPSG[:/]+(?:\d+(?:\.\d+)?/)?(\d{4,6})\s*$", text, re.I)
    return f"EPSG:{m.group(1)}" if m else text


def _fields(raw) -> tuple[tuple[str, str], ...]:
    if isinstance(raw, dict):
        return tuple((str(k), str(v)) for k, v in raw.items())
    return tuple((str(f["name"]), str(f.get("type", ""))) for f in raw or [])


def units(manifest: dict) -> list[Unit]:
    product = manifest["product"]
    out: list[Unit] = []
    for tid in sorted(manifest.get("tables") or {}):
        t = manifest["tables"][tid]
        objs = tuple(t.get("objects") or ())
        if not objs:
            continue
        key = t.get("key") or ()
        out.append(Unit(
            product=product, kind="service", key=sha256_hex("|".join(objs).encode())[:16], objects=objs,
            table=tid, name=t.get("name") or tid, fields=_fields(t.get("fields")),
            geometry_type=t.get("geometry_type"), crs=normalise_crs(t.get("crs")),
            publisher_rows=t.get("publisher_rows"), rows=t.get("rows"),
            key_columns=(key,) if isinstance(key, str) else tuple(key),
            reason=t.get("count_mismatch_reason") or ("budget_reached" if t.get("partial") else None),
        ))
    originals = manifest.get("originals") or []
    for o in originals:
        out.append(Unit(
            product=product, kind="original", key=o["sha256"][:16], objects=(o["sha256"],),
            ext=o["ext"].lstrip("."), original_name=o.get("name"),
            table_prefix=f'{o.get("name") or o["sha256"][:12]}::' if len(originals) > 1 else "",
        ))
    return out


def excluded(manifest: dict) -> dict[str, str]:
    return {str(k): str(v) for k, v in sorted((manifest.get("excluded") or {}).items())}


def declared_relationships(manifest: dict) -> list[dict]:
    """[{"name", "origin": "<table>.<column>", "destination": "<table>.<column>", "cardinality"?}]"""
    return [dict(r) for r in manifest.get("relationships") or []]
