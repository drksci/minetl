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
    return yaml.safe_load((CATALOG / "sources.yaml").read_text())


def mapping(source_id: str) -> dict:
    return yaml.safe_load((CATALOG / "mappings" / f"{source_id}.yaml").read_text())


def manifest(source_id: str) -> dict | None:
    p = MANIFESTS / f"{source_id}.json"
    return json.loads(p.read_text()) if p.exists() else None
