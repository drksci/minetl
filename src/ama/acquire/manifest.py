"""Manifests (SPEC-INGEST 4.5): `data/manifests/products/<product>.json`, the pin and the audit in git.

Deterministic (sorted keys, no run times) and rewritten only when the content changes, so an unchanged
publisher gives no git diff. Shape: see `new` below and docs/handoffs/2026-12-13-l1-evidence.md."""

from __future__ import annotations

import json
import pathlib

from .. import config

DIR = config.MANIFESTS / "products"


def path_of(product: str, root: pathlib.Path | None = None) -> pathlib.Path:
    return (root or DIR) / f"{product}.json"


def load(product: str, root: pathlib.Path | None = None) -> dict | None:
    p = path_of(product, root)
    return json.loads(p.read_text()) if p.exists() else None


def new(product: str, p: dict) -> dict:
    return {
        "product": product,
        "adapter": p["adapter"],
        "family": p["family"],
        "url": p["url"],
        "status": "complete",
        "discovered": {},
        "tables": {},
        "failed": {},
        "missing": {},
    }


def dumps(doc: dict) -> str:
    return json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def save(doc: dict, root: pathlib.Path | None = None) -> bool:
    """Write the manifest when it differs from the file on disk. True when it changed."""
    p = path_of(doc["product"], root)
    text = dumps(doc)
    if p.exists() and p.read_text() == text:
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return True
