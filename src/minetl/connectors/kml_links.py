"""A KML document that links to other files: `kml_links` lists them and `kml_link_files` reads them.

The first follows the documents (`.kml`) from the entry's address, `levels` deep, stores each as served and gives the
table `data`: a row for each file they link to, and for each of them that holds placemarks itself. The second is the
collection of those files, KMZ or KML, one unit each, so a run that is cut short asks only for the ones it lacks. Its
table `data` has the placemarks of all of them, each row with the address of its file.

Every link is on the host of the entry's address, and the number of links is bounded (`max_links`).
"""

from __future__ import annotations

import io
import json
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any, ClassVar, cast

import pyarrow as pa
from pydantic import Field

from minetl.connectors.drive import same_host
from minetl.connectors.file_tables import kml_root, placemarks
from minetl.connectors.gml import local_name
from minetl.connectors.kind import LISTED, Ask, Body, Collection, Fetched, Get, Kind, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, Format, Options, Probe
from minetl.connectors.registry import connector
from minetl.core.arrow import added
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError, UpstreamError

KML = "application/vnd.google-earth.kml+xml"
KMZ = "application/zip"
DOCUMENT = ".kml"  # a link to one is followed; any other is a file
LINK_ROWS = pa.schema([("url", pa.string()), ("name", pa.string()), ("document", pa.string())])
FILE_ROWS = pa.schema(
    [
        ("file_url", pa.string()),
        ("sha256", pa.string()),  # of the file
        added("feature_id", pa.string()),
        added("folder", pa.string()),
        ("name", pa.string()),
        ("description", pa.string()),
        ("properties", pa.string()),  # JSON: the placemark's other values
        added("geometry_wkb", pa.binary()),
        added("geometry_error", pa.string()),
        added("file_error", pa.string()),  # what of the file is not in the table, and why
    ]
)


def _root(body: bytes) -> ET.Element:
    """The document, refused when it is some other XML, as a web page in its place can be."""
    root = kml_root(body)
    if local_name(root.tag) != Format.KML:
        raise ChangedShapeError(f"the document is no KML: its root is {local_name(root.tag)!r}")
    return root


def _links(root: ET.Element, address: str) -> list[tuple[str | None, str]]:
    """The name and address of each network link of the document at `address`."""
    out: list[tuple[str | None, str]] = []
    for link in (e for e in root.iter() if local_name(e.tag) == "NetworkLink"):
        name = next((c.text for c in link if local_name(c.tag) == "name"), None)
        for href in (e for e in link.iter() if local_name(e.tag) == "href" and (e.text or "").strip()):
            relative = urllib.parse.quote((href.text or "").strip(), safe="%/:=&?~#+!$,;'@()*[]")
            out.append((name, same_host(urllib.parse.urljoin(address, relative), address, "a linked file")))
    return out


def _is_document(address: str) -> bool:
    return urllib.parse.urlsplit(address).path.lower().endswith(DOCUMENT)


class KmlLinksOptions(Options):
    """The keys of `options:` this kind reads. Any other key is refused."""

    levels: int = Field(default=1, ge=1)
    """The levels of KML documents that are followed, the entry's own the first; a link to a deeper one is refused."""
    max_links: int = Field(default=2000, ge=1)
    """The most links the documents may hold together: more is refused."""


@connector("kml_links")
class KmlLinks(Kind):
    """The files a KML document links to, through the documents it links to."""

    traits = Traits(storage=(Storage.REFERENCE, Storage.NEVER), is_listing=True)
    Options = KmlLinksOptions
    options: KmlLinksOptions
    lists_files = (DATA,)

    def _follow(self, get: Get) -> list[str]:
        """The addresses of the documents."""
        level, documents, count = [self.spec.url], [self.spec.url], 0
        for _ in range(self.options.levels):
            below: list[str] = []
            for address in level:
                links = _links(_root(get(Ask(address, hold=True)).body), address)
                count += len(links)
                if count > self.options.max_links:
                    raise ChangedShapeError(f"the documents hold over {self.options.max_links} links")
                below += [a for a in dict.fromkeys(a for _, a in links) if _is_document(a) and a not in documents]
                documents += [a for a in below if a not in documents]
            level = below
        if level:
            raise ChangedShapeError(f"{len(level)} documents are linked below level {self.options.levels}")
        return documents

    def mark(self, get: Get) -> Mapping[str, Probe]:
        bodies = b"".join(get(Ask(address, hold=True)).body for address in self._follow(get))
        return {DATA: Probe(fingerprint=sha256_hex(bodies), strong=False)}  # a file can change under its address

    def units(self, get: Get) -> Iterable[Unit]:
        for address in self._follow(get):
            path = address.removeprefix(urllib.parse.urljoin(address, "/"))
            yield Unit(path, address, Ask(address, hold=True), KML)  # `parse` resolves its links from its path

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        rows: list[dict[str, str | None]] = []
        for body in bodies:
            address, root = urllib.parse.urljoin(self.spec.url, "/") + body.table, _root(body.read())
            if any(local_name(e.tag) == "Placemark" for e in root.iter()):
                rows.append({"url": address, "name": None, "document": address})
            rows += [
                {"url": link, "name": name, "document": address}
                for name, link in _links(root, address)
                if not _is_document(link)
            ]
        return {DATA: pa.Table.from_pylist(rows, schema=LINK_ROWS)}


@connector("kml_link_files")
class KmlLinkFiles(Collection):
    """The files that `kml_links` lists, KMZ or KML, and the placemarks of all of them."""

    traits = Traits(storage=(Storage.KEEP,), keeps_validators=True)
    parse_version = "1"
    inputs: ClassVar[Mapping[str, tuple[str, ...]]] = {DATA: ("url",)}

    @property
    def _host(self) -> str:
        return urllib.parse.urljoin(self.spec.url, "/")

    def units(self, get: Get) -> Iterator[Unit]:
        tables = cast("Mapping[str, list[pa.Table]]", self.context.known[LISTED])[DATA]
        for url in sorted({str(url) for table in tables for url in table["url"].to_pylist()}):
            path = same_host(url, self.spec.url, "a listed file").removeprefix(self._host)
            media = KML if _is_document(url) else KMZ
            yield Unit(DATA, urllib.parse.quote(path, safe=""), Ask(url, max_bytes=self.options.max_bytes), media)

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        """The file, once it is seen to be a whole KML or KMZ. One that is not is that file's own failure: nothing of
        it is stored, and a later run asks again."""
        fetched = super().fetch(unit, get)
        for body in fetched.bodies:
            try:
                _root(_document(body))
            except ChangedShapeError as error:
                raise UpstreamError(str(error)) from None
        return fetched

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        rows: list[dict[str, Any]] = []
        for body in bodies:
            url = self._host + urllib.parse.unquote(body.key)
            rows += [{"file_url": url, "sha256": body.sha256, **row} for row in _rows(body.data, url, self.spec.crs)]
        return {DATA: pa.Table.from_pylist(rows, schema=FILE_ROWS)}


def _document(data: bytes | Path) -> bytes:
    """The KML of a file: the first one of a KMZ, which is the one its links and styles belong to, or the file."""
    body = data.read_bytes() if isinstance(data, Path) else data
    if not body.startswith(b"PK"):
        return body
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            name = next((n for n in archive.namelist() if n.lower().endswith(DOCUMENT)), None)
            document = archive.read(name) if name else None
    except Exception as exc:  # the bytes are in memory, so whatever is wrong is the file's: `zipfile` raises many kinds
        raise ChangedShapeError(f"the KMZ cannot be read: {type(exc).__name__}") from None
    if document is None:
        raise ChangedShapeError("the KMZ holds no KML")
    return document


def _rows(data: bytes | Path, url: str, crs: str | None) -> Iterator[dict[str, Any]]:
    """A row for each placemark of a file; for a file with none, one that says so."""
    root = _root(_document(data))
    # the links of a document were followed by the listing; those of any other file are not
    links = 0 if _is_document(url) else sum(local_name(e.tag) == "NetworkLink" for e in root.iter())
    error = f"it links to {links} more file(s), which are not read" if links else None
    found = placemarks(root, crs)
    if not found:
        yield {"file_error": error or "it holds no placemark"}
    for mark in found:
        values = {name: value[0] if len(value) == 1 else value for name, value in mark.values.items()}
        own = {name: values.pop(name) for name in ("name", "description") if isinstance(values.get(name), str)}
        yield {
            "feature_id": mark.feature_id,
            "folder": mark.folder or None,
            **own,
            "properties": json.dumps(values, ensure_ascii=False) if values else None,
            "geometry_wkb": mark.wkb,
            "geometry_error": mark.error,
            "file_error": error,
        }
