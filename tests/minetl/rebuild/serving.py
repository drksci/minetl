"""What the connector tests share: the fake publishers, one table of them by kind (`CASES`), one builder of the adapter
over one (`adapter`), and a source landed by one adapter and parsed by another."""

from __future__ import annotations

import asyncio
import functools
import io
import itertools
import json
import socket
import urllib.error
import urllib.parse
import zipfile
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
from fakes import LAYER_URL, FakeArcgis, recorded_features, transient
from test_minetl_arcgis_gappy import GappyArcgis
from test_minetl_documents import BASE, Web, client, package
from test_minetl_documents import options as ckan_options
from test_minetl_wfs import CSV, URL, FakeWfs, zipped

import minetl.runner.report_files  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers `ckan_files`
from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.contracts import table_path
from minetl.contracts.metadata import META_SNAPSHOT
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.core.spatial import box_wkb
from minetl.engine.fetch import driver
from minetl.landing.collection import collection_of
from minetl.landing.connector import ConnectorAdapter, adapter_of
from minetl.landing.land import land
from minetl.landing.ports import PLAIN, Drive
from minetl.landing.raw import StoreRaw
from minetl.runner import __main__ as commands
from minetl.services.http import Client
from minetl.store.files import FsFiles

API_ROOT = "https://example.test/api/minerals"  # the OGC API
STAC_ROOT = "https://x.test/stac/catalog.json"
CHILDREN = ["latest", "places", "place"]
IMAGES = "https://x.test/Elevation/ImageServer"
GRID = "https://x.test/dem"
TILE = "Cell_{ns}{lat:02d}_{ew}{lon:03d}/Cell_{ns}{lat:02d}_{ew}{lon:03d}.tif"
TEMPLATE = "https://x.test/tiles/{TileMatrixSet}/{TileMatrix}/{TileRow}/{TileCol}.png"


class Served:
    """One document for every request."""

    def __init__(self, body: bytes) -> None:
        self.body = body

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        if to := kw.get("to"):
            to.write_bytes(self.body)
            return HttpResponse(200, {}, b"")
        return HttpResponse(200, {}, self.body)


class Down:
    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        raise TransientError("HTTP 503")


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A test fails when anything reaches for a socket or a name, also if what was raised to it was caught."""
    reached: list[object] = []

    def refused(*args: object, **_: object) -> None:
        reached.append(args[-1])
        raise OSError("a test reached for the network")

    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket.socket, "connect_ex", refused)
    monkeypatch.setattr(socket, "getaddrinfo", refused)
    yield
    assert not reached, f"reached for the network: {reached}"


class Refusing:
    """The plain client's opener: every request is answered 403."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def __call__(self, req: Any, timeout: float) -> Any:
        self.asked.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", cast("Any", {}), None)


class Session:
    """A browser session that gives what `serve` returns for the whole address."""

    def __init__(self, serve: Callable[[str], bytes]) -> None:
        self.serve = serve
        self.asked: list[str] = []
        self.hosts: set[str] = set()

    def __enter__(self) -> Session:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def answers(self, host: str) -> bool:
        return host in self.hosts

    def fetch(self, url: str, *, max_bytes: int, to: Path | None = None) -> bytes:
        self.asked.append(url)
        body = self.serve(url)
        self.hosts.add(urllib.parse.urlsplit(url).netloc)
        if to is None:
            return body
        to.write_bytes(body)
        return b""


def commands_over(
    monkeypatch: pytest.MonkeyPatch, tmp: Path, serve: Callable[[str], bytes]
) -> tuple[Refusing, Session]:
    """The commands' own client and browser step over fakes: every plain request is refused, the browser gives what
    `serve` returns."""
    opener, session = Refusing(), Session(serve)
    monkeypatch.setattr(commands, "Client", functools.partial(Client, opener=opener, sleep=lambda _: None))
    monkeypatch.setattr(commands, "_session", lambda: session)
    monkeypatch.setenv("MINETL_STAGING", str(tmp / "staged"))
    return opener, session


def parquet(geo: dict[str, Any] | None = None) -> bytes:
    """A small file with declared types; with `geo`, a GeoParquet whose geometry column says that of itself."""
    columns = {
        "ID": pa.array([1], pa.int32()),
        "opened": pa.array([0], pa.date32()),
        "tags": pa.array([["a"]], pa.list_(pa.string())),
        "shape": pa.array([b"\x01wkb"], pa.binary()),
    }
    table = pa.table(columns)
    if geo is not None:
        said = {"version": "1.1.0", "primary_column": "shape", "columns": {"shape": {"encoding": "WKB"} | geo}}
        table = table.replace_schema_metadata({"geo": json.dumps(said)})
    held = io.BytesIO()
    pq.write_table(table, held)
    return held.getvalue()


def ogc_feature(fid: int, name: str) -> dict[str, Any]:
    point = {"type": "Point", "coordinates": [11.5, 63.0 + fid / 100]}
    return {"type": "Feature", "id": fid, "geometry": point, "properties": {"name": name}}


ROWS = {"points": [ogc_feature(n, f"mine {n}") for n in (1, 2, 3)], "areas": [ogc_feature(9, "field")]}


class FakeApi:
    """`limit` and `offset` over `rows`, with a `next` link while rows remain, as ldproxy serves them."""

    def __init__(
        self, next_host: str = API_ROOT, rows: Mapping[str, list[dict[str, Any]]] = ROWS, *, counted: bool = True
    ) -> None:
        self.rows, self.counted = rows, counted
        self.asked: list[str] = []
        self.next_host = next_host

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        parts = urllib.parse.urlsplit(url)
        query = dict(urllib.parse.parse_qsl(parts.query)) | {k: str(v) for k, v in (params or {}).items()}
        table = parts.path.split("/")[-2]
        limit, offset = int(query["limit"]), int(query.get("offset", 0))
        self.asked.append(f"{table}?limit={limit}&offset={offset}")
        rows = self.rows[table]
        links = []
        if offset + limit < len(rows):
            href = f"{self.next_host}/collections/{table}/items?f=json&limit={limit}&offset={offset + limit}"
            links.append({"rel": "next", "href": href})
        page = {
            "type": "FeatureCollection",
            **({"numberMatched": len(rows)} if self.counted else {}),
            "features": rows[offset : offset + limit],
        }
        return HttpResponse(200, {}, json.dumps({**page, "links": links}).encode())


CELLS = "".join(f"Cell_S{lat:02d}_E{lon:03d}\n" for lat in range(1, 11) for lon in range(140, 150)).encode()


class Images:
    """An image service of `count` dated items, or of none with a catalogue (`capabilities`)."""

    def __init__(self, capabilities: str = "Image,Catalog", drop: int = 0, count: int = 150) -> None:
        self.capabilities, self.drop, self.count = capabilities, drop, count
        self.asked: list[str] = []

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        query = dict(params or {})
        self.asked.append(url)
        if url == IMAGES:
            answer: dict[str, Any] = {
                "name": "Elevation",
                "pixelType": "F32",
                "pixelSizeX": 0.5,
                "bandCount": 1,
                "maxImageWidth": 4000,
                "maxImageHeight": 4000,
                "maxRecordCount": 1000,
                "capabilities": self.capabilities,
                "extent": {"xmin": 0, "ymin": 0, "xmax": 10, "ymax": 5, "spatialReference": {"latestWkid": 3857}},
                "fields": [
                    {"name": "OBJECTID", "type": "esriFieldTypeOID"},
                    {"name": "captureend", "type": "esriFieldTypeDate"},
                    {"name": "res_value", "type": "esriFieldTypeDouble"},
                ],
            }
        elif query.get("returnIdsOnly"):
            answer = {"objectIds": list(range(1, self.count + 1))}
        else:
            assert url == f"{IMAGES}/query", "something other than the listing was asked for"
            ids = [int(i) for i in str(query["objectIds"]).split(",")][self.drop :]
            ring = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]
            answer = {
                "features": [
                    {
                        "attributes": {"OBJECTID": i, "captureend": 1_600_000_000_000, "res_value": 1.0},
                        "geometry": {"rings": [ring]},
                    }
                    for i in ids
                ]
            }
        return HttpResponse(200, {}, json.dumps(answer).encode())


def geotiff(
    box: tuple[float, float, float, float],
    px: int,
    *,
    bands: int = 1,
    dtype: str = "float32",
    crs: str = "EPSG:3857",
    compress: str | None = "deflate",
) -> bytes:
    """A square GeoTIFF of zeros."""
    from rasterio import transform
    from rasterio.io import MemoryFile

    grid: Any = transform

    profile = {"driver": "GTiff", "width": px, "height": px, "count": bands, "dtype": dtype, "crs": crs}
    profile |= {"nodata": -9999 if bands == 1 else None, "transform": grid.from_bounds(*box, px, px)}
    held: Any = MemoryFile()
    with held:
        with held.open(**profile, compress=compress) as out:
            out.write(np.zeros((bands, px, px), dtype=dtype))
        return held.read()


@dataclass(frozen=True)
class Item:
    """An item of an image service: its box in the service's projection, its resolution and its capture date."""

    oid: int
    box: tuple[float, float, float, float]
    res: float | None = 1
    end: int | None = 1_600_000_000_000
    platform: int | None = None

    @property
    def attributes(self) -> dict[str, Any]:
        said = {"objectid": self.oid, "name": f"i{self.oid}", "res_value": self.res, "captureend": self.end}
        return said | {"acq_platform": self.platform}


class Drawing:
    """An image service that lists `items` and draws what it is asked for. `answers` are given before any image."""

    def __init__(
        self,
        *items: Item,
        bands: int = 1,
        answers: tuple[bytes | BaseException, ...] = (),
        limit: int = 2048,
        wkid: int = 3857,
    ) -> None:
        self.items, self.bands, self.answers = items, bands, list(answers)
        self.limit, self.wkid = limit, wkid
        self.asked: list[str] = []
        self.drawn: list[dict[str, Any]] = []  # the parameters of each export

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        query = dict(params or {})
        self.asked.append(url)
        if not url.endswith("/exportImage"):
            return HttpResponse(200, {}, json.dumps(self._said(url, query)).encode())
        self.drawn.append(query)
        body = self.answers.pop(0) if self.answers else None
        if isinstance(body, BaseException):
            raise body
        if body is None:
            west, south, east, north = (float(v) for v in str(query["bbox"]).split(","))
            px, dtype = int(str(query["size"]).split(",")[0]), "uint8" if self.bands > 1 else "float32"
            body = geotiff((west, south, east, north), px, bands=self.bands, dtype=dtype)
        if to := kw.get("to"):
            to.write_bytes(body)
            return HttpResponse(200, {}, b"")
        return HttpResponse(200, {}, body)

    def _said(self, url: str, query: dict[str, Any]) -> dict[str, Any]:
        if not url.endswith("/query"):
            return {
                "name": "Drawn",
                "pixelType": "U8" if self.bands > 1 else "F32",
                "noDataValue": None if self.bands > 1 else -9999,
                "pixelSizeX": 0.5,
                "bandCount": self.bands,
                "maxImageWidth": self.limit,
                "maxImageHeight": self.limit,
                "maxRecordCount": 1000,
                "capabilities": "Image,Catalog" if self.items else "Image",
                "extent": {"xmin": 0, "ymin": 0, "xmax": 9, "ymax": 9, "spatialReference": {"latestWkid": self.wkid}},
                "fields": [
                    {"name": "acq_platform", "type": "esriFieldTypeInteger"},
                    {"name": "objectid", "type": "esriFieldTypeOID"},
                    {"name": "name", "type": "esriFieldTypeString"},
                    {"name": "captureend", "type": "esriFieldTypeDate"},
                    {"name": "res_value", "type": "esriFieldTypeDouble"},
                ],
            }
        if query.get("returnIdsOnly"):
            return {"objectIds": [i.oid for i in self.items]}
        if "objectIds" in query:
            wanted = {int(i) for i in str(query["objectIds"]).split(",")}
            found = [i for i in self.items if i.oid in wanted]
        else:
            at = json.loads(str(query["geometry"]))
            found = [i for i in self.items if shapely.box(*i.box).intersects(shapely.Point(at["x"], at["y"]))]
        rings = [[[x, y] for x, y in shapely.box(*i.box, ccw=False).exterior.coords] for i in found]
        return {
            "features": [
                {"attributes": i.attributes, "geometry": {"rings": [ring]}}
                for i, ring in zip(found, rings, strict=True)
            ]
        }


def _catalog(name: str, *links: dict[str, Any]) -> dict[str, Any]:
    return {"type": "Catalog", "stac_version": "1.1.0", "id": name, "description": name, "links": list(links)}


def _item(name: str) -> dict[str, Any]:
    ring = [[0, 0], [2, 0], [2, 1], [0, 1], [0, 0]]
    return {
        "type": "Feature",
        "stac_version": "1.1.0",
        "id": name,
        "collection": "place",
        "bbox": [0, 0, 2, 1],
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {"datetime": "2026-01-01T00:00:00Z", "rows": 5},
        "links": [{"rel": "self", "href": f"https://x.test/data/{name}/{name}.json"}],
        "assets": {"data": {"href": f"./{name}.parquet", "type": "application/vnd.apache.parquet"}},
    }


class Releases:
    """Two releases, the one named `latest` marked so; each holds one theme of one type with two items."""

    def __init__(self, latest: str = "r1") -> None:
        base = "https://x.test/stac"
        self.documents: dict[str, dict[str, Any]] = {
            STAC_ROOT: _catalog(
                "root",
                *(
                    {"rel": "child", "href": f"./{r}/catalog.json", **({"latest": True} if r == latest else {})}
                    for r in ("r1", "r2")
                ),
            )
        }
        for r in ("r1", "r2"):
            self.documents[f"{base}/{r}/catalog.json"] = _catalog(r, {"rel": "child", "href": "./places/catalog.json"})
            self.documents[f"{base}/{r}/places/catalog.json"] = _catalog(
                "places", {"rel": "child", "href": "./x/collection.json", "title": "place"}
            )
            self.documents[f"{base}/{r}/places/x/collection.json"] = _catalog(
                "place", *({"rel": "item", "href": f"./{r}-{n}.json"} for n in (1, 2))
            )
            for n in (1, 2):
                self.documents[f"{base}/{r}/places/x/{r}-{n}.json"] = _item(f"{r}-{n}")

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        return HttpResponse(200, {}, json.dumps(self.documents[url]).encode())


def _matrix(level: int) -> str:
    return (
        f"<TileMatrix><ows:Identifier>{level}</ows:Identifier><ScaleDenominator>{5e8 / 2**level}</ScaleDenominator>"
        "<TopLeftCorner>-20037508 20037508</TopLeftCorner><TileWidth>256</TileWidth><TileHeight>256</TileHeight>"
        f"<MatrixWidth>{2**level}</MatrixWidth><MatrixHeight>{2**level}</MatrixHeight></TileMatrix>"
    )


WMTS = (
    '<?xml version="1.0"?><Capabilities xmlns="http://www.opengis.net/wmts/1.0" '
    'xmlns:ows="http://www.opengis.net/ows/1.1" version="1.0.0">'
    "<ows:ServiceIdentification><ows:Title>Mines</ows:Title><ows:Fees>none</ows:Fees>"
    "<ows:AccessConstraints>attribution</ows:AccessConstraints></ows:ServiceIdentification>"
    "<Contents><Layer><ows:Title>Entries</ows:Title><ows:Identifier>entries</ows:Identifier>"
    "<ows:WGS84BoundingBox><ows:LowerCorner>-6 50</ows:LowerCorner><ows:UpperCorner>2 56</ows:UpperCorner>"
    '</ows:WGS84BoundingBox><Style isDefault="true"><ows:Identifier>default</ows:Identifier></Style>'
    "<Format>image/png</Format><TileMatrixSetLink><TileMatrixSet>web</TileMatrixSet></TileMatrixSetLink>"
    f'<ResourceURL format="image/png" resourceType="tile" template="{TEMPLATE}"/></Layer>'
    "<TileMatrixSet><ows:Identifier>web</ows:Identifier><ows:SupportedCRS>urn:ogc:def:crs:EPSG::3857"
    f"</ows:SupportedCRS>{_matrix(0)}{_matrix(1)}{_matrix(2)}</TileMatrixSet></Contents></Capabilities>"
).encode()

_DRAW = (
    "<Capability><Request><GetMap><Format>image/png</Format><DCPType><HTTP><Get>"
    '<OnlineResource xlink:href="https://x.test/wms?"/></Get></HTTP></DCPType></GetMap></Request>'
)


def wms_document(version: str) -> bytes:
    """A service of one named layer in a group, in the two spellings of the versions."""
    if version == "1.3.0":
        root, space, crs = "WMS_Capabilities", ' xmlns="http://www.opengis.net/wms"', "CRS"
        box = (
            "<EX_GeographicBoundingBox><westBoundLongitude>4</westBoundLongitude>"
            "<eastBoundLongitude>31</eastBoundLongitude><southBoundLatitude>58</southBoundLatitude>"
            "<northBoundLatitude>71</northBoundLatitude></EX_GeographicBoundingBox>"
        )
    else:
        root, space, crs = "WMT_MS_Capabilities", "", "SRS"
        box = '<LatLonBoundingBox minx="4" miny="58" maxx="31" maxy="71"/>'
    return (
        f'<?xml version="1.0"?><{root}{space} xmlns:xlink="http://www.w3.org/1999/xlink" version="{version}">'
        "<Service><Name>WMS</Name><Title>Sites</Title><Fees>no charge</Fees></Service>"
        f"{_DRAW}<Layer><Title>All</Title><{crs}>EPSG:4326</{crs}><{crs}>EPSG:25833</{crs}>"
        f"<Layer><Name>sites</Name><Title>Sites</Title>{box}<Style><Name>point</Name><Title>Point</Title></Style>"
        f"</Layer></Layer></Capability></{root}>"
    ).encode()


CAPABILITIES = {"wmts": WMTS, "wms": wms_document("1.3.0")}


def portal(reports: int = 5) -> Any:
    """A CKAN portal of `reports` packages, each with two files."""
    return client(Web([package(f"cr{i}", f"Report {i}", n_files=2) for i in range(reports)]))


def docx(text: str) -> bytes:
    """A Word file with no time of writing in it, so two processes make the same bytes."""
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = f"<w:document {ns}><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("word/document.xml"), body)
    return out.getvalue()


# a row that both raster collections read: a file of `GRID`, and an item of an image service
RASTER_ROW = {
    "url": f"{GRID}/a/a.tif",
    "geometry_wkb": box_wkb(0, 0, 100, 100),
    "objectid": 7,
    "res_value": 1.0,
    "cell_size": 0.5,
    "max_px": 2048,
    "captureend": datetime(2020, 1, 1, tzinfo=UTC),
}


def listed_tables() -> Mapping[str, list[pa.Table]]:
    """The stored tables of a listing source with one record that has one Word file, and one raster, as a collection
    reads them."""
    file = {
        "document_urn": "urn:d",
        "file_id": "7",
        "name": "a.docx",
        "format": "docx",
        "size_bytes": 10,
        "modified_at": "2026-01-01",
        "urls": ["https://x.test/a.docx"],
        "is_open": True,
    }
    return {
        "documents": [pa.Table.from_pylist([{"urn": "urn:d", "native_id": "cr1"}])],
        "document_files": [pa.Table.from_pylist([file])],
        "data": [pa.Table.from_pylist([RASTER_ROW])],
    }


def stored_listing(folder: Path, source: str = "xx_test_source") -> FsFiles:
    """A store that holds `listed_tables` as the tables of `source`."""
    for name, (table,) in listed_tables().items():
        path = folder / "listing" / table_path(source, name, 0)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table.replace_schema_metadata({META_SNAPSHOT: "a-snapshot"}), path)
    return FsFiles(f"file://{folder / 'listing'}")


def kml(inside: str) -> bytes:
    return f'<kml xmlns="http://www.opengis.net/kml/2.2"><Document>{inside}</Document></kml>'.encode()


# -- the one table and the one builder -----------------------------------------------------------------------------


def source_spec(kind: str, url: str, crs: str | None = None, **options: Any) -> ConnectorSpec:
    return ConnectorSpec(source_id=f"xx_test_{kind}", kind=kind, url=url, crs=crs, options=options)


def connector(
    spec: ConnectorSpec, http: object, *, known: Mapping[str, Any] | None = None, limit: int | None = None
) -> Connector:
    context = ConnectorContext(http=cast("HttpClient", http), staging=cast("Any", None), known=known or {})
    return registry.build(spec, context, limit=limit)


def adapter(spec: ConnectorSpec, http: object, listing: Path | None = None) -> ConnectorAdapter:
    """The adapter of `spec` over `http`, as production builds it. A collection reads its listing from `listing`."""
    given = cast("HttpClient", http)
    if registry.is_collection(spec.kind):
        assert listing is not None, "a collection needs a folder for its stored listing"
        return cast("ConnectorAdapter", collection_of(spec, given, cast("Any", None), stored_listing(listing)))
    return adapter_of(spec, given, cast("Any", None))


_WEEKS = itertools.count()


def resuming(raw: StoreRaw) -> Drive:
    """The driver `run` lands with. Each use is a week after the one before it, as between two runs, so that what an
    unfinished fetch left is not gone on from by a fake whose marker proves nothing."""
    at = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(weeks=next(_WEEKS))
    return driver(raw, lambda: at)


@dataclass(frozen=True)
class Case:
    """A source over a fake publisher."""

    spec: ConnectorSpec
    serve: Callable[[], object]
    column: str = ""  # one its tables must have
    body: str = ""  # what is served, for the table of the kinds run without a pin
    # for a paged kind: a publisher whose pages do not say its total, and the same with records added
    growth: tuple[Callable[[], object], Callable[[], object]] | None = None
    pages: tuple[str, ...] = ()  # the extension of each page stored, where a test states it


def _failing(fake: Any, **knob: Any) -> Any:
    for name, value in knob.items():
        setattr(fake, name, value)
    return fake


def _capable() -> FakeWfs:
    values = "<ows:Value>application/geo+json</ows:Value>"
    document = (
        '<c xmlns:ows="http://www.opengis.net/ows/1.1"><ows:Operation name="GetFeature">'
        f'<ows:Parameter name="outputFormat">{values}</ows:Parameter></ows:Operation></c>'
    )
    return cast("FakeWfs", _failing(FakeWfs(5), capabilities=document.encode()))


def _grown_layer() -> FakeArcgis:
    fake = FakeArcgis()
    last = fake.features[-1]
    added = {**last["attributes"], "objectid": last["attributes"]["objectid"] + 1}
    fake.features.append({**last, "attributes": added})
    return fake


class _UncountedWfs(FakeWfs):
    """A WFS whose pages do not say how many features it has, which the standard allows."""

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        reply = super().get(url, params, **kw)
        if not reply.body.startswith(b"{"):
            return reply
        return reply._replace(body=json.dumps(json.loads(reply.body) | {"numberMatched": "unknown"}).encode())


def _api(*added: dict[str, Any]) -> FakeApi:
    """An OGC API whose pages do not say how many features it has, with `added` to its points."""
    return FakeApi(rows={**ROWS, "points": [*ROWS["points"], *added]}, counted=False)


def _arcgis(**options: Any) -> ConnectorSpec:
    return source_spec("arcgis", LAYER_URL, "EPSG:4283", **{"page_size": 2, "min_page_size": 1, **options})


def _wfs(**options: Any) -> ConnectorSpec:
    return source_spec("wfs", URL, "EPSG:4283", **{"type_name": "mines:all", "min_page_size": 1, **options})


def _file(body: bytes, ext: str, **options: Any) -> Case:
    spec = source_spec("file", URL, "EPSG:4283", **{"format": "csv", **options})
    return Case(spec, lambda: Served(body), "ID", pages=(ext,))


_FIRST_ID = recorded_features()[0]["attributes"]["objectid"]
_GRID_POSITION = {"easting": "E", "northing": "N", "zone": "Z", "epsg_base": 28300}
_GEOJSON = (
    b'{"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": null, "properties": {"ID": 1}}]}'
)

_XML = b'<register xmlns="urn:x"><Site><ID>1</ID><Name>A</Name></Site><Site><ID>2</ID></Site></register>'
_SPARQL = (
    b'{"head": {"vars": ["ID", "label"]}, "results": {"bindings": ['
    b'{"ID": {"type": "uri", "value": "http://x.test/Q1"}, "label": {"type": "literal", "value": "A"}}, '
    b'{"ID": {"type": "uri", "value": "http://x.test/Q2"}}]}}'
)

CASES: dict[str, Case] = {
    "arcgis": Case(_arcgis(), FakeArcgis, "objectid", growth=(FakeArcgis, _grown_layer)),
    # a page that fails is asked for at half the size, and so is every page after it
    "arcgis_halved": Case(_arcgis(page_size=4), lambda: _failing(FakeArcgis(), fail_pages=[transient(), transient()])),
    "arcgis_gappy": Case(
        _arcgis(page_size=7, gappy=True, geometry_window=10),
        lambda: GappyArcgis(40, range(_FIRST_ID + 3, _FIRST_ID + 9)),
    ),
    "ogc_api": Case(
        source_spec("ogc_api", API_ROOT, collections=list(ROWS), page_size=2),
        FakeApi,
        "name",
        growth=(_api, lambda: _api(ogc_feature(4, "mine 4"))),
    ),
    # the output format is read from the capabilities and carried from page to page
    "wfs": Case(
        _wfs(page_size=2, sort_by="no"), _capable, "name", growth=(lambda: _UncountedWfs(5), lambda: _UncountedWfs(6))
    ),
    "wfs_halved": Case(_wfs(page_size=4), lambda: _failing(FakeWfs(9), fail=[transient(), transient()])),
    "ckan": Case(
        source_spec("ckan", BASE, **ckan_options(page_size=2).model_dump(mode="json", by_alias=True)),
        portal,
        "urn",
        "a fake portal of five packages",
        pages=("json", "json", "json"),
    ),
    "ckan_files": Case(
        source_spec("ckan_files", BASE, **{"from": "xx_test_source"}),
        lambda: Served(docx("page one")),
        "text",
        "a Word file named by a stored listing the test writes",
    ),
    "file": _file(CSV.encode(), "csv"),
    "file_parquet": _file(parquet(), "parquet", format="parquet"),
    "file_geojson": _file(_GEOJSON, "geojson", format="geojson"),
    "file_xml": _file(_XML, "xml", format="xml", record_tag="Site"),
    "file_sparql": _file(_SPARQL, "bin", format="sparql_json", query_params={"query": "SELECT ?ID ?label {}"}),
    "file_zip": _file(zipped("a.csv", CSV), "zip", archive="zip", member="a.csv", position=_GRID_POSITION),
    "arcgis_image": Case(source_spec("arcgis_image", IMAGES), Images, growth=(lambda: Images(count=100), Images)),
    "cog_grid": Case(
        source_spec("cog_grid", GRID, tile=TILE, tile_list="cells.txt"),
        lambda: Served(CELLS),
        "url",
        "a list of cells written by the test",
    ),
    "cog_grid_files": Case(
        source_spec("cog_grid_files", GRID, "EPSG:4326", **{"from": "xx_test_source", "envelopes": [[0, 0, 1, 1]]}),
        lambda: Served(geotiff((0, 0, 1, 1), 4, crs="EPSG:4326")),
        "item_url",
        "a GeoTIFF named by a stored listing the test writes",
    ),
    "arcgis_image_windows": Case(
        source_spec(
            "arcgis_image_windows",
            IMAGES,
            "EPSG:3857",
            **{"from": "xx_test_source", "envelopes": [[0, 0, 0.0005, 0.0005]]},
        ),
        Drawing,
        "item_url",
        "a GeoTIFF drawn by the test for an item of a stored listing it writes",
    ),
    "kml_links": Case(
        source_spec("kml_links", URL),
        lambda: Served(kml("<NetworkLink><Link><href>a.kmz</href></Link></NetworkLink>")),
        "url",
        "a document written by the test",
    ),
    "kml_link_files": Case(
        source_spec("kml_link_files", GRID, "EPSG:4326", **{"from": "xx_test_source"}),
        lambda: Served(zipped("doc.kml", kml("<Placemark><name>a</name></Placemark>").decode())),
        "file_url",
        "a KMZ named by a stored listing the test writes",
    ),
    "stac": Case(source_spec("stac", STAC_ROOT, children=CHILDREN), Releases),
    "wms": Case(source_spec("wms", "https://x.test/wms"), lambda: Served(CAPABILITIES["wms"])),
    "wmts": Case(source_spec("wmts", "https://x.test/wmts"), lambda: Served(CAPABILITIES["wmts"])),
}


def parsed_from_store(lands: ConnectorAdapter, parses: ConnectorAdapter, folder: Path) -> Mapping[str, pa.Table]:
    """The tables `parses` gives from the units `lands` stored."""

    async def go() -> Mapping[str, pa.Table]:
        raw = StoreRaw(FsFiles(f"file://{folder}"))
        snapshot = await land(lands, raw, PLAIN)
        return parses.parse([(u, await raw.open(lands.source, u)) for u in snapshot.stored])

    return asyncio.run(go())
