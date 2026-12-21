"""`wfs_service`: every feature type of an OGC WFS 2.0 (GeoServer and compatible).

Capabilities are read with OWSLib from bytes our own throttled client fetched (OWSLib would otherwise issue its own
requests, outside the host pause and the budget). DescribeFeatureType is fetched the same way, kept as evidence and
read here: OWSLib's `get_schema` issues its own request and returns no raw bytes. GetFeature is paged with `count`
and `startIndex`, sorted on the unique key, as GeoJSON in the type's own default CRS (`srsName`).
A row's stored form is {"id": ..., "geometry": ... | null, "properties": {...}}.
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from typing import Iterator

from owslib.wfs import WebFeatureService

from ..catalog import safe_id
from ..ladder import Http, HttpError
from . import Fetched, Table

XSD = "{http://www.w3.org/2001/XMLSchema}"
KEY_NAMES = ("objectid", "ogc_fid", "fid", "id", "gml_id", "eno", "identifier", "gid")
BASE = {"service": "WFS", "version": "2.0.0"}


def _crs(content) -> str | None:
    opts = getattr(content, "crsOptions", None) or []
    if not opts:
        return None
    first = opts[0]
    code = first.getcode() if hasattr(first, "getcode") else str(first)
    return str(code)


def parse_describe(raw: bytes) -> tuple[list[dict], str | None]:
    """(fields, geometry type) from a DescribeFeatureType XML schema."""
    fields, geometry = [], None
    for el in ET.fromstring(raw).iter(f"{XSD}element"):
        name, typ = el.get("name"), el.get("type")
        if not name or not typ:
            continue
        local = typ.split(":")[-1]
        if typ.startswith("gml:") and local.endswith("PropertyType"):
            geometry = local[: -len("PropertyType")]
        elif not typ.startswith("gml:"):
            fields.append({"name": name, "type": local})
    return fields, geometry


def pick_key(fields: list[dict], wanted: str | None) -> str | None:
    names = {f["name"].lower(): f["name"] for f in fields}
    if wanted:
        return wanted
    return next((names[k] for k in KEY_NAMES if k in names), None)


def _hits(http: Http, url: str, name: str) -> int | None:
    raw = http.get_bytes(url, {**BASE, "request": "GetFeature", "typeNames": name, "resultType": "hits"})
    m = re.search(rb'numberMatched="(\d+)"', raw) or re.search(rb'numberOfFeatures="(\d+)"', raw)
    return int(m.group(1)) if m else None


def discover(product: dict, http: Http) -> list[Table]:
    url = product["url"]
    caps = http.get_bytes(url, {**BASE, "request": "GetCapabilities"})
    wfs = WebFeatureService(url, version="2.0.0", xml=caps)
    wanted = product.get("namespaces")
    include = set(
        product.get("include") or ()
    )  # feature types by full or local name: a large server is not described type by type
    tables = []
    for name in sorted(wfs.contents):
        if wanted and name.split(":")[0] not in wanted:
            continue
        if include and name not in include and name.split(":")[-1] not in include:
            continue
        content = wfs.contents[name]
        try:
            describe = http.get_bytes(url, {**BASE, "request": "DescribeFeatureType", "typeNames": name})
            rows = _hits(http, url, name)
        except HttpError as e:  # the service lists a type it will not serve: recorded, never silent (sync reports it)
            if e.status is None:
                raise
            tables.append(Table(id=safe_id(name), name=name, rows=None, kind="refused", extra={"error": str(e)}))
            continue
        try:
            fields, geometry = parse_describe(describe)
        except ET.ParseError:
            fields, geometry = [], None
        key = pick_key(fields, (product.get("keys") or {}).get(safe_id(name)))
        tables.append(
            Table(
                id=safe_id(name),
                name=name,
                rows=rows,
                fields=fields,
                geometry=geometry,
                key=key,
                extra={"meta": describe, "crs": _crs(content), "title": getattr(content, "title", None)},
            )
        )
    ids = [t.id for t in tables]
    if len(ids) != len(set(ids)):
        raise ValueError(f"feature type names collide after safe_id: {sorted(i for i in ids if ids.count(i) > 1)}")
    return tables


def _rows(http: Http, url: str, t: Table, page_size: int, f: Fetched) -> Iterator[dict]:
    start, total = 0, 0
    while True:
        params = {
            **BASE,
            "request": "GetFeature",
            "typeNames": t.name,
            "outputFormat": "application/json",
            "count": page_size,
            "startIndex": start,
        }
        if t.key:
            params["sortBy"] = t.key
        if t.extra.get("crs"):
            params["srsName"] = t.extra["crs"]
        page = http.get_json(url, params)
        feats = page.get("features", [])
        for x in feats:
            yield {"id": x.get("id"), "geometry": x.get("geometry"), "properties": x.get("properties")}
        total += len(feats)
        print(f"  {t.id}: {total:,} rows", file=sys.stderr)
        if len(feats) < page_size:
            return
        start += len(feats)


def fetch(product: dict, t: Table, http: Http, store=None) -> Fetched:
    f = Fetched(meta=(t.extra["meta"], "describe.xml"), step=1, crs=t.extra.get("crs"))
    f.rows = _rows(http, product["url"], t, int(product.get("page_size", 1000)), f)
    f.attempts = [
        {
            "step": 1,
            "how": "plain",
            "host": _host(product["url"]),
            "ok": True,
            "status": 200,
            "note": "paged by startIndex",
        }
    ]
    return f


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(url).netloc
