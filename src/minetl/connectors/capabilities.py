"""Map and tile services, read by their capabilities document (the kinds `wms` and `wmts`). The document is the
publisher's listing: it is stored as served and read by OWSLib, which is given the stored bytes and sends nothing. No
map and no tile is asked for.

    layers: [a, b]   the layers the entry reads, by the service's names; without it, every layer

`url` is the service's address, or the address of the capabilities document itself (`....xml`, or one that already says
`request=GetCapabilities`).

- the change marker: the hash of the capabilities document.
- the table `layers`, a row a layer: `name`, `title`, `abstract`, `styles`, `formats`, the addresses, `geometry_wkb`
  (the box the service states, in longitude and latitude), `fees` and `access_constraints` as served.
"""

from __future__ import annotations

import contextlib
import xml.etree.ElementTree as ET
from abc import abstractmethod
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, ClassVar

import pyarrow as pa

from minetl.connectors.gml import local_name
from minetl.connectors.kind import Answer, Ask, Body, Get, Kind, PointsAt, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import WGS84, LayeredOptions, Probe
from minetl.core.arrow import added
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError, HtmlAnswerError
from minetl.core.http import is_html
from minetl.core.spatial import box_wkb

LAYERS = "layers"  # the table of a service's layers
XML = "application/xml"
TEXTS = pa.list_(pa.string())


def constraints(get: Get, ask: Ask) -> Iterator[str]:
    """The `AccessConstraints` and `Fees` of the capabilities document that `get` holds, if it does."""
    if held := get.held(ask):
        with contextlib.suppress(ET.ParseError):  # no such document: for its reader to refuse
            for element in ET.fromstring(held.reply.body).iter():
                if local_name(element.tag) in ("AccessConstraints", "Fees"):
                    yield "".join(element.itertext())


def columns(*own: pa.Field[Any]) -> pa.Schema:
    """The columns of a layer table; `own` are those of one protocol."""
    text = pa.string()
    return pa.schema(
        [
            pa.field("name", text),
            pa.field("title", text),
            pa.field("abstract", text),
            pa.field("styles", TEXTS),
            pa.field("formats", TEXTS),
            pa.field("addresses", TEXTS),
            *own,
            added("geometry_wkb", pa.binary()),
            pa.field("fees", text),
            pa.field("access_constraints", text),
        ]
    )


def capabilities_traits(*, layer_in_query: str, address: str, answers: Callable[[Answer], bool]) -> Traits:
    """The traits of a service listed by its capabilities; the arguments are what one protocol has of its own."""
    return Traits(
        storage=(Storage.REFERENCE, Storage.NEVER),
        is_listing=True,
        layers_option="layers",
        layer_path="#{}",
        points_at=PointsAt.LISTING,
        layer_in_query=(layer_in_query,),
        address=address,
        answers=answers,
    )


def layer_row(
    name: str, layer: Any, said: Any, *, formats: Any, addresses: Sequence[str], **own: Any
) -> dict[str, Any]:
    """The row of a layer as OWSLib gives it and its service's identification (`said`); `own` are the protocol's."""
    box = getattr(layer, "boundingBoxWGS84", None)  # stated in longitude and latitude
    return {
        "name": name,
        "title": layer.title,
        "abstract": layer.abstract,
        "styles": list(layer.styles),
        "formats": formats,
        "addresses": addresses,
        **own,
        "geometry_wkb": None if box is None else box_wkb(*box),
        "fees": getattr(said, "fees", None),
        "access_constraints": getattr(said, "accessconstraints", None),
    }


@dataclass(frozen=True)
class Read:
    """What a protocol reads from its document: a row a layer by name, and its other tables."""

    layers: Mapping[str, Mapping[str, Any]]
    tables: Mapping[str, pa.Table]


class CapabilitiesKind(Kind):
    """A service that says what it holds in one capabilities document."""

    Options = LayeredOptions
    options: LayeredOptions
    schema: ClassVar[pa.Schema]

    @abstractmethod
    def capabilities_url(self) -> str:
        """The address that asks the service at `url` for its capabilities."""

    @abstractmethod
    def read(self, body: bytes) -> Read:
        """What the stored document says, with no request."""

    def _ask(self) -> Ask:
        url = self.spec.url
        stated = url.partition("?")[0].lower().endswith(".xml") or "request=getcapabilities" in url.lower()
        return Ask(url if stated else self.capabilities_url(), hold=True)

    def mark(self, get: Get) -> Mapping[str, Probe]:
        return {LAYERS: Probe(fingerprint=sha256_hex(get(self._ask()).body), strong=True)}

    def units(self, get: Get) -> Iterable[Unit]:
        yield Unit(LAYERS, "capabilities", self._ask(), XML)

    def licences(self, get: Get, page: Body | None) -> Iterable[str]:
        return () if page else constraints(get, self._ask())

    def crs(self, table: str, bodies: Iterable[Body]) -> str | None:
        return WGS84  # of a layer's `WGS84BoundingBox`, whatever the entry's

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        (body,) = [b.read() for b in bodies]
        if is_html(body):
            raise HtmlAnswerError(f"the service answered HTML, not capabilities ({len(body)} bytes)")
        try:
            found = self.read(body)
        except (ChangedShapeError, ImportError):  # OWSLib missing here is no fault of the document
            raise
        except Exception as exc:  # OWSLib meets a document that is not what it expects with whatever breaks first
            raise ChangedShapeError(f"the capabilities cannot be read: {type(exc).__name__}: {exc}"[:300]) from None
        wanted = self.options.layers or tuple(found.layers)
        if missing := [name for name in wanted if name not in found.layers]:
            raise ChangedShapeError(f"the service no longer lists the layer {', '.join(map(repr, missing))}")
        rows = [found.layers[name] for name in wanted]
        return {LAYERS: pa.Table.from_pylist([dict(r) for r in rows], schema=self.schema), **found.tables}
