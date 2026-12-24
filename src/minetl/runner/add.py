"""`add <url> --licence <id>`: one source's catalogue entry and a first mapping, drafted and proved.

The kind is recognised from the address, else from one answer. A server's layers are listed by `discover` and nothing
is drafted until one is named. The drafts are written under the work folder, never into the catalogue: a person reads
the suggestions and moves both files in, and that pull request is the review. `check` runs on the entry in a temporary
copy of the catalogue. Nothing is guessed silently: what was not found is left out and named; the licence is what the
person gave; no judgement (`not_filled`) is ever written."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyogrio and pyarrow ship partial types)
import json
import re
import shutil
import tempfile
import urllib.parse
import zipfile
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, cast

import pyarrow as pa
import yaml
from pyproj import CRS
from pyproj.exceptions import CRSError

from minetl.connectors import registry
from minetl.connectors.kind import Answer, PointsAt
from minetl.connectors.ports import Format, HttpClient, geometry_column
from minetl.contracts.states import NotFilled
from minetl.core.errors import MinetlError, RefusedError, UpstreamError
from minetl.core.http import HostStats, HttpResponse, Validators, is_html
from minetl.core.objects import ObjectStore
from minetl.runner.discover import (
    Layer,
    StoppingClient,
    catalogued,
    check_draft,
    drafts,
    in_catalogue,
    missing,
    prefix_of,
    trial_catalog,
    walk,
)
from minetl.runner.probe import HostRestingError, probe, refuse_resting

ANSWERED = "answered: a plain request from our client (rung 1 of D83)"
REFUSED = (
    "refused: a plain request from our client (rung 1 of D83) was refused; nothing more is asked of the host and "
    "nothing is worked round. Next: python -m minetl.runner probe --compare {url}"
)
NOT_FILE = frozenset(
    {"pdf", "doc", "docx", "xls", "xlsx", "html", "htm", "tif", "tiff", "jpg", "png", "kmz", Format.XML}
)
# the standard keys of any CKAN 2.x, as the catalogue's own portal entries write them
CKAN_FIELDS: dict[str, Any] = {
    "record": {
        "native_id": ["name"],
        "title": ["title"],
        "notes": ["notes"],
        "record_type": ["type"],
        "owner": ["author", "maintainer"],
        "start_date": ["metadata_created"],
        "modified_at": ["metadata_modified"],
        "licence": ["license_title", "license_id"],
        "licence_url": ["license_url"],
        "is_open": ["isopen"],
        "landing": "{base}/dataset/{name}",
    },
    "file": {
        "file_id": ["id"],
        "name": ["name", "description"],
        "format": ["format"],
        "size": ["size"],
        "urls": ["url"],
    },
}
# a column's name (lower case, words joined by `_`) -> the site attribute it may state
NAMES = {
    "name": ("name", "site_name", "mine_name", "occurrence_name", "occur_name", "deposit_name"),
    "commodities_raw": ("commodity", "commodities", "commodity_names", "mineral", "minerals"),
    "status_raw": ("status", "mine_status", "site_status"),
    "locality": ("locality",),
    "description": ("description",),
    # only where the name states the unit
    "depth_m": ("depth_m",),
    "length_m": ("length_m",),
    "width_m": ("width_m",),
    "discovery_year": ("discovery_year",),
}


class NoDraftError(Exception):
    """Why nothing was drafted, in the lines to print."""

    def __init__(self, *lines: str) -> None:
        super().__init__(*lines)
        self.lines = list(lines)


def _no_connector(kind: str) -> NoDraftError:
    return NoDraftError(f"kind: {kind}; `add` has no connector for it, nothing drafted")


def _ending(path: str) -> str:
    return PurePosixPath(path).suffix.lower().lstrip(".")


def kind_of_address(url: str) -> str | None:
    """The kind an address says it is, or the ending of a file nothing reads; None when only an answer can tell."""
    parts = urllib.parse.urlsplit(url)
    found = registry.kind_of_address(parts.path + (f"?{parts.query}" if parts.query else ""))
    ending = _ending(parts.path)
    if ending in NOT_FILE and (found is None or found[1] < len(parts.path)):
        return ending
    return found[0] if found else None


def _kind_of_answer(reply: HttpResponse) -> str:
    """The kind an answer is, or the name of what has no connector."""
    body = reply.body.lstrip()
    head = body[:4096].lower()
    if body.startswith(b"%PDF"):
        return "pdf"
    data = None
    if body.startswith(b"{"):
        try:
            data = cast("dict[str, Any]", json.loads(body))
        except ValueError:
            return "unreadable JSON"
    content = reply.headers.get("content-type", "").split(";")[0]
    if found := registry.kind_of_answer(Answer(body, head, data, content)):
        return found
    if is_html(body):
        return "html"
    return "json" if data is not None else content or "unknown"


# -- a server ---------------------------------------------------------------------------------------------------------


def _picked(url: str, kind: str, layer: str | None) -> tuple[str, str | None]:
    """(the address to walk, the layer it or `--layer` names)."""
    traits = registry.traits(kind)
    path = url.split("?")[0].rstrip("/")
    if traits.layer_in_path and (found := re.search(traits.layer_in_path, path)):
        return found.groupdict().get("server") or url, layer or urllib.parse.unquote(found["layer"])
    asked = {k.lower(): v for k, v in urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query)}
    return url, next((v for v in (layer, *(asked.get(name) for name in traits.layer_in_query)) if v), None)


def _from_server(
    url: str, kind: str, http: StoppingClient, work: Path, layer: str | None, reads: Mapping[tuple[str, str], str]
) -> tuple[Layer | None, list[str]]:
    """The one layer to draft, or None with the list to choose from."""
    address, wanted = _picked(url, kind, layer)
    found = walk(address, http, work, only=wanted)
    lines = [f"problem: {p}" for p in found.problems]
    if found.stopped or (not found.layers and NotFilled.BLOCKED in found.kinds_of_failure):
        why = [f"stopped: {found.stopped}"] if found.stopped else []
        raise NoDraftError(*lines, *why, REFUSED.format(url=url), "nothing drafted")
    if not found.layers:
        raise NoDraftError(*lines, f"no layer was listed: {found.reason()}; nothing drafted")
    if wanted is None:
        for one in found.layers:
            held = in_catalogue(one, reads)
            lines.append(one.line() + (f" | in the catalogue as {held}" if held else ""))
        return None, [*lines, f"layers={len(found.layers)}; name one with --layer <name or number>"]
    named = [one for one in found.layers if one.is_named(wanted)]
    if len(named) != 1:
        which = [one.line() for one in named]
        raise NoDraftError(*lines, *which, f"{len(named)} layers are called {wanted!r}; give the layer's own address")
    return named[0], lines


# -- a CKAN record ----------------------------------------------------------------------------------------------------


def _from_ckan(url: str, kind: str, http: StoppingClient, work: Path) -> tuple[Layer, list[str]]:
    parts = urllib.parse.urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    if parts.path.endswith("/action/package_show"):
        name = dict(urllib.parse.parse_qsl(parts.query)).get("id", "")
        bases = [origin + parts.path.split("/api/")[0]]
    else:
        before, _, after = parts.path.partition("/dataset/")
        name = after.split("/")[0]
        # some portals show their pages under a path the API is not under
        bases = list(dict.fromkeys([origin + before, origin]))
    record, base, show = None, "", ""
    for base in bases:
        show = f"{base}/api/3/action/package_show?{urllib.parse.urlencode({'id': name})}"
        try:
            reply = json.loads(probe(show, http, work).body)
        except UpstreamError as exc:
            if exc.status != 404:
                raise
            continue
        except ValueError:
            continue
        if isinstance(reply, dict) and cast("dict[str, Any]", reply).get("success"):
            record = cast("dict[str, Any]", cast("dict[str, Any]", reply)["result"])
            break
    if record is None:
        raise NoDraftError("kind: unknown; no CKAN API answered for this dataset page, nothing drafted")
    name = str(record.get("name") or name)
    stated = record.get("license_title") or record.get("license_id")
    layer = Layer(
        name=name,
        kind=kind,
        url=base,
        title=str(record.get("title") or ""),
        summary=" ".join(str(record.get("notes") or "").split())[:600],
        publisher=str(cast("dict[str, Any]", record.get("organization") or {}).get("title") or ""),
        terms=f"license_title: {stated}" if stated else "",
        terms_url=show if stated else "",
        native_id="name",
        options={"where": f'name:"{name}"', "fields": CKAN_FIELDS},
    )
    files = cast("list[dict[str, Any]]", record.get("resources") or [])
    formats = Counter(str(f.get("format") or "?").lower() for f in files)
    listed = ", ".join(f"{k} {n}" for k, n in sorted(formats.items()))
    lines = [f"the record lists {len(files)} files ({listed}); add a file by its own address to read what is in it"]
    return layer, lines


# -- a file -----------------------------------------------------------------------------------------------------------


class _Held:
    """The client, answering for a file already downloaded from the copy, so `check` does not fetch it again."""

    def __init__(self, http: HttpClient, url: str, path: Path) -> None:
        self._http, self._url, self._path = http, url, path

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        retries: int | None = None,
        max_bytes: int | None = None,
        alternates: Sequence[str] = (),
        byte_range: tuple[int, int] | None = None,
        to: Path | None = None,
    ) -> HttpResponse:
        if url != self._url or params or byte_range:
            return self._http.get(
                url,
                params,
                validators=validators,
                retries=retries,
                max_bytes=max_bytes,
                alternates=alternates,
                byte_range=byte_range,
                to=to,
            )
        if to is None:
            return HttpResponse(200, {}, self._path.read_bytes())
        shutil.copyfile(self._path, to)
        return HttpResponse(200, {}, b"")

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        return self._http.post(url, body, headers)

    def stats(self) -> Mapping[str, HostStats]:
        return self._http.stats()


def _epsg(crs: object) -> str | None:
    if not crs:
        return None
    try:
        code = CRS.from_user_input(str(crs)).to_epsg()
    except CRSError:
        return None
    return f"EPSG:{code}" if code else None


def _layers_crs(datasets: Sequence[tuple[str, str | None]]) -> str | None:
    """The one EPSG code every dataset (path, layer) states, else None."""
    import pyogrio  # loaded here: see gml.py

    found = {_epsg(pyogrio.read_info(path, layer=layer).get("crs")) for path, layer in datasets}
    return found.pop() if len(found) == 1 else None


def _in_zip(path: Path) -> tuple[dict[str, Any], str | None]:
    """The options and CRS of a zip."""
    import pyogrio

    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    inside = f"/vsizip/{{{path.resolve()}}}/"
    if shapes := sorted(n for n in names if n.lower().endswith(".shp")):
        return {"format": Format.SHAPEFILE, "archive": "zip"}, _layers_crs([(inside + n, None) for n in shapes])
    folders = (PurePosixPath(n).parts for n in names)
    bases = sorted({"/".join(p[: i + 1]) for p in folders for i, part in enumerate(p) if part.lower().endswith(".gdb")})
    if bases:
        datasets = [(inside + b, str(layer)) for b in bases for layer, _ in pyogrio.list_layers(inside + b)]
        return {"format": Format.GDB, "archive": "zip"}, _layers_crs(datasets)
    readable = [n for n in names if _ending(n) in (Format.GPKG, Format.GEOJSON, Format.CSV, Format.KML)]
    if len(readable) != 1:
        shown = ", ".join(readable[:10]) or ", ".join(sorted({_ending(n) or "?" for n in names}))
        raise NoDraftError(f"the zip holds {len(readable)} files that can be read ({shown}); nothing drafted")
    return {"format": _ending(readable[0]), "archive": "zip", "member": readable[0]}, None


def _file_options(path: Path) -> tuple[dict[str, Any], str | None]:
    """The `file` connector's options and the CRS the file states, by what the file holds."""
    with path.open("rb") as file:
        head = file.read(4096)
    start = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if head.startswith(b"PK\x03\x04"):
        return _in_zip(path)
    if head.startswith(b"SQLite format 3"):
        import pyogrio

        return {"format": Format.GPKG}, _layers_crs([(str(path), str(n)) for n, _ in pyogrio.list_layers(path)])
    if start.startswith(b"{"):
        try:
            data = cast("dict[str, Any]", json.loads(path.read_bytes()))
        except ValueError:
            raise _no_connector("unreadable JSON") from None
        if data.get("type") != "FeatureCollection":
            raise _no_connector("json")
        named = cast("dict[str, Any]", (data.get("crs") or {}).get("properties") or {}).get("name")
        return {"format": Format.GEOJSON}, _epsg(named)
    if start.startswith(b"<"):
        if b"<kml" in head:
            return {"format": Format.KML}, None
        raise _no_connector("html" if b"<html" in head.lower() else "xml (its record element is not known)")
    first = head.split(b"\n", 1)[0]
    delimiter = max((",", ";", "\t", "|"), key=lambda d: first.count(d.encode()))
    if not first.count(delimiter.encode()):
        raise _no_connector("unknown")
    return {"format": Format.CSV} | ({} if delimiter == "," else {"delimiter": delimiter}), None


def _from_file(url: str, kind: str, path: Path) -> tuple[Layer, list[str]]:
    try:
        options, crs = _file_options(path)
    except zipfile.BadZipFile:
        raise _no_connector("unreadable zip") from None
    options["format"] = str(options["format"])  # the draft is written as YAML, which knows no enumeration
    name = urllib.parse.unquote(PurePosixPath(urllib.parse.urlsplit(url).path).stem) or "data"
    return Layer(name=name, kind=kind, url=url, crs=crs, options=options), []


# -- a listing --------------------------------------------------------------------------------------------------------


def _from_listing(url: str, kind: str, layer: str | None) -> tuple[Layer, list[str]]:
    """The listing's own address as it is, limited to a layer when the address or `--layer` names one."""
    traits = registry.traits(kind)
    wanted = _picked(url, kind, layer)[1]
    if wanted and not traits.layers_option:
        raise NoDraftError(f"--layer is for a server that lists layers, and this is {kind}")
    name = wanted or urllib.parse.unquote(PurePosixPath(urllib.parse.urlsplit(url).path).stem) or "data"
    options = {traits.layers_option: [wanted]} if wanted else {}
    return Layer(name=name, kind=kind, url=url, options=options), []


# -- the mapping ------------------------------------------------------------------------------------------------------


def _words(column: str) -> str:
    split = re.sub(r"([a-z])([A-Z])", r"\1_\2", column)
    return re.sub(r"[^a-z0-9]+", "_", split.lower()).strip("_")


def _fits(value_type: str, column: pa.DataType) -> bool:
    if value_type in ("quantity", "time", "count"):
        return pa.types.is_integer(column) or pa.types.is_floating(column) or pa.types.is_decimal(column)
    return pa.types.is_string(column) or pa.types.is_large_string(column)


def suggestions(table: pa.Table, attributes: Mapping[str, str], crs: str | None) -> dict[str, Any]:
    """Column -> the rule suggested for it, by its name and type. An attribute is suggested once."""
    out: dict[str, Any] = {}
    used: set[str] = set()
    geometry = geometry_column(table.schema)
    for field in table.schema:
        if field.name == geometry:
            if crs:
                out[field.name] = {"map": "position", "geometry": True, "crs": crs}
            continue
        for attribute, names in NAMES.items():
            if attribute in used or attribute not in attributes or _words(field.name) not in names:
                continue
            if _fits(attributes[attribute], field.type):
                used.add(attribute)
                out[field.name] = (
                    [{"map": "commodities_raw"}, {"map": "commodity", "term": {"by_name": "commodity"}}]
                    if attribute == "commodities_raw"
                    else {"map": attribute}
                )
    return out


def _flow(value: object) -> str:
    text = yaml.safe_dump(value, default_flow_style=True, sort_keys=False, allow_unicode=True, width=10**6)
    return text.removesuffix("\n...\n").strip()


def draft_mapping(
    catalog: Path, source: str, entry: Mapping[str, Any], tables: Mapping[str, pa.Table]
) -> tuple[str, list[str]]:
    """The mapping's text, every line of it a suggestion, and what to say about it."""
    model = cast("dict[str, Any]", yaml.safe_load((catalog / "model" / "attributes.yaml").read_text()))
    attributes = {
        str(a["id"]): str(a.get("value_type", "text"))
        for a in cast("list[dict[str, Any]]", model["attributes"])
        if a.get("entity") == "site"
    }
    crs = entry.get("crs")
    said: list[str] = []
    # these formats are longitude and latitude by their own standard when they name nothing else
    written = cast("dict[str, Any]", entry.get("options") or {}).get("format")
    standard = registry.traits(str(entry["kind"])).standard_crs or (
        "EPSG:4326" if written in (Format.GEOJSON, Format.KML) else ""
    )
    if not crs and standard:
        crs = standard
        said.append(f"mapping crs: {standard}, the format's own standard; the publisher names none")
    country = str(entry["country"]).lower()
    text = [
        f"# Mapping, format 2, for {source}: drafted by add. Every line marked `suggested` is a reading of a column's",
        "# name and type, not of its values: check each before merging. Columns not named stay in source/ only.",
        "format: 2",
        f"product: {source}",
        "mapping_version: 1",
        f"jurisdiction: {country}",
        "tables:",
    ]
    for name, table in tables.items():
        found = suggestions(table, attributes, str(crs) if crs else None)
        key = str(entry.get("native_id") or "")
        row: dict[str, Any] = {"kind": "site", "namespace": source}
        if key in table.column_names:
            row["key"] = [key]
            found = {key: {"key": "native_id"}} | {c: v for c, v in found.items() if c != key}
        else:
            said.append(f"{name}: no key column; its rows state nothing until one is named (`key: native_id`)")
        text += [f"  {_flow(name)}:", "    disposition: map", f"    row: {_flow(row)}  # suggested", "    columns:"]
        text += [f"      {_flow(column)}: {_flow(rule)}  # suggested" for column, rule in found.items()]
        if not found:
            text[-1] = "    columns: {}"
        for column, rule in found.items():
            if column != key:
                rules = cast("list[dict[str, Any]]", rule if isinstance(rule, list) else [rule])
                said.append(f"suggested: {name}.{column} -> {', '.join(str(r['map']) for r in rules)}")
        unmatched = [c for c in table.column_names if c not in found]
        if unmatched:
            said.append(f"no suggestion: {', '.join(f'{name}.{c}' for c in unmatched)}")
        geometry = geometry_column(table.schema)
        if geometry in unmatched:
            said.append(f"{name}.{geometry}: its CRS was not found, so no position is suggested")
    return "\n".join(text) + "\n", said


# -- the command ------------------------------------------------------------------------------------------------------


def _draft(
    url: str,
    found: Layer,
    licence: str,
    prefix: str | None,
    http: HttpClient,
    work: Path,
    catalog: Path,
    staging: ObjectStore,
) -> tuple[list[str], int]:
    taken, reads = catalogued(catalog)
    if held := in_catalogue(found, reads):
        raise NoDraftError(f"already in the catalogue as {held}; nothing drafted")
    prefix = prefix or prefix_of(url)
    [(sid, entry)] = drafts([found], prefix, taken, licence, by="add").items()
    with trial_catalog(catalog, {sid: entry}) as trial:
        checked = check_draft(trial, sid, http, staging, work)
    mark = checked.result.watermark
    if mark and mark.value is not None:
        strength = "strong (a change date or content hash)" if mark.is_strong else "weak (a count)"
        entry["note"] += f" Change marker: {strength}."
    folder = work / "add" / sid
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    draft = folder / "entry.yaml"
    draft.write_text(yaml.safe_dump({sid: entry}, sort_keys=False, allow_unicode=True, width=1000))
    lines = [ANSWERED, f"kind: {entry['kind']}", f"id: {sid}", f"entry: {draft}", *missing(entry, found)]
    mapping: Path | None = None
    if registry.traits(entry["kind"]).points_at in (PointsAt.RECORD, PointsAt.LISTING):
        lines.append("no mapping: what it lists is read without one")
    elif checked.tables:
        mapping = folder / "mapping.yaml"
        text, said = draft_mapping(catalog, sid, entry, checked.tables)
        mapping.write_text(text)
        lines += [f"mapping: {mapping}", *said]
    else:
        lines.append("no mapping: no table was read")
    lines.append(f"check: {checked.line}")
    if not checked.result.is_ok:
        return [*lines, "next: fix the draft; it did not pass `check`"], 1
    step = f"next: check the drafts, append {draft} to catalog/sources/{sid.split('_')[0]}.yaml"
    if mapping:
        step += f", copy {mapping} to catalog/mappings/{sid}.yaml"
    return [*lines, f"{step}, open a pull request; once merged, `run {sid}`"], 0


def add(
    url: str,
    licence: str,
    http: HttpClient,
    work: Path,
    catalog: Path,
    staging: ObjectStore,
    *,
    layer: str | None = None,
    prefix: str | None = None,
) -> tuple[list[str], int]:
    """(the report, one line a thing; the exit code). One client: a host that refuses is not asked again."""
    guard = StoppingClient(http)
    licence = licence.strip() or "not stated"
    work.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            refuse_resting(url, work, datetime.now(UTC))  # a listing is asked only by `check`
            held = Path(tmp) / "download"
            kind = kind_of_address(url)
            if kind is None:
                reply = probe(url, guard, work)
                held.write_bytes(reply.body)
                kind = _kind_of_answer(reply)
            elif registry.traits(kind).points_at is PointsAt.FILE:
                probe(url, guard, work, to=held)
            client: HttpClient = guard
            points_at = registry.traits(kind).points_at
            if points_at is PointsAt.SERVER:
                found, said = _from_server(url, kind, guard, work, layer, catalogued(catalog)[1])
                if found is None:
                    return said, 0
            elif points_at is PointsAt.LISTING:
                found, said = _from_listing(url, kind, layer)
            elif layer is not None:
                raise NoDraftError(f"--layer is for a server, and this is {kind}")
            elif points_at is PointsAt.RECORD:
                found, said = _from_ckan(url, kind, guard, work)
            elif points_at is PointsAt.FILE:
                found, said = _from_file(url, kind, held)
                client = _Held(guard, url, held)
            else:
                raise _no_connector(kind)
            lines, code = _draft(url, found, licence, prefix, client, work, catalog, staging)
            return [*said, *lines], code
    except NoDraftError as exc:
        return exc.lines, 1
    except RefusedError as exc:
        return [f"problem: {type(exc).__name__}: {exc}"[:300], REFUSED.format(url=url), "nothing drafted"], 1
    except (MinetlError, HostRestingError) as exc:
        return [f"problem: {type(exc).__name__}: {exc}"[:300], "nothing drafted"], 1
