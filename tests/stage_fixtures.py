"""Synthetic evidence for the stage tests: written through the Store, never read from the network."""

from __future__ import annotations

import json
import pathlib

import zstandard

from ama import store as store_mod
from ama.stage import Context, canonical, sha256_hex


def make_ctx(tmp: pathlib.Path, manifests: str = "manifests") -> Context:
    layers = {name: {"base": (tmp / name).resolve().as_uri()} for name in ("evidence", "stage", "profile")}
    return Context(store_mod.FsspecStore({"layers": layers}), tmp / manifests)


def put_service(ctx: Context, product: str, table: str, records: list[dict]) -> str:
    """Canonical NDJSON lines {"id","geometry","properties"} compressed with zstd; returns the object hash."""
    data = b"".join(canonical(r) + b"\n" for r in records)
    h = sha256_hex(data)
    ctx.store.write(
        f"ama://evidence/{product}/{table}/{h}.ndjson.zst", zstandard.ZstdCompressor(level=3).compress(data)
    )
    return h


def put_original(ctx: Context, product: str, data: bytes, ext: str) -> str:
    h = sha256_hex(data)
    ctx.store.write(f"ama://evidence/{product}/{h}.{ext}", data)
    return h


def rec(id_, props: dict, geometry: dict | None = None) -> dict:
    return {"id": id_, "geometry": geometry, "properties": props}


def point(x: float, y: float) -> dict:
    return {"type": "Point", "coordinates": [x, y]}


def write_manifest(
    ctx: Context,
    product: str,
    tables: dict | None = None,
    originals: list | None = None,
    excluded: dict | None = None,
    **extra,
) -> None:
    ctx.products_dir().mkdir(parents=True, exist_ok=True)
    m = {
        "product": product,
        "adapter": "test",
        "tables": tables or {},
        "originals": originals or [],
        "excluded": excluded or {},
        **extra,
    }
    (ctx.products_dir() / f"{product}.json").write_text(json.dumps(m, sort_keys=True, indent=1))


def table_entry(
    objects: list[str],
    rows: int,
    fields: list[tuple[str, str]] | None = None,
    publisher_rows: int | None = None,
    crs=None,
    **extra,
) -> dict:
    return {
        "name": "t",
        "objects": objects,
        "rows": rows,
        "publisher_rows": rows if publisher_rows is None else publisher_rows,
        "fields": [{"name": n, "type": t} for n, t in fields or []],
        "geometry_type": None,
        "crs": crs,
        "access_step": 1,
        "fetched_at": "2026-12-13T00:00:00Z",
        **extra,
    }
