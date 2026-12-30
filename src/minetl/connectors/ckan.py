"""The `ckan` connector kind: a CKAN catalogue (the GSQ Open Data Portal, data.qld.gov.au, any CKAN 2.x) read by
`package_search`.

One connector serves every CKAN portal; a source entry names the portal in `url`, the query and the CKAN keys that
feed each
column in `options` (PLATFORM 3.1, 3.2). The pages are the package JSON exactly as served (raw), paged by keyset
(`sort=id asc`,
`id:{last TO *}`), so a catalogue of any size is read without deep offsets; `parse()` turns them into two source-layer
tables, `documents` (one row per record) and `document_files` (one per listed file, with every URL it can be fetched
from).
Metadata only: no row holds bytes. Classification and linking are facets, not decoded here."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
import shapely
from pydantic import BaseModel, ConfigDict

from minetl.connectors.drive import json_answer
from minetl.connectors.kind import Ask, Body, Fetched, Get, Paged, PointsAt, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, JSON, ConnectorContext, ConnectorSpec, FilteredOptions, PagedOptions, Probe
from minetl.connectors.registry import connector
from minetl.core.arrow import added
from minetl.core.errors import ChangedShapeError
from minetl.core.ids import document_urn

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
        added("geometry_wkb", pa.binary()),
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
DOCUMENTS = "documents"  # the resources: a row a record, and a row a file of one
DOCUMENT_FILES = "document_files"
TABLES = {DOCUMENTS: ("urn",), DOCUMENT_FILES: ("urn",)}  # name -> key columns (upsert keys)


def file_marker(size_bytes: int | None, modified_at: str | None) -> str:
    """What changes when the publisher changes a file."""
    return f"{size_bytes}/{modified_at}"


class Split(BaseModel):
    model_config = ConfigDict(frozen=True, use_attribute_docstrings=True)

    key: str
    """The CKAN key read."""
    split: str | None = None
    """A delimiter: one text value to a list."""
    split_list: str | None = None
    """`tail`: a list of URIs to the last path segment of each."""


class Fields(BaseModel):
    """Which CKAN keys feed which column: first present wins. `landing` is a template over `{base}`, `{id}` and
    `{name}`."""

    model_config = ConfigDict(frozen=True, use_attribute_docstrings=True)

    record: Mapping[str, list[str] | Split | str]
    """A column of `documents` -> the CKAN keys of a package that feed it."""
    file: Mapping[str, list[str]]
    """A column of `document_files` -> the keys of a resource that feed it."""


class CkanOptions(PagedOptions, FilteredOptions):
    q: str = "*:*"
    """The search query (`q`)."""
    page_size: int = 100
    """Packages a page (`rows`); `where` is sent as `fq`."""
    extra: Mapping[str, str] = {}
    """Parameters of a portal's own extension, such as ext_bbox."""
    fields: Fields
    """Which CKAN keys feed which column."""


def _body(raw: bytes) -> dict[str, Any]:
    data = cast("object", json_answer(raw, "CKAN response is not JSON"))
    if not isinstance(data, dict) or not cast("dict[str, Any]", data).get("success"):
        raise ChangedShapeError("CKAN response has no `success: true`")
    result = cast("dict[str, Any]", data).get("result")
    if not isinstance(result, dict):
        raise ChangedShapeError("CKAN response has no `result` object")
    return cast("dict[str, Any]", result)


def _results(body: bytes) -> list[dict[str, Any]]:
    return cast("list[dict[str, Any]]", _body(body).get("results") or [])


@dataclass(frozen=True)
class _At:
    index: int


@connector("ckan")
class CkanConnector(Paged):
    """One query of one portal, paged by the id of the last package read."""

    lists_files = (DOCUMENT_FILES,)
    offered_columns = ("urls", "size_bytes", "modified_at")
    traits = Traits(
        storage=(Storage.KEEP, Storage.NEVER),
        points_at=PointsAt.RECORD,
        part_option="where",
        address=r"/dataset/|/action/package_show",
    )
    Options = CkanOptions
    at_types = (_At,)
    options: CkanOptions

    def __init__(self, spec: ConnectorSpec, options: CkanOptions, context: ConnectorContext) -> None:
        super().__init__(spec, options, context)
        self.source_id, self._base = spec.source_id, spec.url.rstrip("/")

    def _search(self, fq: str | None, *, hold: bool = False, **params: str | int) -> Ask:
        query: dict[str, str | int] = {"q": self.options.q, **self.options.extra, **params}
        if fq:
            query["fq"] = fq
        return Ask(f"{self._base}/api/3/action/package_search", query, hold=hold)

    def total(self, get: Get) -> int | None:
        value = _body(get(self._search(self.options.where, rows=0, hold=True)).body).get("count")
        if not isinstance(value, int):
            raise ChangedShapeError("package_search gave no integer `count`")
        return value

    def records(self, body: Body) -> int | None:
        return len(_results(body.read()))

    def licences(self, get: Get, page: Body | None) -> Iterable[str]:
        """What the records of a page say, by the keys the entry reads its column `licence` from."""
        return {str(self._field(p, "licence") or "") for p in _results(page.read())} if page else ()

    def mark(self, get: Get) -> Mapping[str, Probe]:
        ask = self._search(self.options.where, rows=1, sort="metadata_modified desc", fl="metadata_modified")
        results = _results(get(ask).body)
        stamp = str(results[0].get("metadata_modified")) if results else None
        modified = datetime.fromisoformat(stamp) if stamp and stamp != "None" else None
        fingerprint = f"count={self.total(get)};modified={stamp}"  # a count is weak
        return {DOCUMENTS: Probe(fingerprint=fingerprint, modified_at=modified, strong=modified is not None)}

    def _page(self, index: int, last: str | None) -> Unit:
        """Keyset paging: each page asks for ids after the last one seen, so the cost of a page does not grow with
        its depth."""
        after = f'id:{{"{last}" TO *}}' if last else None
        fq = " AND ".join(x for x in (self.options.where, after) if x) or None
        ask = self._search(fq, rows=self.options.page_size, sort="id asc")
        return Unit(DATA, f"page-{index:06d}", ask, JSON, cached=True, at=_At(index))

    def units(self, get: Get) -> Iterable[Unit]:
        yield self._page(0, None)

    def after(self, unit: Unit, body: bytes) -> Unit | None:
        results, at = _results(body), cast("_At", unit.at)
        if len(results) < self.options.page_size:
            return None
        return self._page(at.index + 1, str(results[-1]["id"]))

    def answered(self, unit: Unit, body: bytes) -> Fetched:
        if not _results(body):
            return Fetched(answer=body)  # past the last package: nothing to keep as a page
        return super().answered(unit, body)

    @classmethod
    def offered(cls, table: pa.Table) -> pa.Table:
        urls = table["urls"].combine_chunks()
        sizes, times = table["size_bytes"].to_pylist(), table["modified_at"].to_pylist()
        markers = pa.array([file_marker(s, t) for s, t in zip(sizes, times, strict=True)], pa.string())
        return pa.table({"url": pc.list_flatten(urls), "marker": markers.take(pc.list_parent_indices(urls))})

    def key_column(self, table: str, parsed: pa.Table | None, bodies: Sequence[Body]) -> str | None:
        return "urn"

    # -- parse ------------------------------------------------------------------------------------------------------

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        docs: list[dict[str, Any]] = []
        files: list[dict[str, Any]] = []
        for body in bodies:
            for package in _results(body.read()):
                d, f = self._map(package)
                docs.append(d)
                files.extend(f)
        return {
            DOCUMENTS: pa.Table.from_pylist(docs, schema=DOCUMENT_SCHEMA),
            DOCUMENT_FILES: pa.Table.from_pylist(files, schema=FILE_SCHEMA),
        }

    def _field(self, package: dict[str, Any], name: str) -> Any:
        spec = self.options.fields.record.get(name)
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
        fmap = self.options.fields.file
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
        template = self.options.fields.record.get("landing")
        landing = (
            str(template).format(base=self._base, id=package.get("id", ""), name=package.get("name", ""))
            if template
            else None
        )
        code = str(self._field(package, "publisher_type") or "").rsplit("/", 1)[-1]
        spec = self.options.fields.record.get("footprint")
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
