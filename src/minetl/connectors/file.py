"""The `file` connector: a source served as one downloadable document or one query (PLATFORM 3.2).

`options.format` says how to read the body: `csv` (`encoding`, `delimiter`), `geojson`, `xml` (`record_tag`),
`sparql_json` (`query_params` are sent with the request), `osm_pbf` (`tables`, `osm_pbf.py`), `mdb` (every table of an
Access database, `access.py`), `gpkg` (every table of a GeoPackage, alone or as the `member` of a zip), `shapefile` or
`gdb` (every shapefile or geodatabase layer of a zip, or those `member` names, `ogr.py`) or `kml`. `csv`,
`geojson`, `kml`, `xml` and `sparql_json` are one table, `data`, exactly as served (`file_tables.py`).
`pin: {sha256}` reads the owner's pinned copy from the staging store instead of asking the publisher (D83).
Told to spool, the document is downloaded to a file and read from there, so it may be larger than memory.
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
import shutil
import tempfile
import zipfile
from collections.abc import Generator, Iterable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field

from minetl.connectors import mdbtools
from minetl.connectors.access import export_table, slugs
from minetl.connectors.file_tables import (
    Position,
    csv_table,
    geojson_table,
    gpkg_tables,
    kml_table,
    point_column,
    sparql_json_table,
    xml_table,
)
from minetl.connectors.ogr import vector_tables
from minetl.connectors.osm_pbf import OsmTable, osm_tables
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, FormatOptions, Page, PageCache, Probe, own_name
from minetl.connectors.registry import PointsAt, Traits, connector
from minetl.connectors.staged import ACCESS_SUFFIXES
from minetl.core.errors import ChangedShapeError, NotStagedError, OptionsError
from minetl.core.http import HttpResponse, Validators
from minetl.core.paths import staged_path

_MEDIA = {
    "csv": "text/csv",
    "geojson": "application/geo+json",
    "xml": "application/xml",
    "sparql_json": "application/sparql-results+json",
    "osm_pbf": "application/vnd.openstreetmap.data+pbf",
    "mdb": "application/x-msaccess",
    "gpkg": "application/geopackage+sqlite3",
    "kml": "application/vnd.google-earth.kml+xml",
}
_ZIP = "application/zip"


class Pin(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sha256: str


class FileOptions(FormatOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    # the decoder that reads the file: this kind's own fixed list, and it must be given
    format: Literal["csv", "geojson", "xml", "sparql_json", "osm_pbf", "mdb", "gpkg", "kml", "shapefile", "gdb"]  # pyright: ignore[reportIncompatibleVariableOverride]
    encoding: str = "utf-8-sig"  # csv
    delimiter: str = Field(default=",", min_length=1, max_length=1)  # csv
    record_tag: str | None = None  # xml: the element that is one record
    query_params: Mapping[str, str | int] = {}  # sent with the request (a SPARQL query, an export format)
    archive: Literal["zip"] | None = None  # the document is a zip holding `member`, which is read as `format`
    # not needed for mdb (the zip's first database), shapefile or gdb (every one), which may also name several
    member: str | tuple[str, ...] | None = None
    pin: Pin | None = None
    position: Position | None = None  # csv only: where the point is, for `geometry_wkb`
    tables: Mapping[str, OsmTable] = {}  # osm_pbf: the tables read from the extract
    refresh: Literal["probe", "cadence"] = "probe"


@connector("file")
class FileConnector:
    """Implements `connectors.ports.Connector` for one document."""

    traits = Traits(points_at=PointsAt.FILE, keeps_validators=True)
    Options = FileOptions

    # A sample's cap on the features read from each layer of a shapefile or geodatabase, set by `adapter_of` and never
    # by a catalogue. The other formats are read whole.
    max_features: int | None = None

    def __init__(self, spec: ConnectorSpec, options: FileOptions, context: ConnectorContext) -> None:
        if options.format == "xml" and not options.record_tag:
            raise OptionsError(f"{spec.source_id}: options.format xml needs options.record_tag")
        if options.format == "mdb" and options.archive is None:
            raise OptionsError(f"{spec.source_id}: options.format mdb is read from a zip (options.archive)")
        if options.format in ("shapefile", "gdb") and options.archive is None:
            raise OptionsError(
                f"{spec.source_id}: options.format {options.format} is read from a zip (options.archive)"
            )
        if options.format not in ("mdb", "shapefile", "gdb") and (options.archive is None) != (options.member is None):
            raise OptionsError(f"{spec.source_id}: options.archive and options.member go together")
        if isinstance(options.member, tuple) and options.format not in ("shapefile", "gdb"):
            raise OptionsError(f"{spec.source_id}: options.member is one name for {options.format}")
        if options.position is not None and options.format != "csv":
            raise OptionsError(f"{spec.source_id}: options.position is for csv")
        self._spec, self._options, self._http = spec, options, context.http
        self._staging = context.staging
        self._folder: Path | None = None
        self._held: bytes | Path | None = None  # the document, once fetched
        self._known_etag = context.known.get("etag")
        self.cache: PageCache | None = None
        self._etag: str | None = self._known_etag
        self._digest: str | None = context.known.get("digest")

    def spool_into(self, folder: Path) -> bool:
        self._folder = folder
        return True

    @property
    def state(self) -> Mapping[str, Any]:
        return {"etag": self._etag, "digest": self._digest}

    def row_key(self, table: str) -> str | None:
        return None  # a document has no key the service guarantees unique

    def _hold(self, document: bytes | Path, etag: str | None) -> None:
        self._held, self._etag = document, etag
        if isinstance(document, Path):
            with document.open("rb") as file:
                self._digest = hashlib.file_digest(file, "sha256").hexdigest()
        else:
            self._digest = hashlib.sha256(document).hexdigest()

    def _fetch(self, validators: Validators | None = None) -> None:
        url, params = self._spec.url, self._options.query_params or None
        to = self._folder / "document" if self._folder else None
        reply: HttpResponse
        if to is None:
            reply = self._http.get(url, params, validators=validators)
        else:
            reply = self._http.get(url, params, validators=validators, to=to)
        if reply.status != 304:
            self._hold(to or reply.body, reply.headers.get("etag"))

    def _fetch_pinned(self, sha256: str) -> None:
        suffix = f".{self._options.archive or self._options.format}"
        path = staged_path(self._spec.source_id, "file", sha256, suffix)
        data = self._staging.get(path)
        if data is None:
            raise NotStagedError(f"{self._spec.source_id}: the pinned copy {path} is not staged")
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ChangedShapeError(f"{path} does not hash to its name")
        if self._folder is None:
            self._hold(data, None)
        else:
            to = self._folder / "document"
            to.write_bytes(data)
            self._hold(to, None)

    def probe(self) -> Probe:
        if self._options.pin is not None:
            return Probe(fingerprint=f"sha256={self._options.pin.sha256}", strong=True)
        if self._options.refresh == "cadence":
            return Probe(fingerprint=f"url={self._spec.url}", strong=False)
        self._fetch(Validators(etag=self._known_etag) if self._known_etag else None)
        return Probe(fingerprint=f"sha256={self._digest}", strong=True)

    def count(self) -> int | None:
        return None

    def pages(self) -> Iterator[Page]:
        if self._held is None or (isinstance(self._held, Path) and not self._held.is_file()):
            if self._options.pin is not None:
                self._fetch_pinned(self._options.pin.sha256)
            else:
                self._fetch()
        assert self._held is not None
        media = _ZIP if self._options.archive else _MEDIA[self._options.format]
        if isinstance(self._held, Path):
            yield Page(index=0, path=self._held, media_type=media)
        else:
            yield Page(index=0, body=self._held, media_type=media)

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        held = list(pages)
        path = held[0].path if len(held) == 1 else None
        o = self._options
        if o.format == "gpkg":
            if o.archive is None:
                with _as_file(path, held) as file:
                    return gpkg_tables(file, self._spec.crs)
            with _as_file(
                None, [Page(index=0, body=_member(_document(path, held), str(o.member)), media_type="")]
            ) as file:
                return gpkg_tables(file, self._spec.crs)
        if o.format == "shapefile" or o.format == "gdb":
            with _as_file(path, held) as file:
                named = o.member if isinstance(o.member, tuple) else (o.member,) if o.member else ()
                return vector_tables(file, o.format, named, self._spec.crs, self.max_features)
        if o.format in ("osm_pbf", "mdb"):
            with _as_file(path, held) as file:
                return (
                    osm_tables(file, o.tables)
                    if o.format == "osm_pbf"
                    else _access_tables(file, str(o.member) if o.member else None)
                )
        if o.archive is not None:
            body = _member(_document(path, held), str(o.member))
        else:
            body = path.read_bytes() if path else b"".join(p.body for p in held)
        if o.format == "csv":
            table = csv_table(body, encoding=o.encoding, delimiter=o.delimiter)
            if o.position is not None:
                name = own_name("geometry_wkb", table.column_names)
                table = table.append_column(name, point_column(table, o.position, self._spec.crs))
            return {"data": table}
        if o.format == "geojson":
            return {"data": geojson_table(body, self._spec.crs)}
        if o.format == "kml":
            return {"data": kml_table(body, self._spec.crs)}
        if o.format == "xml":
            return {"data": xml_table(body, record_tag=str(o.record_tag))}
        return {"data": sparql_json_table(body)}


def _document(path: Path | None, pages: list[Page]) -> bytes | Path:
    return path or b"".join(p.body for p in pages)


@contextmanager
def _as_file(path: Path | None, pages: list[Page]) -> Generator[Path]:
    """The document as a file, for the readers that need one."""
    if path is not None:
        yield path
        return
    with tempfile.NamedTemporaryFile() as file:
        file.writelines(p.body for p in pages)
        file.flush()
        yield Path(file.name)


def _access_tables(archive: Path, member: str | None) -> dict[str, pa.Table]:
    with tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(archive) as z:
        found = sorted(n for n in z.namelist() if n.lower().endswith(ACCESS_SUFFIXES))
        name = member or next(iter(found), None)
        if name not in found:
            raise ChangedShapeError("the zip holds no such Access database")
        database = Path(folder) / f"database{PurePosixPath(name).suffix.lower()}"  # a member's name is never a path
        with z.open(name) as source, database.open("wb") as target:
            shutil.copyfileobj(source, target)
        tables = slugs(mdbtools.table_names(database))
        declared = mdbtools.parse_schema(mdbtools.schema_text(database))
        return {
            slug: pq.read_table(pa.BufferReader(export_table(database, table, declared.get(table)).data))
            for table, slug in tables.items()
        }


def _member(document: bytes | Path, name: str) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(document) if isinstance(document, bytes) else document) as archive:
            if name not in archive.namelist():
                raise ChangedShapeError(f"the zip has no member {name!r}: {archive.namelist()[:5]}")
            return archive.read(name)
    except zipfile.BadZipFile:
        raise ChangedShapeError("the document is not a zip") from None
