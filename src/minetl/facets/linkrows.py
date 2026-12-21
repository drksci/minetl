"""The rows of a discovery link table (`facets/_schemas/links.yaml`) and the helpers every linking executor shares."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import pyarrow as pa

from minetl.core.errors import FacetFailedError

LINK_COLUMNS = (
    "site_id", "source_id", "record_kind", "record_id", "title", "url",
    "link_method", "link_level", "confidence", "evidence", "distance_km",
)  # fmt: skip


def int_text(value: object) -> str | None:
    """`036271`, 36271 and 36271.0 are one key; other text stays as trimmed text (the publisher's own number)."""
    if value is None:
        return None
    text = str(value).strip()
    try:
        return str(int(float(text)))
    except ValueError:
        return text or None


def sites_by_key(sites: pa.Table, namespace: str) -> dict[str, list[str]]:
    """The registry's sites by their anchor key in one namespace (`site_namespace`, `site_key`): a source keyed by that
    publisher's numbers reaches only the sites anchored in them, never a site of another state with the same number."""
    out: dict[str, list[str]] = {}
    cols = sites.select(["site_id", "site_namespace", "site_key"]).to_pydict()
    for sid, ns, key in zip(cols["site_id"], cols["site_namespace"], cols["site_key"], strict=True):
        k = int_text(key)
        if k and ns == namespace:
            out.setdefault(k, []).append(str(sid))
    return out


class LinkRows:
    """Builds the links table in declared column order."""

    def __init__(self) -> None:
        self.cols: dict[str, list[Any]] = {c: [] for c in LINK_COLUMNS}

    def add(self, **values: Any) -> None:
        for c in LINK_COLUMNS:
            self.cols[c].append(values.get(c))

    def table(self) -> pa.Table:
        types = {"confidence": pa.float64(), "distance_km": pa.float64()}
        return pa.Table.from_pydict({c: pa.array(v, type=types.get(c, pa.string())) for c, v in self.cols.items()})


def fill_template(template: str | None, row: Mapping[str, Any]) -> str | None:
    if not template:
        return None
    try:
        return template.format_map({k: ("" if v is None else v) for k, v in row.items()})
    except KeyError as exc:
        raise FacetFailedError(f"template {template!r} names a column the records lack: {exc}") from None


_POINT = re.compile(r"Point\(\s*(-?[\d.]+)\s+(-?[\d.]+)\s*\)")


def wkt_point(value: object) -> tuple[float, float] | None:
    """`Point(145.2 -17.4)` (how Wikidata serves a coordinate) as (lon, lat); None for anything else."""
    m = _POINT.search(str(value or ""))
    return (float(m.group(1)), float(m.group(2))) if m else None
