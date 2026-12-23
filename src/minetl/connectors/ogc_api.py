"""The `ogc_api` connector kind: OGC API - Features collections read as GeoJSON pages.

`url` is one collection (`.../collections/<id>`), read as the table `data`; with `options.collections` it is the API's
root, and each collection named is a table of that name.

    collections: [a, b]   the collections of one API that make up the source
    page_size             features a page (`limit`)
    format: json          the `f` query parameter of the first request; null sends none

- the change marker: `numberMatched` of a one-feature request for each collection. A count can stay equal while rows
  change, so the fingerprint is weak; a service that gives no count is read once each cadence period.
- the pages: the first page of `items`, then the `next` link each page serves, on the same host only. Bodies are kept
  exactly as served.
- `parse()`: the columns of `wfs.py` (`feature_id`, every property, `geometry_wkb`); a numeric id is written as text,
  and a feature with no id has a null `feature_id`, so its table then has no row key.
  Geometry is the service's default, CRS84 (longitude, latitude), so an entry's `crs` is unset or EPSG:4326: asking for
  another geographic CRS would swap the axes.
"""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, cast

import pyarrow as pa

from minetl.connectors.kind import Ask, Body, Get, Paged, PointsAt, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import (
    ConnectorContext,
    ConnectorSpec,
    FormatOptions,
    PagedOptions,
    Probe,
)
from minetl.connectors.registry import connector
from minetl.connectors.wfs import FEATURE_ID, build_table
from minetl.core.errors import ChangedShapeError, OptionsError, TransientError

DATA = "data"
GEOJSON = "application/geo+json"


class OgcApiOptions(PagedOptions, FormatOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    collections: tuple[str, ...] = ()
    """The collections of one API that make up the source; none: the entry's address is one collection."""
    page_size: int = 1000
    """Features a page (`limit`)."""
    format: str | None = "json"
    """The `f` query parameter of the first request; null sends none."""


def _collection(body: bytes) -> dict[str, Any]:
    if body.lstrip()[:1] != b"{":
        raise ChangedShapeError(f"an OGC API page is not JSON: {body[:200]!r}")
    try:
        page = cast("dict[str, Any]", json.loads(body))
    except ValueError as exc:
        raise TransientError(f"an OGC API page is cut short: {exc}") from None
    if page.get("type") != "FeatureCollection" or not isinstance(page.get("features"), list):
        raise ChangedShapeError("an OGC API page is not a GeoJSON FeatureCollection")
    return page


def _next(page: dict[str, Any], url: str) -> str | None:
    """The `next` link of a page, resolved against the request; a link to another host is refused."""
    for link in cast("list[dict[str, Any]]", page.get("links") or []):
        if link.get("rel") == "next" and isinstance(link.get("href"), str):
            found = urllib.parse.urljoin(url, link["href"])
            if urllib.parse.urlsplit(found)[:2] != urllib.parse.urlsplit(url)[:2]:
                raise ChangedShapeError(f"the next page is on another host: {urllib.parse.urlsplit(found).netloc}")
            return found
    return None


@dataclass(frozen=True)
class _At:
    number: int
    seen: frozenset[str]  # the addresses asked for so far


@connector("ogc_api")
class OgcApiConnector(Paged):
    """The collections of one OGC API, each followed by the `next` link its pages serve."""

    traits = Traits(
        storage=(Storage.KEEP, Storage.NEVER),
        points_at=PointsAt.SERVER,
        layer_in_path=r"^(?P<server>.*)/collections/(?P<layer>[^/]+)(/items)?$",
        layers_option="collections",
        layer_path="/collections/{}",
        standard_crs="EPSG:4326",
    )
    Options = OgcApiOptions
    options: OgcApiOptions

    def __init__(self, spec: ConnectorSpec, options: OgcApiOptions, context: ConnectorContext) -> None:
        if spec.crs not in (None, "EPSG:4326"):
            raise OptionsError(f"{spec.source_id}: an ogc_api source is read in CRS84; leave crs unset, not {spec.crs}")
        super().__init__(spec, options, context)

    def _tables(self) -> list[tuple[str, str]]:
        """(table, address of its items)."""
        root = self.spec.url.rstrip("/")
        if not self.options.collections:
            return [(DATA, f"{root}/items")]
        return [(c, f"{root}/collections/{urllib.parse.quote(c)}/items") for c in self.options.collections]

    def _params(self, limit: int) -> dict[str, str | int]:
        params: dict[str, str | int] = {"limit": limit}
        if self.options.format:
            params["f"] = self.options.format
        return params

    def _matched(self, get: Get) -> list[int | None]:
        found: list[int | None] = []
        for _, url in self._tables():
            matched = _collection(get(Ask(url, self._params(1))).body).get("numberMatched")
            found.append(matched if isinstance(matched, int) else None)
        return found

    def mark(self, get: Get) -> Mapping[str, Probe]:
        counts = ",".join(f"{table}={n}" for (table, _), n in zip(self._tables(), self._matched(get), strict=True))
        return {DATA: Probe(fingerprint=f"count:{counts}", strong=False)}

    def total(self, get: Get) -> int | None:
        matched = self._matched(get)
        return None if None in matched else sum(n for n in matched if n is not None)

    def units(self, get: Get) -> Iterable[Unit]:
        for table, items in self._tables():
            ask = Ask(items, self._params(self.options.page_size))
            yield Unit(table, f"{table}-{0:06d}", ask, GEOJSON, cached=True, at=_At(0, frozenset({items})))

    def after(self, unit: Unit, body: bytes) -> Unit | None:
        page, at = _collection(body), cast("_At", unit.at)  # an error document is never kept
        following = _next(page, unit.ask.url)
        if following is None or not page["features"]:
            return None
        if following in at.seen:
            raise ChangedShapeError(f"the next link of {unit.table} leads back to a page already read")
        number = at.number + 1
        key = f"{unit.table}-{number:06d}"
        return replace(unit, key=key, ask=Ask(following), at=_At(number, at.seen | {following}))

    def key_column(self, table: str, parsed: pa.Table | None, bodies: Sequence[Body]) -> str | None:
        if parsed is None:
            return FEATURE_ID
        return None if parsed.column(0).null_count else parsed.column_names[0]

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        features: dict[str, list[dict[str, Any]]] = {}
        for body in bodies:
            rows = features.setdefault(body.table, [])
            data = body.data if isinstance(body.data, bytes) else body.data.read_bytes()
            rows.extend(cast("list[dict[str, Any]]", _collection(data)["features"]))
        return {table: build_table(rows, require_id=False) for table, rows in features.items()}
