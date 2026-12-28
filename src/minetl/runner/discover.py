"""`discover <url>`: what a publisher's server holds, without anyone reading it by hand. Walks an ArcGIS REST root,
folder, service or layer, a WFS, or an OGC API - Features root; lists every layer with its geometry, count, CRS and ID
field; marks the mine, deposit, working and tenure layers by a word list; writes draft catalogue entries for the marked
ones and runs `check` on each; a layer the catalogue already reads is named and not drafted again. No inference: a draft
carries only what the server states, and the report names what it did not state and what was guessed. Every request goes
through the shared client, never retried; after one refusal or one 500 the host is asked nothing more."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import tempfile
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import shapely
import yaml

from minetl.connectors import registry
from minetl.connectors.gml import gml_table, local_name
from minetl.connectors.kind import LayerList, PointsAt
from minetl.connectors.ports import JSON, HttpClient, geometry_column
from minetl.connectors.wfs import geojson_format, get_feature_formats
from minetl.contracts import ErrorClass
from minetl.contracts.states import NotFilled
from minetl.core.errors import MinetlError, RefusedError, TransientError
from minetl.core.http import HostStats, HttpResponse, Validators
from minetl.core.objects import ObjectStore
from minetl.landing.check import CheckResult, check
from minetl.landing.connector import adapter_of
from minetl.landing.ports import NOTHING_BEFORE, Adapter, Before, Drive, FetchUnit, UnitRecord, Watermark
from minetl.runner.catalogue import Catalogue
from minetl.runner.probe import HostRestingError, note_check, probe, refuse_resting

# A token of a layer's or service's name that starts with one of these, or is one of `WORDS`.
STEMS = (
    "mine", "mining", "quarr", "deposit", "tenement", "tenure", "claim", "lease", "shaft", "adit", "colliery",
    "working", "occurrence", "prospect", "concession", "concesion", "concess", "yacimiento", "cantera", "pedreira",
    "carriere", "gisement", "bergbau", "gruv", "kaivos", "kopal", "kamieniol", "atradn", "izrakten",
)  # fmt: skip
WORDS = frozenset({"aml", "mina", "minas", "mino"})
MAX_SERVICES = 200
PAGE_SIZE = 2000  # the connectors' own default; a server that allows fewer is asked for what it allows
REFUSED_CODES = frozenset({401, 403, 498, 499})  # an ArcGIS error body's own codes, served with status 200
STOP_CODES = REFUSED_CODES | {429, 500}
# what WFS capabilities write when there is no term
NO_TERMS = frozenset({"", "none", "no", "no conditions apply", "nil", "na", "n a", "-"})


class HostStoppedError(RuntimeError):
    """The host has refused or answered 500, and is asked nothing more."""


def _error_code(body: bytes) -> int | None:
    """The code of an ArcGIS `{"error": ...}` body."""
    if not body.lstrip().startswith(b'{"error"'):
        return None
    try:
        return int(json.loads(body)["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return None


class StoppingClient:
    """The shared client, never retrying, until a host refuses or answers 500 (or 429, too many requests); after that
    nothing more is sent. One serves the walk and the checks, so neither goes back to a host the other was turned away
    by."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http
        self.stopped = ""  # why, once it has

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        retries: int | None = None,  # never used: a stopping client does not ask twice
        max_bytes: int | None = None,
        alternates: Sequence[str] = (),
        byte_range: tuple[int, int] | None = None,
        to: Path | None = None,
    ) -> HttpResponse:
        if self.stopped:
            raise HostStoppedError(self.stopped)
        host = urllib.parse.urlsplit(url).netloc
        try:
            reply = self._http.get(
                url,
                params,
                validators=validators,
                retries=0,
                max_bytes=max_bytes,
                alternates=alternates,
                byte_range=byte_range,
                to=to,
            )
        except RefusedError:
            self.stopped = f"{host} refused a request"
            raise
        except TransientError as exc:
            if exc.status in STOP_CODES:
                self.stopped = f"{host} answered {exc.status}"
            raise
        if (code := _error_code(reply.body)) in STOP_CODES:
            self.stopped = f"{host} answered with error {code}"
        return reply

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        if self.stopped:
            raise HostStoppedError(self.stopped)
        return self._http.post(url, body, headers)

    def stats(self) -> Mapping[str, HostStats]:
        return self._http.stats()


def is_marked(*names: str) -> bool:
    for name in names:
        split = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
        plain = unicodedata.normalize("NFKD", split).encode("ascii", "ignore").decode().lower()
        if any(t in WORDS or t.startswith(STEMS) for t in re.split(r"[^a-z]+", plain)):
            return True
    return False


@dataclass
class Layer:
    name: str
    kind: str  # the catalogue kind
    url: str
    geometry: str = "-"
    count: int | None = None
    crs: str | None = None  # what an entry would carry: an EPSG code the server states
    id_field: str | None = None
    service: str = ""
    native_id: str | None = None  # only a key the server itself declares
    title: str = ""
    summary: str = ""  # the publisher's own description
    publisher: str = ""
    attribution: str = ""
    terms: str = ""  # the server's own words on licence or access, never read into a licence
    terms_url: str = ""
    options: dict[str, Any] = field(default_factory=dict[str, Any])

    @property
    def marked(self) -> bool:
        return is_marked(self.name, self.service)

    def is_named(self, wanted: str) -> bool:
        """By its name, or by the last part of its address (an ArcGIS layer number, a collection id)."""
        return wanted in (self.name, self.url.rstrip("/").rsplit("/", 1)[-1])

    def line(self) -> str:
        count = "-" if self.count is None else str(self.count)
        mark = "*" if self.marked else " "
        return (
            f"{mark} {self.name} | {self.geometry} | {count} | {self.crs or '-'} | {self.id_field or '-'} | {self.url}"
        )


@dataclass
class Walk:
    layers: list[Layer] = field(default_factory=list[Layer])
    problems: list[str] = field(default_factory=list[str])  # one line each
    kinds_of_failure: set[NotFilled] = field(default_factory=set[NotFilled])
    stopped: str = ""  # why the host was asked nothing more

    def reason(self) -> str:
        """Why nothing is marked, as far as this walk saw. It is for the person reading; nothing writes it down."""
        if NotFilled.BLOCKED in self.kinds_of_failure:
            return f"{NotFilled.BLOCKED} (unconfirmed: run probe --compare first)"
        return NotFilled.DOWN if NotFilled.DOWN in self.kinds_of_failure else NotFilled.NO_DATASET


class _Server:
    def __init__(self, http: HttpClient, work: Path, walk: Walk, every: bool, only: str | None) -> None:
        self.http, self.work, self.walk, self.every, self.only = http, work, walk, every, only

    def wants(self, layer: Layer) -> bool:
        """Whether a layer is worth its own requests: the named one, else a marked one (or every one)."""
        return layer.is_named(self.only) if self.only is not None else self.every or layer.marked

    def body(self, url: str, **params: str | int) -> bytes | None:
        """One answer, or None with the reason noted."""
        if params:
            joiner = "&" if "?" in url else "?"
            url = f"{url}{joiner}{urllib.parse.urlencode(params)}"
        try:
            return probe(url, self.http, self.work).body
        except (HostRestingError, HostStoppedError):
            raise
        except MinetlError as exc:
            if isinstance(exc, RefusedError):
                self.walk.kinds_of_failure.add(NotFilled.BLOCKED)
            elif isinstance(exc, TransientError):
                self.walk.kinds_of_failure.add(NotFilled.DOWN)
            self.walk.problems.append(f"{url}: {type(exc).__name__}: {exc}"[:300])
            return None

    def json(self, url: str, **params: str | int) -> dict[str, Any] | None:
        body = self.body(url, **params)
        if body is None:
            return None
        try:
            data = json.loads(body)
        except ValueError:
            self.walk.problems.append(f"{url}: not JSON")
            return None
        if not isinstance(data, dict):
            return None
        reply = cast("dict[str, Any]", data)
        if error := reply.get("error"):
            code = cast("dict[str, Any]", error).get("code") if isinstance(error, dict) else None
            self.walk.kinds_of_failure.add(NotFilled.BLOCKED if code in REFUSED_CODES else NotFilled.DOWN)
            self.walk.problems.append(f"{url}: error {error}"[:300])
            return None
        return reply


def _list(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    return cast("list[dict[str, Any]]", data.get(key) or [])


def _dict(data: dict[str, Any], key: str) -> dict[str, Any]:
    return cast("dict[str, Any]", data.get(key) or {})


def _epsg(reference: dict[str, Any] | None) -> str | None:
    code = (reference or {}).get("latestWkid") or (reference or {}).get("wkid")
    # Esri's own codes (above EPSG's range) are not EPSG codes
    return f"EPSG:{code}" if isinstance(code, int) and code < 32768 else None


def _words(html: object) -> str:
    """A server's statement as plain text on one line."""
    return " ".join(re.sub(r"<[^>]+>", " ", str(html or "")).split())[:600]


def _arcgis_service(server: _Server, url: str, kind: str, only: int | None = None) -> None:
    data = server.json(f"{url}/layers", f="json")
    if data is None:
        return
    parts = url.rstrip("/").split("/")
    described: list[Layer] = []  # all of them are listed, though a stop leaves some uncounted
    for meta in _list(data, "layers"):
        if meta.get("type") != "Feature Layer" or (only is not None and meta.get("id") != only):
            continue
        oid = meta.get("objectIdField") or next(
            (str(f["name"]) for f in _list(meta, "fields") if f.get("type") == "esriFieldTypeOID"), None
        )
        layer = Layer(
            name=str(meta.get("name")),
            kind=kind,
            url=f"{url}/{meta.get('id')}",
            geometry=str(meta.get("geometryType", "-")).removeprefix("esriGeometry"),
            crs=_epsg(meta.get("sourceSpatialReference") or _dict(meta, "extent").get("spatialReference")),
            id_field=oid,
            native_id=oid,
            service=parts[-2],
            attribution=_words(meta.get("copyrightText")),
            summary=_words(meta.get("description")),
        )
        if oid and oid.lower() != "objectid":
            layer.options["order_by"] = oid
        _page_size(layer, meta.get("maxRecordCount"))
        described.append(layer)
    server.walk.layers += described
    for layer in described:
        if server.only is not None and not layer.is_named(server.only):
            continue
        counted = server.json(f"{layer.url}/query", where="1=1", returnCountOnly="true", f="json")
        layer.count = counted.get("count") if counted else None


def _arcgis(server: _Server, url: str, kind: str) -> bool:
    clean = url.split("?")[0].rstrip("/")
    if service := re.match(r"(.*/(?:MapServer|FeatureServer))(?:/(\d+))?$", clean):
        _arcgis_service(server, service[1], kind, int(service[2]) if service[2] else None)
        return True
    root = clean[: clean.index("/rest/services") + len("/rest/services")]
    folders = [clean]
    services: dict[str, str] = {}
    while folders:
        folder = folders.pop(0)
        data = server.json(folder, f="json")
        if data is None:
            continue
        if folder == root:
            folders += [f"{root}/{name}" for name in cast("list[str]", data.get("folders") or [])]
        for entry in _list(data, "services"):
            # one server of a pair is read: the MapServer
            if entry.get("type") in ("MapServer", "FeatureServer") and services.get(str(entry["name"])) != "MapServer":
                services[str(entry["name"])] = str(entry["type"])
    for name, served in list(services.items())[:MAX_SERVICES]:
        _arcgis_service(server, f"{root}/{name}/{served}", kind)
    if len(services) > MAX_SERVICES:
        server.walk.problems.append(f"stopped after {MAX_SERVICES} of {len(services)} services; name a folder")
    return True


def _page_size(layer: Layer, allowed: object) -> None:
    """The page size the server says it allows, never more than the connectors ask for anyway."""
    if isinstance(allowed, int) and allowed > 0:
        layer.options["page_size"] = min(allowed, PAGE_SIZE)


def _count_default(root: ET.Element) -> int | None:
    """The WFS `CountDefault` constraint: the most features a page holds."""
    for node in root.iter():
        if local_name(node.tag) == "Constraint" and node.get("name") == "CountDefault":
            return next((int(t) for t in _texts(node, "DefaultValue") if t.isdigit()), None)
    return None


def _texts(node: ET.Element, tag: str) -> list[str]:
    return [(e.text or "").strip() for e in node.iter() if local_name(e.tag) == tag]


def gml_format(offered: list[str]) -> str | None:
    """The service's own name for GML, 3.2 before any other; None when it lists none."""
    names = [f for f in offered if "gml" in f.lower()]
    return next((f for f in names if re.search(r"3\.?2", f)), names[0] if names else None)


def _statement(root: ET.Element) -> str:
    """What the capabilities state on fees and access, when that is more than "none"."""
    said: list[str] = []
    for tag in ("Fees", "AccessConstraints"):
        for text in _texts(root, tag):
            if re.sub(r"[^a-z-]+", " ", text.lower()).strip() not in NO_TERMS:
                said.append(f"{tag}: {_words(text)}")
    return "; ".join(said)


def _wfs(server: _Server, url: str, kind: str) -> bool:
    base = url.split("?")[0]
    body = server.body(base, service="WFS", version="2.0.0", request="GetCapabilities")
    if body is None or b"WFS_Capabilities" not in body:
        return False
    root = ET.fromstring(body)
    offered, terms = get_feature_formats(root), _statement(root)
    publisher = next((t for t in _texts(root, "ProviderName") if t), "")
    for node in root.iter():
        if local_name(node.tag) != "FeatureType":
            continue
        text = {local_name(child.tag): (child.text or "").strip() for child in node}
        name, code = text.get("Name", ""), re.search(r"EPSG:+(\d+)$", text.get("DefaultCRS", ""))
        layer = Layer(name=name, kind=kind, url=base, crs=f"EPSG:{code[1]}" if code else None)
        layer.title, layer.publisher = text.get("Title", ""), publisher
        layer.summary = _words(text.get("Abstract"))
        if terms:
            layer.terms = terms
            layer.terms_url = f"{base}?service=WFS&version=2.0.0&request=GetCapabilities"
        layer.options["type_name"] = name
        _page_size(layer, _count_default(root))
        own = _texts(node, "Format")
        # GML only where the service offers no GeoJSON
        chosen = geojson_format(own or offered) or gml_format(own or offered)
        if chosen and chosen != JSON:
            layer.options["output_format"] = chosen
        server.walk.layers.append(layer)
        # a wanted layer only: two requests each, and a large server has hundreds of types
        if server.wants(layer):
            ask: dict[str, str | int] = {"service": "WFS", "version": "2.0.0", "request": "GetFeature"}
            ask["typeNames"] = name
            hits = server.body(base, **ask, resultType="hits")
            found = re.search(rb'numberMatched="(\d+)"', hits or b"")
            layer.count = int(found[1]) if found else None
            if (own or offered) and not chosen:
                server.walk.problems.append(f"{name}: the service lists no GeoJSON or GML format")
                continue
            _sample(server, base, layer, ask, chosen or JSON)
    return True


def _sample(server: _Server, base: str, layer: Layer, ask: dict[str, str | int], form: str) -> None:
    """One feature, for the geometry and a name that looks like a key: shown, never written into the entry."""
    ask = {**ask, "count": 1, "outputFormat": form}
    names: list[str] = []
    if "gml" in form.lower():  # as the connector reads it, in the CRS the entry will name
        body = server.body(base, **ask, **({"srsName": layer.crs} if layer.crs else {}))
        if body is None:
            return
        try:
            table = gml_table([body], layer.crs)
        except MinetlError as exc:
            server.walk.problems.append(f"{layer.name}: {type(exc).__name__}: {exc}"[:300])
            return
        names = table.column_names
        geometry = geometry_column(table.schema)
        if geometry and table.num_rows and (wkb := table[geometry][0].as_py()):
            layer.geometry = shapely.from_wkb(wkb).geom_type
    else:
        for feature in _list(server.json(base, **ask) or {}, "features")[:1]:
            layer.geometry = str(_dict(feature, "geometry").get("type", "-"))
            names = list(_dict(feature, "properties"))
    lower = {n.lower(): n for n in names}
    layer.id_field = next((lower[k] for k in ("objectid", "id", "gid", "fid", "ogc_fid") if k in lower), None)


def _licence_link(*documents: dict[str, Any]) -> tuple[str, str]:
    """(title, address) of the first `rel: license` link."""
    for document in documents:
        for link in _list(document, "links"):
            if link.get("rel") == "license" and link.get("href"):
                return _words(link.get("title") or link["href"]), str(link["href"])
    return "", ""


def _ogc(server: _Server, url: str, kind: str) -> bool:
    base = url.split("?")[0].rstrip("/").removesuffix("/collections")
    data = server.json(f"{base}/collections", f="json")
    if not data or "collections" not in data:
        return False
    for item in _list(data, "collections"):
        cid = str(item.get("id"))
        layer = Layer(name=str(item.get("title") or cid), kind=kind, url=f"{base}/collections/{cid}", service=cid)
        layer.terms, layer.terms_url = _licence_link(item, data)
        layer.summary = _words(item.get("description"))
        server.walk.layers.append(layer)
        if server.wants(layer):
            # no `crs`: the kind is read in CRS84 and refuses an entry that asks for it by name
            page = server.json(f"{layer.url}/items", limit=1, f="json") or {}
            layer.count = page.get("numberMatched")
            for feature in _list(page, "features")[:1]:
                layer.geometry = str(_dict(feature, "geometry").get("type", "-"))
                layer.id_field = "id" if "id" in feature else None
    return True


def walk(url: str, http: HttpClient, work: Path, *, every: bool = False, only: str | None = None) -> Walk:
    """Every layer the server lists. `only` names the one layer that is counted and sampled."""
    found = Walk()
    guard = http if isinstance(http, StoppingClient) else StoppingClient(http)
    server = _Server(guard, work, found, every, only)
    try:
        said = registry.kind_of_address(url)
        kind = said[0] if said else ""
        traits = registry.traits(kind)
        if traits.points_at is PointsAt.LISTING:
            found.problems.append(f"{url}: kind {kind} is a listing, not a server's layers; `add` drafts it")
        else:
            for listing in (traits.lists_layers,) if traits.lists_layers else _TRIED:
                if _WALKERS[listing](server, url, registry.kind_that_lists(listing)):
                    break
    except HostRestingError as exc:
        found.kinds_of_failure.add(NotFilled.DOWN)
        found.problems.append(str(exc))
    except HostStoppedError:
        pass  # the reason is on the client, and the request that caused it is among the problems
    found.stopped = guard.stopped
    return found


_WALKERS: dict[LayerList, Callable[[_Server, str, str], bool]] = {
    LayerList.REST_DIRECTORY: _arcgis,
    LayerList.FEATURE_TYPES: _wfs,
    LayerList.FEATURE_COLLECTIONS: _ogc,
}
_TRIED = (LayerList.FEATURE_COLLECTIONS, LayerList.FEATURE_TYPES)  # in turn, for an address that says no protocol


def slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:60] or "layer"


def prefix_of(url: str) -> str:
    """`<country>_<agency>` guessed from the host; `--prefix` is better."""
    labels = (urllib.parse.urlsplit(url).hostname or "host").split(".")
    country = labels[-1] if len(labels[-1]) == 2 else "xx"
    generic = {"www", "gis", "maps", "services", "server", "geoserver", "com", "org", "net", "gov", "edu", "go", "gob"}
    agency = next((p for p in labels[:-1] if p not in generic), labels[0])
    return f"{country}_{slug(agency)}"


def missing(entry: dict[str, Any], layer: Layer) -> list[str]:
    """What the server did not state for a draft, and what was guessed: a person checks each before it is merged."""
    host = urllib.parse.urlsplit(layer.url).hostname
    absent = [k for k in ("crs", "native_id", "summary") if k not in entry] + ["language"]
    is_server = registry.traits(layer.kind).points_at is PointsAt.SERVER
    if (
        is_server
        and "page_size" in registry.options_model(layer.kind).model_fields
        and "page_size" not in layer.options
    ):
        absent.append("page_size")
    if layer.count is None:
        absent.append("count")
    guessed = ["country", "cadence"] + (["publisher"] if entry["publisher"] == host else [])
    lines = [f"not stated: {', '.join(absent)}", f"guessed: {', '.join(guessed)}"]
    if layer.id_field and not layer.native_id:
        lines.append(f"possible key, not written: {layer.id_field}")
    if "licence_statement" in entry or "attribution" in entry:
        lines.append("read the server's statement for a licence")
    return lines


def _address(url: str) -> str:
    """One spelling of an address: no scheme, no trailing slash, the two servers of an ArcGIS pair as one."""
    parts = urllib.parse.urlsplit(url)
    path = parts.path.rstrip("/").replace("/FeatureServer", "/MapServer")
    return f"{parts.netloc.lower()}{path}" + (f"?{parts.query}" if parts.query else "")


def keys_of(kind: str, url: str, options: Mapping[str, Any]) -> list[tuple[str, str]]:
    """What an entry reads, as (address, part) pairs: two entries with one pair read the same thing."""
    base, traits = _address(url), registry.traits(kind)
    if traits.layers_option and options.get(traits.layers_option):
        return [(base + traits.layer_path.format(n), "") for n in cast("list[Any]", options[traits.layers_option])]
    return [(base, str(options.get(traits.part_option) or ""))]


def catalogued(catalog: Path) -> tuple[set[str], dict[tuple[str, str], str]]:
    """(every source id, what each entry reads -> its id)."""
    ids: set[str] = set()
    reads: dict[tuple[str, str], str] = {}
    for path in sorted((catalog / "sources").glob("*.yaml")):
        data = cast("dict[str, Any]", yaml.load(path.read_text(), Loader=yaml.CSafeLoader) or {})
        for sid, entry in data.items():
            ids.add(sid)
            body = cast("dict[str, Any]", entry) if isinstance(entry, dict) else {}
            if url := body.get("url"):
                options = cast("dict[str, Any]", body.get("options") or {})
                for key in keys_of(str(body.get("kind")), str(url), options):
                    reads.setdefault(key, sid)
    return ids, reads


def in_catalogue(layer: Layer, reads: Mapping[tuple[str, str], str]) -> str | None:
    """The id of the entry that already reads this layer."""
    keys = keys_of(layer.kind, layer.url, layer.options)
    return next((reads[key] for key in keys if key in reads), None)


def new_id(prefix: str, name: str, taken: Iterable[str]) -> str:
    stem = sid = f"{prefix}_{slug(name)}"
    n = 2
    while sid in taken:
        sid, n = f"{stem}_{n}", n + 1
    return sid


def drafts(
    layers: list[Layer], prefix: str, taken: set[str], licence: str | None = None, by: str = "discover"
) -> dict[str, dict[str, Any]]:
    """An entry each. `licence` is what a person gave; without one, none is named from the server's words."""
    out: dict[str, dict[str, Any]] = {}
    today = datetime.now(UTC).date()
    for layer in layers:
        sid = new_id(prefix, layer.name, taken | out.keys())
        count = "Count not read." if layer.count is None else f"{layer.count} features on {today}."
        entry: dict[str, Any] = {
            "title": layer.title or layer.name,
            "summary": layer.summary,
            "publisher": layer.publisher or urllib.parse.urlsplit(layer.url).hostname,
            "country": prefix.split("_")[0].upper(),
            "url": layer.url,
            "kind": layer.kind,
            "options": layer.options,
            "native_id": layer.native_id,
            "crs": layer.crs,
            "cadence": "irregular",
            "role": "primary",
            "verified": True,
            "verified_on": today,
            # terms the server states are for a person to read: until then no licence is named from them
            "licence": licence or ("unclear" if layer.terms else "not stated"),
            "licence_statement": layer.terms,
            "licence_statement_url": layer.terms_url,
            "attribution": layer.attribution,
            "redistribute": "unclear",
            "note": f"{count} Drafted by {by}.",
        }
        out[sid] = {k: v for k, v in entry.items() if v not in (None, "", {})}
    return out


Check = Callable[[Path, str], tuple[bool, str]]


class _Keeping:
    """An adapter that keeps the tables `check` parsed, for their columns and types."""

    def __init__(self, inner: Adapter) -> None:
        self.inner, self.source, self.params = inner, inner.source, inner.params
        self.tables: Mapping[str, pa.Table] = {}

    async def probe(self) -> Watermark:
        return await self.inner.probe()

    def units(self, drive: Drive, before: Before = NOTHING_BEFORE) -> AsyncGenerator[FetchUnit, None]:
        return self.inner.units(drive, before)

    def fetch(self, unit: FetchUnit) -> AsyncIterator[bytes]:
        return self.inner.fetch(unit)

    def parse(self, bodies: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        self.tables = self.inner.parse(bodies)
        return self.tables


@dataclass(frozen=True)
class Checked:
    result: CheckResult
    line: str
    tables: Mapping[str, pa.Table] = field(default_factory=dict[str, pa.Table])


def check_draft(catalog: Path, source: str, http: HttpClient, staging: ObjectStore, work: Path) -> Checked:
    """`check` on an entry of a catalogue folder. An entry no connector can be built for fails as `invalid`. A resting
    host is not asked, and how one that was asked answered is recorded, as `check` does."""
    try:
        plan = Catalogue(catalog).source(source)
        refuse_resting(plan.entry.url, work, datetime.now(UTC))
        adapter = _Keeping(adapter_of(plan.entry.spec, http, staging, limit=1, to_end=True))
        expect = (plan.entry.native_id,) if plan.entry.native_id else ()
        result = asyncio.run(check(cast("Adapter", adapter), expect_columns=expect))  # check reads four of its methods
    except HostRestingError as exc:
        return Checked(CheckResult(False, reason=str(exc)), f"{source}: {exc}"[:300])
    except (MinetlError, KeyError, ValueError) as exc:
        why = f"{type(exc).__name__}: {exc}"
        return Checked(CheckResult(False, ErrorClass.INVALID.value, why), f"{source}: needs a reader ({why})"[:300])
    if result.error_class != ErrorClass.INVALID:  # which a client that has stopped asking also gives
        note_check(plan.entry.url, work, result.error_class, result.failure)
    verdict = "ok" if result.is_ok else result.error_class
    detail = f" [{result.detail}]" if result.detail else ""
    line = f"{source}: {verdict} rows={result.row_count} {result.reason}{detail}"[:300]
    return Checked(result, line, adapter.tables)


@contextmanager
def trial_catalog(catalog: Path, entries: Mapping[str, Mapping[str, Any]]) -> Generator[Path]:
    """A temporary copy of the catalogue with drafted entries in their country's file, the only source file copied:
    an entry is looked for in every one, and reading them all takes seconds."""
    text = yaml.safe_dump(dict(entries), sort_keys=False, allow_unicode=True, width=1000)
    with tempfile.TemporaryDirectory() as tmp:
        trial = Path(tmp) / "catalog"
        name = f"{next(iter(entries)).split('_')[0]}.yaml"
        others = {p.name for p in (catalog / "sources").glob("*.yaml")} - {name}
        shutil.copytree(catalog, trial, ignore=shutil.ignore_patterns(*others))
        country = trial / "sources" / name
        before = country.read_text() if country.is_file() else ""
        country.write_text(f"{before.rstrip()}\n{text}")
        yield trial


def discover(
    url: str,
    http: HttpClient,
    work: Path,
    catalog: Path,
    check: Check,
    *,
    prefix: str | None,
    out: Path | None,
    every: bool = False,
) -> list[str]:
    """The report, one line a thing."""
    guard = http if isinstance(http, StoppingClient) else StoppingClient(http)
    found = walk(url, guard, work, every=every)
    lines = [f"problem: {p}" for p in found.problems]
    lines += [layer.line() for layer in found.layers]
    marked = [layer for layer in found.layers if every or layer.marked]
    if found.stopped:
        lines.append(f"stopped: {found.stopped}; nothing more is asked of it")
    if not marked:
        return [*lines, f"layers={len(found.layers)} marked=0 reason: {found.reason()}"]
    prefix = prefix or prefix_of(url)
    taken, reads = catalogued(catalog)
    held = [(layer, sid) for layer in marked if (sid := in_catalogue(layer, reads))]
    lines += [f"already in the catalogue: {layer.name} at {layer.url} as {sid}" for layer, sid in held]
    marked = [layer for layer in marked if not in_catalogue(layer, reads)]
    if not marked:
        return [*lines, f"layers={len(found.layers)} marked=0 catalogued={len(held)}"]
    entries = drafts(marked, prefix, taken)
    text = yaml.safe_dump(entries, sort_keys=False, allow_unicode=True, width=1000)
    out = out or work / "discover" / f"{prefix}.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    passed = 0
    with trial_catalog(catalog, entries) as trial:
        checked = 0
        for sid in entries:
            if guard.stopped:
                break
            ok, line = check(trial, sid)
            checked, passed = checked + 1, passed + ok
            lines.append(line)
    if checked < len(entries):
        if not found.stopped:
            lines.append(f"stopped: {guard.stopped}; nothing more is asked of it")
        lines.append(f"{len(entries) - checked} drafts not checked")
    lines += [
        f"{sid}: {'; '.join(missing(entry, layer))}"
        for (sid, entry), layer in zip(entries.items(), marked, strict=True)
    ]
    summary = f"layers={len(found.layers)} marked={len(marked)} check_ok={passed} drafts={out}"
    if held:
        summary += f" catalogued={len(held)}"
    return [*lines, summary]
