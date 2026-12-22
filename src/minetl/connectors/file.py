"""The `file` connector: a source served as one downloadable document or one query (PLATFORM 3.2).

`options.format` says how to read the body: `csv` (`encoding`), `xml` (`record_tag`), `sparql_json`
(`query_params` are sent with the request) or `osm_pbf` (`tables`, `osm_pbf.py`). The first three are one table,
`data`, exactly as served (`file_tables.py`).
`archive: zip` with `member` reads one file of a zip (the raw page is the zip as served). `position` gives a csv its
`geometry_wkb`: `{lon, lat}` columns, or `{easting, northing, zone, epsg_base}` of a grid (zone 53 on base 28300 is
EPSG:28353), reprojected to the entry's `crs`; the coordinate columns stay as served.
A single document is probed by a conditional request: a 304 costs no body, and a fresh body is kept so the fetch that
follows does not ask twice. `refresh: cadence` is for a large document rebuilt more often than the entry wants it
(a daily extract): it is not probed, and is fetched once in each cadence period. Read-only, through the shared polite
client.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from collections.abc import Iterable, Iterator, Mapping
from typing import Any, Literal

import pyarrow as pa
from pydantic import BaseModel, ConfigDict

from minetl.connectors.file_tables import Position, csv_table, point_column, sparql_json_table, xml_table
from minetl.connectors.osm_pbf import OsmTable, osm_tables
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page, PageCache, Probe
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError
from minetl.core.http import Validators

_MEDIA = {
    "csv": "text/csv",
    "xml": "application/xml",
    "sparql_json": "application/sparql-results+json",
    "osm_pbf": "application/vnd.openstreetmap.data+pbf",
}
_ZIP = "application/zip"


class FileOptions(BaseModel):
    """The keys of `options:` this kind reads. Any other key is refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    format: Literal["csv", "xml", "sparql_json", "osm_pbf"]
    encoding: str = "utf-8-sig"  # csv
    record_tag: str | None = None  # xml: the element that is one record
    query_params: Mapping[str, str | int] = {}  # sent with the request (a SPARQL query, an export format)
    archive: Literal["zip"] | None = None  # the document is a zip holding `member`, which is read as `format`
    member: str | None = None
    position: Position | None = None  # csv only: where the point is, for `geometry_wkb`
    tables: Mapping[str, OsmTable] = {}  # osm_pbf: the tables read from the extract
    refresh: Literal["probe", "cadence"] = "probe"


@connector("file")
class FileConnector:
    """Implements `connectors.ports.Connector` for one document."""

    Options = FileOptions

    def __init__(self, spec: ConnectorSpec, options: FileOptions, context: ConnectorContext) -> None:
        if options.format == "xml" and not options.record_tag:
            raise ChangedShapeError(f"{spec.source_id}: options.format xml needs options.record_tag")
        if (options.archive is None) != (options.member is None):
            raise ChangedShapeError(f"{spec.source_id}: options.archive and options.member go together")
        if options.position is not None and options.format != "csv":
            raise ChangedShapeError(f"{spec.source_id}: options.position is for csv")
        self._spec, self._options, self._http = spec, options, context.http
        self._known_etag = context.known.get("etag")
        self.cache: PageCache | None = None
        self._body: bytes | None = None
        self._etag: str | None = self._known_etag
        self._digest: str | None = context.known.get("digest")

    @property
    def state(self) -> Mapping[str, Any]:
        return {"etag": self._etag, "digest": self._digest}

    def row_key(self, table: str) -> str | None:
        return None  # a document has no key the service guarantees unique

    def _params(self) -> Mapping[str, str | int] | None:
        return self._options.query_params or None

    def _take(self, body: bytes, etag: str | None) -> None:
        self._body, self._etag, self._digest = body, etag, hashlib.sha256(body).hexdigest()

    def probe(self) -> Probe:
        if self._options.refresh == "cadence":
            return Probe(fingerprint=f"url={self._spec.url}", strong=False)
        validators = Validators(etag=self._known_etag) if self._known_etag else None
        reply = self._http.get(self._spec.url, self._params(), validators=validators)
        if reply.status != 304:
            self._take(reply.body, reply.headers.get("etag"))
        return Probe(fingerprint=f"sha256={self._digest}", strong=True)

    def count(self) -> int | None:
        return None

    def pages(self) -> Iterator[Page]:
        if self._body is None:
            self._take(self._http.get(self._spec.url, self._params()).body, None)
        assert self._body is not None
        yield Page(index=0, body=self._body, media_type=_ZIP if self._options.archive else _MEDIA[self._options.format])

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        body = b"".join(p.body for p in pages)
        o = self._options
        if o.format == "osm_pbf":
            return osm_tables(body, o.tables)
        if o.archive is not None:
            body = _member(body, str(o.member))
        if o.format == "csv":
            table = csv_table(body, encoding=o.encoding)
            if o.position is not None:
                table = table.append_column("geometry_wkb", point_column(table, o.position, self._spec.crs))
            return {"data": table}
        if o.format == "xml":
            return {"data": xml_table(body, record_tag=str(o.record_tag))}
        return {"data": sparql_json_table(body)}


def _member(body: bytes, name: str) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            if name not in archive.namelist():
                raise ChangedShapeError(f"the zip has no member {name!r}: {archive.namelist()[:5]}")
            return archive.read(name)
    except zipfile.BadZipFile:
        raise ChangedShapeError("the document is not a zip") from None
