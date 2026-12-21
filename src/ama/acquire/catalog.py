"""Products (SPEC-INGEST 4.1): `catalog/products/<cc>.yaml`, one mapping of product id to product."""

from __future__ import annotations

import re

import yaml

from .. import config

ADAPTERS = ("arcgis_service", "wfs_service", "package")
FAMILIES = ("registry", "documents", "context")
LICENCE_FIELDS = (
    "licence",
    "licence_url",
    "attribution",
    "redistribute",
    "licence_evidence",
    "licence_statement",
    "licence_statement_url",
    "licence_checked",
    "licence_conditions",
)
REQUIRED = ("title", "publisher", "country", "admin1", "family", "adapter", "url", "cadence", "tables", "budget")
BUDGET_KEYS = ("requests", "bytes", "minutes")
CADENCE_DAYS = {"daily": 1, "weekly": 7, "monthly": 30}
PRODUCTS_DIR = config.CATALOG / "products"


class CatalogError(ValueError):
    pass


def safe_id(name: str) -> str:
    """A table id that is safe in an object path: the publisher's name with anything else than word characters,
    dot and dash replaced by an underscore (``erl:MineView`` -> ``erl_MineView``)."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(name))


def validate(pid: str, p: dict) -> dict:
    if not isinstance(p, dict):
        raise CatalogError(f"{pid}: a product is a mapping")
    if not re.fullmatch(r"[a-z]{2}_[a-z0-9]+_[a-z0-9_]+", pid):
        raise CatalogError(f"{pid}: id must look like <cc>_<region>_<name>")
    missing = [k for k in (*REQUIRED, *LICENCE_FIELDS) if k not in p]
    if missing:
        raise CatalogError(f"{pid}: missing {', '.join(missing)}")
    if p["adapter"] not in ADAPTERS:
        raise CatalogError(f"{pid}: unknown adapter {p['adapter']!r} (known: {', '.join(ADAPTERS)})")
    if p["family"] not in FAMILIES:
        raise CatalogError(f"{pid}: unknown family {p['family']!r}")
    if p["cadence"] not in CADENCE_DAYS:
        raise CatalogError(f"{pid}: cadence must be one of {', '.join(CADENCE_DAYS)}")
    if p["tables"] != "all" and not isinstance(p["tables"], list):
        raise CatalogError(f"{pid}: tables is `all` or a list of table ids")
    for k in BUDGET_KEYS:
        if not isinstance(p["budget"].get(k), int) or p["budget"][k] <= 0:
            raise CatalogError(f"{pid}: budget.{k} must be a positive integer")
    for table, reason in {**(p.get("exclude") or {}), **(p.get("count_mismatch_reason") or {})}.items():
        if not str(reason).strip():
            raise CatalogError(f"{pid}: {table} needs a written reason")
    if p["adapter"] == "package" and p.get("mode") in ("ckan_search", "dspace_search"):
        if not isinstance(p.get("searches"), dict) or not p["searches"]:
            raise CatalogError(f"{pid}: a search product needs `searches: {{table: {{fq|scope}}}}`")
        for name, spec in p["searches"].items():
            if not (spec or {}).get("fq" if p["mode"] == "ckan_search" else "scope"):
                raise CatalogError(f"{pid}: search {name} needs `{'fq' if p['mode'] == 'ckan_search' else 'scope'}`")
    if p["adapter"] == "package":
        pin = p.get("pin")
        if pin is not None and not (
            re.fullmatch(r"[0-9a-f]{64}", str(pin.get("sha256", ""))) and isinstance(pin.get("bytes"), int)
        ):
            raise CatalogError(f"{pid}: pin needs a sha256 and a size in bytes")
    return p


def load(path=None) -> dict[str, dict]:
    """Every product of every country file, validated, keyed by id."""
    out: dict[str, dict] = {}
    paths = [path] if path else sorted(PRODUCTS_DIR.glob("*.yaml"))
    for f in paths:
        for pid, p in (yaml.safe_load(f.read_text()) or {}).items():
            if pid.startswith("_"):  # anchors for shared licence blocks
                continue
            if pid in out:
                raise CatalogError(f"duplicate product id {pid}")
            if not pid.startswith(f.stem + "_"):
                raise CatalogError(f"{pid}: id must start with the file's country code {f.stem}_")
            out[pid] = {**validate(pid, p), "id": pid}
    return out


def max_age_days(p: dict) -> int:
    """A table whose publisher count and date are unchanged is re-fetched after this many days."""
    return int(p.get("max_age_days", 4 * CADENCE_DAYS[p["cadence"]]))
