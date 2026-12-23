"""The `ckan` connector kind: a CKAN catalogue (the GSQ Open Data Portal, data.qld.gov.au, any CKAN 2.x) read by
`package_search`.

One connector serves every CKAN portal; a source entry names the portal in `url`, the query and the CKAN keys that
feed each
column in `options` (PLATFORM 3.1, 3.2). `pages()` are the package JSON exactly as served (raw), paged by keyset
(`sort=id asc`,
`id:{last TO *}`), so a catalogue of any size is read without deep offsets; `decode()` turns them into two source-layer
tables, `documents` (one row per record) and `document_files` (one per listed file, with every URL it can be fetched
from).
Metadata only: no row holds bytes. Classification and linking are facets, not decoded here."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping
from datetime import date, datetime
from typing import Any, cast

import pyarrow as pa
import shapely
from pydantic import BaseModel, ConfigDict

from minetl.connectors.ports import (
    ConnectorContext,
    ConnectorSpec,
    FilteredOptions,
    Page,
    PageCache,
    PagedOptions,
    Probe,
)
from minetl.connectors.kind import PointsAt, Traits
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient
from minetl.core.ids import document_urn

JSON = "application/json"
_UNITS = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}

DOCUMENT_SCHEMA = pa.schema(
    [
        ("urn", pa.string()),
        ("source_id", pa.string()),
        ("native_id", pa.string()),
        ("title", pa.string()),
        ("notes", pa.string()),
        ("record_type", pa.string()),
        ("publisher_type", pa.string()),
        ("owner", pa.string()),
        ("permits", pa.list_(pa.string())),
        ("commodities", pa.list_(pa.string())),
        ("start_date", pa.date32()),
        ("end_date", pa.date32()),
        ("open_file_date", pa.date32()),
        ("modified_at", pa.string()),
        ("landing_url", pa.string()),
        ("licence", pa.string()),
        ("licence_url", pa.string()),
        ("is_open", pa.bool_()),
        ("bbox", pa.list_(pa.float64())),
        # the publisher's shape as published: no repair, no reprojection, the CRS only as it states it
        ("geometry_wkb", pa.binary()),
        ("geometry_field", pa.string()),  # the CKAN key it came from: the first present of `fields.record.footprint`
        ("crs", pa.string()),
        ("geometry_missing", pa.string()),  # `invalid`: a shape was published and could not be read
        ("was_generated_by", pa.list_(pa.string())),
        ("map_series", pa.list_(pa.string())),
        ("file_count", pa.int64()),
    ]
)
FILE_SCHEMA = pa.schema(
    [
        ("urn", pa.string()),
        ("document_urn", pa.string()),
        ("source_id", pa.string()),
        ("file_id", pa.string()),
        ("name", pa.string()),
        ("format", pa.string()),
        ("size_bytes", pa.int64()),
        ("modified_at", pa.string()),  # when the publisher last changed the file: with the size, its change marker
        ("urls", pa.list_(pa.string())),
        ("is_open", pa.bool_()),
    ]
)
TABLES = {"documents": ("urn",), "document_files": ("urn",)}  # name -> key columns (upsert keys)


class Split(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    split: str | None = None  # a delimiter: one text value to a list
    split_list: str | None = None  # `tail`: a list of URIs to the last path segment of each


class Fields(BaseModel):
    """Which CKAN keys feed which column: first present wins. `landing` is a template over `{base}`, `{id}` and
    `{name}`."""

    model_config = ConfigDict(frozen=True)

    record: Mapping[str, list[str] | Split | str]
    file: Mapping[str, list[str]]


class CkanOptions(PagedOptions, FilteredOptions):
    q: str = "*:*"
    page_size: int = 100  # sent as `rows`; `where` is sent as `fq`
    extra: Mapping[str, str] = {}  # portal extension parameters, e.g. ext_bbox on the GSQ portal
    fields: Fields


def _body(raw: bytes) -> dict[str, Any]:
    try:
        data = cast("object", json.loads(raw))
    except ValueError:
        raise TransientError(f"CKAN response is not JSON ({len(raw)} bytes)") from None
    if not isinstance(data, dict) or not cast("dict[str, Any]", data).get("success"):
        raise ChangedShapeError("CKAN response has no `success: true`")
    result = cast("dict[str, Any]", data).get("result")
    if not isinstance(result, dict):
        raise ChangedShapeError("CKAN response has no `result` object")
    return cast("dict[str, Any]", result)


@connector("ckan")
class CkanConnector:
    """Implements `connectors.ports.Connector` for one portal query."""

    traits = Traits(points_at=PointsAt.RECORD, part_option="where")
    Options = CkanOptions

    def __init__(self, spec: ConnectorSpec, options: CkanOptions, context: ConnectorContext) -> None:
        self.source_id, self._base, self._o = spec.source_id, spec.url.rstrip("/"), options
        self._http: HttpClient = context.http
        self.cache: PageCache | None = None
        self._count: int | None = None

    @property
    def state(self) -> Mapping[str, Any]:
        return {}

    def row_key(self, table: str) -> str | None:
        return "urn"

    def _search(self, fq: str | None, **params: str | int) -> bytes:
        query: dict[str, str | int] = {"q": self._o.q, **self._o.extra, **params}
        if fq:
            query["fq"] = fq
        return self._http.get(f"{self._base}/api/3/action/package_search", query).body

    def count(self) -> int | None:
        if self._count is None:
            value = _body(self._search(self._o.where, rows=0)).get("count")
            if not isinstance(value, int):
                raise ChangedShapeError("package_search gave no integer `count`")
            self._count = value
        return self._count

    def probe(self) -> Probe:
        newest = _body(self._search(self._o.where, rows=1, sort="metadata_modified desc", fl="metadata_modified"))
        results = cast("list[dict[str, Any]]", newest.get("results") or [])
        stamp = str(results[0].get("metadata_modified")) if results else None
        modified = datetime.fromisoformat(stamp) if stamp and stamp != "None" else None
        fingerprint = f"count={self.count()};modified={stamp}"
        return Probe(fingerprint=fingerprint, modified_at=modified, strong=modified is not None)  # a count is weak

    def pages(self) -> Iterator[Page]:
        """Keyset paging: each page asks for ids after the last one seen, so the cost of a page does not grow with
        its depth."""
        last: str | None = None
        index = 0
        while True:
            key = f"page-{index:06d}"
            body = self.cache.get(key) if self.cache else None
            if body is None:
                fq = " AND ".join(x for x in (self._o.where, f'id:{{"{last}" TO *}}' if last else None) if x) or None
                body = self._search(fq, rows=self._o.page_size, sort="id asc")
                _body(body)
                if self.cache:
                    self.cache.put(key, body)
            results = cast("list[dict[str, Any]]", _body(body).get("results") or [])
            if not results:
                return
            yield Page(index=index, body=body, media_type=JSON)
            index += 1
            last = str(results[-1]["id"])
            if len(results) < self._o.page_size:
                return

    # -- decode -----------------------------------------------------------------------------------------------------

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        docs: list[dict[str, Any]] = []
        files: list[dict[str, Any]] = []
        for page in pages:
            for package in cast("list[dict[str, Any]]", _body(page.body).get("results") or []):
                d, f = self._map(package)
                docs.append(d)
                files.extend(f)
        return {
            "documents": pa.Table.from_pylist(docs, schema=DOCUMENT_SCHEMA),
            "document_files": pa.Table.from_pylist(files, schema=FILE_SCHEMA),
        }

    def _field(self, package: dict[str, Any], name: str) -> Any:
        spec = self._o.fields.record.get(name)
        if spec is None:
            return None
        if isinstance(spec, Split):
            raw = package.get(spec.key)
            if raw in (None, "", []):
                return []
            if spec.split_list == "tail":
                return [str(v).rsplit("/", 1)[-1] for v in cast("list[Any]", raw)]
            return [p.strip() for p in str(raw).split(spec.split or ",") if p.strip()]
        keys = [spec] if isinstance(spec, str) else spec
        return _pick(package, keys)

    def _map(self, package: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        native = str(self._field(package, "native_id"))
        urn = str(document_urn(self.source_id, native))
        fmap = self._o.fields.file
        files: list[dict[str, Any]] = []
        for r in (
            r
            for r in cast("list[dict[str, Any]]", package.get("resources") or [])
            if r.get("state", "active") == "active"
        ):
            file_id = str(_pick(r, fmap["file_id"]) or f"f{len(files) + 1}")
            fmt = _pick(r, fmap["format"])
            files.append(
                {
                    "urn": str(document_urn(self.source_id, native, file_id)),
                    "document_urn": urn,
                    "source_id": self.source_id,
                    "file_id": file_id,
                    "name": str(_pick(r, fmap["name"]) or file_id),
                    "format": str(fmt).lower() if fmt else None,
                    "size_bytes": _size(_pick(r, fmap["size"])),
                    "modified_at": _pick(r, fmap.get("modified_at", [])),
                    "is_open": bool(package.get("isopen", False)),
                    "urls": list(dict.fromkeys(str(r[k]) for k in fmap["urls"] if r.get(k))),
                }
            )
        template = self._o.fields.record.get("landing")
        landing = (
            str(template).format(base=self._base, id=package.get("id", ""), name=package.get("name", ""))
            if template
            else None
        )
        code = str(self._field(package, "publisher_type") or "").rsplit("/", 1)[-1]
        spec = self._o.fields.record.get("footprint")
        keys = [spec] if isinstance(spec, str) else cast("list[str]", spec or [])
        footprint = next((k for k in keys if _pick(package, [k]) is not None), None)
        shape, crs, missing = _geometry(package[footprint] if footprint else None)
        doc: dict[str, Any] = {
            "urn": urn,
            "source_id": self.source_id,
            "native_id": native,
            "title": str(self._field(package, "title") or native),
            "notes": self._field(package, "notes"),
            "record_type": self._field(package, "record_type"),
            "publisher_type": code or None,
            "owner": self._field(package, "owner"),
            "permits": self._field(package, "permits") or [],
            "commodities": self._field(package, "commodities") or [],
            "start_date": _date(self._field(package, "start_date")),
            "end_date": _date(self._field(package, "end_date")),
            "open_file_date": _date(self._field(package, "open_file_date")),
            "modified_at": self._field(package, "modified_at"),
            "landing_url": landing,
            "licence": self._field(package, "licence"),
            "licence_url": self._field(package, "licence_url"),
            "is_open": bool(self._field(package, "is_open")),
            "bbox": list(shape.bounds) if shape is not None else None,
            "geometry_wkb": None if shape is None else shapely.to_wkb(shape),
            "geometry_field": None if shape is None else footprint,
            "crs": crs,
            "geometry_missing": missing,
            "was_generated_by": _strings(self._field(package, "was_generated_by")),
            "map_series": _strings(self._field(package, "map_series")),
            "file_count": len(files),
        }
        return doc, files


def _pick(data: dict[str, Any], keys: list[str]) -> Any:
    for key in keys:
        value = data.get(key)
        if value not in (None, "", [], "None"):
            return value
    return None


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _size(text: object) -> int | None:
    """Bytes from CKAN's own `size` number, or from a portal's text such as "1.47 MB"."""
    if isinstance(text, int):
        return text
    parts = str(text).split() if text not in (None, "", "None") else []
    if len(parts) != 2 or parts[1].upper() not in _UNITS:
        return None
    try:
        return int(float(parts[0].replace(",", "")) * _UNITS[parts[1].upper()])
    except ValueError:
        return None


def _strings(value: object) -> list[str]:
    if value is None:
        return []
    return [str(v) for v in cast("list[Any]", value)] if isinstance(value, list) else [str(value)]


def _geometry(text: object) -> tuple[Any, str | None, str | None]:
    """A GeoJSON text as (shape, the CRS it names, why there is none). Bad or empty geometry is a null and a reason,
    never a failed page."""
    if not text:
        return None, None, None
    try:
        data = cast("dict[str, Any]", json.loads(str(text)))
        crs = cast("dict[str, Any]", (data.get("crs") or {}).get("properties") or {}).get("name")
        shape: Any = shapely.from_geojson(json.dumps(data), on_invalid="ignore")
    except (ValueError, AttributeError, TypeError):
        return None, None, "invalid"
    if shape is None or shape.is_empty:
        return None, crs, "invalid"
    return shape, crs, None
