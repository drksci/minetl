"""The `file` connector: a source served as one downloadable document or one query (PLATFORM 3.2).

`options.format` says how to read the body: `csv` (`encoding`, `delimiter`, `columns`, `quoting`), `geojson`, `xml`
(`record_tag`, `attributes`), `sparql_json` (`query_params` are sent with the request), `osm_pbf` (`tables`,
`osm_pbf.py`), `mdb` (every table of an Access database, `access.py`), `parquet` (GeoParquet included), `gpkg` (every
table of a GeoPackage, alone or as the `member` of a zip), `shapefile` or `gdb` (every shapefile or geodatabase layer
of a zip, or those `member` names, `ogr.py`) or `kml`. `csv`, `geojson`, `kml`, `parquet`, `xml` and `sparql_json`
are one table, `data`, exactly as served (`file_tables.py`).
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

import io
import shutil
import tempfile
import zipfile
from collections.abc import Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import IO, Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field

from minetl.connectors import fgdc, mdbtools
from minetl.connectors.access import export_table, slugs
from minetl.connectors.file_tables import (
    Position,
    csv_table,
    geojson_table,
    gpkg_tables,
    kml_table,
    parquet_table,
    point_column,
    sparql_json_table,
    xml_table,
)
from minetl.connectors.kind import AUX, Answer, Ask, Body, Fetched, Get, Kind, PointsAt, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ogr import column_words, vector_tables
from minetl.connectors.osm_pbf import OsmTable, osm_tables
from minetl.connectors.ports import (
    DATA,
    GEOJSON,
    ConnectorContext,
    ConnectorSpec,
    Format,
    FormatOptions,
    Probe,
    own_name,
)
from minetl.connectors.registry import connector
from minetl.connectors.staged import ACCESS_SUFFIXES
from minetl.core.arrow import added
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError, NotStagedError, OptionsError
from minetl.core.http import Validators
from minetl.core.paths import staged_path

_MEDIA = {
    Format.CSV: "text/csv",
    Format.GEOJSON: GEOJSON,
    Format.XML: "application/xml",
    Format.SPARQL_JSON: "application/sparql-results+json",
    Format.OSM_PBF: "application/vnd.openstreetmap.data+pbf",
    Format.MDB: "application/x-msaccess",
    Format.GPKG: "application/geopackage+sqlite3",
    Format.KML: "application/vnd.google-earth.kml+xml",
    Format.PARQUET: "application/vnd.apache.parquet",
}
_ZIP = "application/zip"


class Pin(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    sha256: str
    """The hash of the pinned copy."""


class Refresh(StrEnum):
    PROBE = "probe"
    CADENCE = "cadence"


class FileOptions(FormatOptions):
    """The keys of `options:` this kind reads. Any other key is refused."""

    format: Format  # pyright: ignore[reportIncompatibleVariableOverride]
    """The decoder that reads the file: this kind's own fixed list, and it must be given."""
    encoding: str = "utf-8-sig"
    """The text encoding of a csv."""
    delimiter: str = Field(default=",", min_length=1, max_length=1)
    """The field delimiter of a csv."""
    columns: tuple[str, ...] = ()
    """The column names of a csv that has no header row."""
    quoting: bool = True
    """Off: a quote in a csv is an ordinary character, and no field is quoted."""
    record_tag: str | None = None
    """The element of an xml that is one record."""
    attributes: bool = False
    """An xml's attributes are columns too: `@name` for the record's own, `path@name` below it."""
    query_params: Mapping[str, str | int] = {}
    """Sent with the request (a SPARQL query, an export format)."""
    archive: Literal["zip"] | None = None
    """The document is a zip holding `member`, which is read as `format`."""
    member: str | tuple[str, ...] | None = None
    """The file of the zip; mdb (its first database), shapefile and gdb (all) need none, and the last two take many."""
    pin: Pin | None = None
    """Read the owner's pinned copy from the staging store instead of asking the publisher."""
    position: Position | None = None
    """Where the point of a csv row is, for `geometry_wkb`."""
    tables: Mapping[str, OsmTable] = {}
    """The tables read from an osm_pbf extract."""
    refresh: Refresh = Refresh.PROBE
    """`cadence`: not probed, fetched once in each cadence period (a large document rebuilt more often than wanted)."""


def _is_file(answer: Answer) -> bool:
    if answer.body.startswith(b"PK\x03\x04") or (answer.data or {}).get("type") == "FeatureCollection":
        return True
    return answer.content_type == "text/csv" and not answer.head.startswith((b"<", b"{"))


@connector("file")
class FileConnector(Kind):
    """One document, read by the decoder its options name."""

    traits = Traits(
        storage=(Storage.KEEP, Storage.REFERENCE, Storage.NEVER),
        points_at=PointsAt.FILE,
        keeps_validators=True,
        address=r"(?i)\.(geojson|json|csv|gpkg|kml|zip)(?=$|\?)",
        answers=_is_file,
    )
    Options = FileOptions
    options: FileOptions
    spools = True
    describes_from_pages = True

    def __init__(self, spec: ConnectorSpec, options: FileOptions, context: ConnectorContext) -> None:
        if options.format == Format.XML and not options.record_tag:
            raise OptionsError(f"{spec.source_id}: options.format xml needs options.record_tag")
        if options.format == Format.MDB and options.archive is None:
            raise OptionsError(f"{spec.source_id}: options.format mdb is read from a zip (options.archive)")
        if options.format in (Format.SHAPEFILE, Format.GDB) and options.archive is None:
            raise OptionsError(
                f"{spec.source_id}: options.format {options.format} is read from a zip (options.archive)"
            )
        if options.format not in (Format.MDB, Format.SHAPEFILE, Format.GDB) and (options.archive is None) != (
            options.member is None
        ):
            raise OptionsError(f"{spec.source_id}: options.archive and options.member go together")
        if isinstance(options.member, tuple) and options.format not in (Format.SHAPEFILE, Format.GDB):
            raise OptionsError(f"{spec.source_id}: options.member is one name for {options.format}")
        if options.attributes and options.format != Format.XML:
            raise OptionsError(f"{spec.source_id}: options.attributes is for xml")
        csv_only = options.position is not None or options.columns or not options.quoting
        if csv_only and options.format != Format.CSV:
            raise OptionsError(f"{spec.source_id}: options.position, columns and quoting are for csv")
        super().__init__(spec, options, context)

    def _ask(self, validators: Validators | None = None) -> Ask:
        """The whole document: asked once, whether the change marker or the fetch gets there first."""
        return Ask(self.spec.url, self.options.query_params or None, validators=validators, hold=True)

    def units(self, get: Get) -> Iterable[Unit]:
        media = _ZIP if self.options.archive else _MEDIA[self.options.format]
        yield Unit(DATA, "document", self._ask(), media)

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        to = get.spool("document")
        if self.options.pin is None:
            reply = get(unit.ask, to)
            return Fetched((to or reply.body,))
        sha256 = self.options.pin.sha256
        suffix = f".{self.options.archive or self.options.format}"
        path = staged_path(self.spec.source_id, "file", sha256, suffix)
        data = self.context.staging.get(path)
        if data is None:
            raise NotStagedError(f"{self.spec.source_id}: the pinned copy {path} is not staged")
        if sha256_hex(data) != sha256:
            raise ChangedShapeError(f"{path} does not hash to its name")
        if to is None:
            return Fetched((data,))
        to.write_bytes(data)
        return Fetched((to,))

    def mark(self, get: Get) -> Mapping[str, Probe]:
        if self.options.pin is not None:
            return {DATA: Probe(fingerprint=f"sha256={self.options.pin.sha256}", strong=True)}
        if self.options.refresh is Refresh.CADENCE:
            return {DATA: Probe(fingerprint=f"url={self.spec.url}", strong=False)}
        known = self.context.known.get("etag")
        ask = self._ask(Validators(etag=known) if known else None)
        reply = get(ask, get.spool("document"), fresh=True)
        held = get.held(ask) if reply.status != 304 else None
        digest = held.digest if held else self.context.known.get("digest")
        return {DATA: Probe(fingerprint=f"sha256={digest}", strong=True)}

    def remember(self, get: Get) -> Mapping[str, Any]:
        if self.options.pin is not None:
            return {"etag": None, "digest": self.options.pin.sha256}
        if held := get.held(self._ask()):
            return {"etag": held.reply.headers.get("etag"), "digest": held.digest}
        return {"etag": self.context.known.get("etag"), "digest": self.context.known.get("digest")}

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        held = [b for b in bodies if b.part != AUX]
        only = held[0].data if len(held) == 1 else None
        path = only if isinstance(only, Path) else None
        o = self.options
        if o.format == Format.GPKG:
            if o.archive is None:
                with _as_file(path, held) as file:
                    return gpkg_tables(file, self.spec.crs)
            with self._open(path, held) as (stream, _), tempfile.NamedTemporaryFile() as copy:
                shutil.copyfileobj(stream, copy)
                copy.flush()
                return gpkg_tables(Path(copy.name), self.spec.crs)
        if o.format == Format.SHAPEFILE or o.format == Format.GDB:
            with _as_file(path, held) as file:
                named = o.member if isinstance(o.member, tuple) else (o.member,) if o.member else ()
                return vector_tables(file, o.format, named, self.spec.crs, self.context.sample)
        if o.format in (Format.OSM_PBF, Format.MDB):
            with _as_file(path, held) as file:
                return (
                    osm_tables(file, o.tables)
                    if o.format == Format.OSM_PBF
                    else _access_tables(file, str(o.member) if o.member else None)
                )
        with self._open(path, held) as (stream, size):
            if o.format == Format.XML:
                return {DATA: xml_table(stream, record_tag=str(o.record_tag), attributes=o.attributes)}
            if o.format == Format.CSV:
                return {DATA: self._csv(stream, size)}
            body = stream.read()
        by_crs = {Format.GEOJSON: geojson_table, Format.KML: kml_table, Format.PARQUET: parquet_table}.get(o.format)
        return {DATA: by_crs(body, self.spec.crs) if by_crs else sparql_json_table(body)}

    def described(self, table: str, bodies: Sequence[Body]) -> Mapping[str, Mapping[str, str]]:
        return self.late_descriptions(bodies).get(table, {})

    @property
    def describes_late(self) -> bool:
        """Of the formats that hold or are zipped with words for their columns."""
        o = self.options
        return o.format in (Format.SHAPEFILE, Format.GDB) or (o.format == Format.CSV and o.archive is not None)

    def late_descriptions(self, bodies: Sequence[Body]) -> Mapping[str, Mapping[str, Mapping[str, str]]]:
        """A document that cannot be read says nothing here; its decode says why."""
        o = self.options
        held = [b for b in bodies if b.part != AUX]
        if not self.describes_late or not held:
            return {}
        only = held[0].data if len(held) == 1 else None
        try:
            with _as_file(only if isinstance(only, Path) else None, held) as file:
                if o.format == Format.SHAPEFILE or o.format == Format.GDB:
                    named = o.member if isinstance(o.member, tuple) else (o.member,) if o.member else ()
                    return column_words(file, o.format, named)
                with zipfile.ZipFile(file) as z:
                    xml = sorted(n for n in z.namelist() if n.lower().endswith(".xml"))
                    found = [e for n in xml for e in fgdc.entities(z.read(n))]
        except (ChangedShapeError, zipfile.BadZipFile):
            return {}
        said = fgdc.of_table(found, PurePosixPath(str(o.member)).stem)
        return {DATA: said} if said else {}

    def _csv(self, stream: IO[bytes], size: int) -> pa.Table:
        o = self.options
        table = csv_table(
            stream, size=size, encoding=o.encoding, delimiter=o.delimiter, columns=o.columns, quoting=o.quoting
        )
        if o.position is None:
            return table
        name = own_name("geometry_wkb", table.column_names)
        return table.append_column(added(name, pa.binary()), point_column(table, o.position, self.spec.crs))

    @contextmanager
    def _open(self, path: Path | None, bodies: list[Body]) -> Generator[tuple[IO[bytes], int]]:
        """The document to read, or the `member` of its zip, as a stream with its size."""
        if self.options.archive is None:
            if path is None:
                data = _joined(bodies)
                yield io.BytesIO(data), len(data)
            else:
                with path.open("rb") as file:
                    yield file, path.stat().st_size
            return
        name = str(self.options.member)
        try:
            with zipfile.ZipFile(path or io.BytesIO(_joined(bodies))) as archive:
                if name not in archive.namelist():
                    raise ChangedShapeError(f"the zip has no member {name!r}: {archive.namelist()[:5]}")
                with archive.open(name) as file:
                    yield file, archive.getinfo(name).file_size
        except zipfile.BadZipFile:
            raise ChangedShapeError("the document is not a zip") from None


def _joined(bodies: list[Body]) -> bytes:
    return b"".join(b.read() for b in bodies)


@contextmanager
def _as_file(path: Path | None, bodies: list[Body]) -> Generator[Path]:
    """The document as a file, for the readers that need one."""
    if path is not None:
        yield path
        return
    with tempfile.NamedTemporaryFile() as file:
        file.write(_joined(bodies))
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
