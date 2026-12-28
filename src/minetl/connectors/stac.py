"""The `stac` connector kind: a static STAC catalogue, read with `pystac` through the shared client.

`url` is a catalogue or collection, and every document followed from it is on its host. The entry's `children` are
followed from it, one level each, to the catalogue whose items are the source:

    children: [latest, places, place]   a child's title or folder name, or `latest`, the one marked `latest: true`

- the change marker: the hash of the documents followed, so a new release marked latest is read with no change to the
  entry.
- the units: each document followed, as `catalogs`, then each item, as `items`, all stored as served.
- `parse()`: the table `data`, a row an item: `id`, `collection`, its dates, `properties` (JSON text), each asset with
  its address, and the footprint as `geometry_wkb`. No asset is asked for.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pystac ships partial types)
import json
import os
import posixpath
import urllib.parse
from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, cast

import pyarrow as pa

from minetl.connectors.drive import json_answer, same_host
from minetl.connectors.kind import Answer, Ask, Body, Get, Kind, PointsAt, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, GEOJSON, JSON, WGS84, Options, Probe
from minetl.connectors.registry import connector
from minetl.core.arrow import added
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError
from minetl.core.spatial import geojson_wkb

if TYPE_CHECKING:
    import pystac

LATEST = "latest"  # a step of `children`: the child the publisher marks as the latest
CATALOGS = "catalogs"  # the documents followed to the items
ITEMS = "items"
ASSET = pa.struct([(n, pa.string()) for n in ("name", "href", "type", "title")] + [("roles", pa.list_(pa.string()))])
ITEM_ROWS = pa.schema(
    [
        ("id", pa.string()),
        ("collection", pa.string()),
        ("datetime", pa.string()),
        ("start_datetime", pa.string()),
        ("end_datetime", pa.string()),
        ("properties", pa.string()),
        ("assets", pa.list_(ASSET)),
        added("geometry_wkb", pa.binary()),
    ]
)


class StacOptions(Options):
    """The keys of `options:` this kind reads. Any other key is refused."""

    children: tuple[str, ...] = ()
    """The children followed from `url` to the items, a level each: a title or folder name, or `latest`."""


def _reader(get: Get) -> pystac.StacIO:
    """Every document `pystac` reads comes through the shared client, once a run."""
    import pystac

    class Reader(pystac.StacIO):
        def read_text(self, source: pystac.link.HREF, *args: Any, **kwargs: Any) -> str:
            body = get(Ask(os.fspath(source), hold=True)).body
            if body.lstrip()[:1] == b"{":  # anything else is no document, which `_read` says
                json_answer(body, "a STAC document is cut short")
            return body.decode()

        def write_text(self, dest: pystac.link.HREF, txt: str, *args: Any, **kwargs: Any) -> None:
            raise NotImplementedError("a source is only read")

    return Reader()


def _folder(href: str) -> str:
    """The name a child is known by when it has no title: its folder, or a lone file's own stem."""
    folder, name = posixpath.split(urllib.parse.urlsplit(href).path)
    stem = name.rsplit(".", 1)[0]
    return posixpath.basename(folder) if stem in ("catalog", "collection") else stem


def _child(links: list[pystac.Link], step: str) -> str:
    """The address of the one child `step` names."""
    if step == LATEST:
        found = [link for link in links if link.extra_fields.get(LATEST) is True]
    else:
        found = [link for link in links if step in (link.title, _folder(link.href))]
    if len(found) != 1:
        raise ChangedShapeError(f"{len(found)} children are {step!r}, not one")
    return str(found[0].get_absolute_href())


def _read(href: str, reader: pystac.StacIO) -> pystac.STACObject:
    import pystac

    try:
        return pystac.read_file(href, stac_io=reader)
    except (pystac.STACError, ValueError, KeyError) as exc:
        raise ChangedShapeError(f"no STAC document: {type(exc).__name__}: {exc}"[:300]) from None


def _is_stac(answer: Answer) -> bool:
    return "stac_version" in (answer.data or {})


@connector("stac")
class StacConnector(Kind):
    """The items of a static STAC catalogue, each with the addresses of its assets."""

    traits = Traits(
        storage=(Storage.REFERENCE, Storage.NEVER),
        is_listing=True,
        points_at=PointsAt.LISTING,
        address=r"(?i)/(catalog|collection)\.json(?=$|\?)|/stac(?=/?($|\?))",
        answers=_is_stac,
    )
    Options = StacOptions
    options: StacOptions

    def _follow(self, get: Get) -> tuple[list[str], list[str]]:
        """(the addresses of the documents followed, those of the items of the last)."""
        import pystac

        reader, followed = _reader(get), [self.spec.url]
        document = _read(followed[0], reader)
        for step in self.options.children:
            child = _child(document.get_links(pystac.RelType.CHILD), step)
            followed.append(same_host(child, self.spec.url, "a child"))
            document = _read(followed[-1], reader)
        items = [
            same_host(str(link.get_absolute_href()), self.spec.url, "an item")
            for link in document.get_links(pystac.RelType.ITEM)
        ]
        return followed, items

    def mark(self, get: Get) -> Mapping[str, Probe]:
        followed, _ = self._follow(get)
        bodies = b"".join(get(Ask(href, hold=True)).body for href in followed)
        return {DATA: Probe(fingerprint=sha256_hex(bodies), strong=False)}  # an item can change under its address

    def licences(self, get: Get, page: Body | None) -> Iterable[str]:
        """The `license` of each document followed, which the marker asked for."""
        held = () if page else (get.held(Ask(href, hold=True)) for href in self._follow(get)[0])
        for one in held:
            if one:
                yield str(json.loads(one.reply.body).get("license") or "")

    def units(self, get: Get) -> Iterable[Unit]:
        followed, items = self._follow(get)
        for href in followed:
            yield Unit(CATALOGS, href, Ask(href, hold=True), JSON)
        for href in items:
            yield Unit(ITEMS, href, Ask(href), GEOJSON)

    def crs(self, table: str, bodies: Iterable[Body]) -> str | None:
        return WGS84  # a footprint is GeoJSON

    def key_column(self, table: str, parsed: pa.Table | None, bodies: Sequence[Body]) -> str | None:
        return "id"

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        rows = [_row(body.read()) for body in bodies if body.table == ITEMS]
        return {DATA: pa.Table.from_pylist(rows, schema=ITEM_ROWS)}


def _row(body: bytes) -> dict[str, Any]:
    import pystac

    served = cast("dict[str, Any]", json_answer(body, "a STAC item is cut short"))
    try:
        item = pystac.Item.from_dict(served)
        footprint = served.get("geometry")
        wkb = None if footprint is None else geojson_wkb(footprint)
    except (pystac.STACError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ChangedShapeError(f"no STAC item: {type(exc).__name__}: {exc}"[:300]) from None
    properties = cast("dict[str, Any]", served["properties"])
    return {
        "id": item.id,
        "collection": item.collection_id,
        **{name: properties.get(name) for name in ("datetime", "start_datetime", "end_datetime")},
        "properties": json.dumps(properties, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
        "assets": [
            {
                "name": name,
                "href": asset.get_absolute_href() or asset.href,
                "type": asset.media_type,
                "title": asset.title,
                "roles": asset.roles,
            }
            for name, asset in item.assets.items()
        ],
        "geometry_wkb": wkb,
    }
