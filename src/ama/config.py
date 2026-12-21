"""Paths and catalogue loading. Everything is relative to the repo root."""

from __future__ import annotations

import json
import os
import pathlib
import ssl
from urllib.parse import urlsplit

import yaml

ROOT = pathlib.Path(os.environ.get("AMA_ROOT", pathlib.Path(__file__).resolve().parents[2]))
CATALOG = ROOT / "catalog"
RAW = ROOT / "raw"  # git-ignored mirror, rebuilt by `ama.fetch`
DATA = ROOT / "data"  # committed Parquet + manifests
MANIFESTS = DATA / "manifests"


def all_sources() -> dict[str, dict]:
    """Every source of every entity from catalog/sources/<country>.yaml, keyed by globally unique id."""
    out: dict[str, dict] = {}
    for path in sorted((CATALOG / "sources").glob("*.yaml")):
        for sid, src in (yaml.safe_load(path.read_text()) or {}).items():
            if sid in out:
                raise ValueError(f"duplicate source id {sid}")
            if not sid.startswith(path.stem + "_") or src.get("country") != path.stem.upper():
                raise ValueError(f"{sid}: id and country must match the file {path.name}")
            out[sid] = src
    return out


def entity(src: dict) -> str:
    return src.get("entity", "site")


def sources() -> dict[str, dict]:
    """The site sources (`entity: site`, the default): what resolution and the site data contract see."""
    return {sid: s for sid, s in all_sources().items() if entity(s) == "site"}


def feature_sources() -> dict[str, dict]:
    """The `entity: feature` sources (SPEC section 9): workings and hazards that link to sites."""
    return {sid: s for sid, s in all_sources().items() if entity(s) == "feature"}


def silver_dir(source_id: str) -> pathlib.Path:
    """Where a source's silver Parquet lives: features have their own schema and layer directory,
    so a glob over data/silver (the site layer) never meets a feature file."""
    layer = "silver_features" if entity(all_sources()[source_id]) == "feature" else "silver"
    return DATA / layer / source_id


def countries() -> dict[str, dict]:
    return yaml.safe_load((CATALOG / "countries.yaml").read_text())


NOT_VOCABULARIES = (
    "attributes",
    "derivations",
)  # the registry and the rules sit in catalog/ontology but are not vocabularies


def ontology(name: str | None = None) -> dict:
    """The universe of discourse: catalog/ontology/<name>.yaml, or all of them by name."""
    if name is not None:
        return yaml.safe_load((CATALOG / "ontology" / f"{name}.yaml").read_text())
    return {
        p.stem: yaml.safe_load(p.read_text())
        for p in sorted((CATALOG / "ontology").glob("*.yaml"))
        if p.stem not in NOT_VOCABULARIES
    }


def mapping_path(source_id: str) -> pathlib.Path:
    """A source's format-1 mapping: catalog/mappings/<id>.yaml, or the file its catalogue entry names in `mapping:`
    (when that path is a product's format-2 mapping, e.g. au_qld_minocc_db)."""
    name = (all_sources().get(source_id) or {}).get("mapping")
    return CATALOG / "mappings" / (name or f"{source_id}.yaml")


def mapping(source_id: str) -> dict:
    return yaml.safe_load(mapping_path(source_id).read_text())


def manifest(source_id: str) -> dict | None:
    p = MANIFESTS / f"{source_id}.json"
    return json.loads(p.read_text()) if p.exists() else None


def extra_cas(host: str) -> list[pathlib.Path]:
    """Intermediate certificates pinned for exactly this host (catalog/certs/hosts.yaml)."""
    path = CATALOG / "certs" / "hosts.yaml"
    if not path.exists():
        return []
    files = (yaml.safe_load(path.read_text()) or {}).get(host.lower()) or []
    return [CATALOG / "certs" / f for f in files]


def tls_context(url: str) -> ssl.SSLContext | None:
    """None for every host without a pinned intermediate (urllib then uses its verified default).
    For a pinned host: the system roots plus that host's intermediates. Verification stays on:
    hostname check, chain to a system root. A pinned file is never trusted for any other host."""
    extras = extra_cas(urlsplit(url).hostname or "")
    if not extras:
        return None
    ctx = ssl.create_default_context()
    for f in extras:
        ctx.load_verify_locations(cafile=str(f))
    return ctx
