"""Paths and catalogue loading. Everything is relative to the repo root."""
from __future__ import annotations

import json
import os
import pathlib

import yaml

ROOT = pathlib.Path(os.environ.get("AMA_ROOT", pathlib.Path(__file__).resolve().parents[2]))
CATALOG = ROOT / "catalog"
RAW = ROOT / "raw"  # git-ignored mirror, rebuilt by `ama.fetch`
DATA = ROOT / "data"  # committed Parquet + manifests
MANIFESTS = DATA / "manifests"


def sources() -> dict[str, dict]:
    """All sources from catalog/sources/<country>.yaml, keyed by globally unique id."""
    out: dict[str, dict] = {}
    for path in sorted((CATALOG / "sources").glob("*.yaml")):
        for sid, src in (yaml.safe_load(path.read_text()) or {}).items():
            if sid in out:
                raise ValueError(f"duplicate source id {sid}")
            if not sid.startswith(path.stem + "_") or src.get("country") != path.stem.upper():
                raise ValueError(f"{sid}: id and country must match the file {path.name}")
            out[sid] = src
    return out


def countries() -> dict[str, dict]:
    return yaml.safe_load((CATALOG / "countries.yaml").read_text())


def ontology(name: str | None = None) -> dict:
    """The universe of discourse: catalog/ontology/<name>.yaml, or all of them by name."""
    if name is not None:
        return yaml.safe_load((CATALOG / "ontology" / f"{name}.yaml").read_text())
    return {p.stem: yaml.safe_load(p.read_text()) for p in sorted((CATALOG / "ontology").glob("*.yaml"))}


def mapping(source_id: str) -> dict:
    return yaml.safe_load((CATALOG / "mappings" / f"{source_id}.yaml").read_text())


def manifest(source_id: str) -> dict | None:
    p = MANIFESTS / f"{source_id}.json"
    return json.loads(p.read_text()) if p.exists() else None
