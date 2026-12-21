"""`arcgis_service`: every layer and table of an ArcGIS REST MapServer or FeatureServer.

Paging is by object id (keyset: `oid > last`, ordered by oid), so it never skips or repeats a row whatever the
server's offset behaviour. `esridump` was not used: it does not let a failing geometry request be isolated
without losing the page, which the Queensland AbandonedMines layer 45 needs (see `_degraded`). Geometry is asked
for whole (no generalisation, no quantisation) in the layer's own reference system (`outSR` = its source wkid).
A row's stored form is {"attributes": {...}, "geometry": {...} | null}, the server's own JSON.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from typing import Iterator

from ..ladder import HttpError, Http
from . import Fetched, Table

DATA_TYPES = ("Feature Layer", "Table")
OID = "esriFieldTypeOID"


def _query(http: Http, base: str, **params) -> dict:
    return http.get_json(f"{base}/query", {"f": "json", **params})


def _count(http: Http, base: str) -> int:
    page = _query(http, base, where="1=1", returnCountOnly="true")
    if "error" in page:
        raise HttpError(None, f"count: {page['error'].get('message')}")
    return int(page["count"])


def _date(ms) -> str | None:
    if not isinstance(ms, (int, float)):
        return None
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def discover(product: dict, http: Http) -> list[Table]:
    base = product["url"].rstrip("/")
    root = http.get_json(base, {"f": "json"})
    if "error" in root:
        raise HttpError(None, f"service: {root['error'].get('message')}")
    tables = []
    include = {
        str(i) for i in product.get("include") or ()
    }  # layer ids: a service of dozens of layers is not described layer by layer
    for item in [*root.get("layers", []), *root.get("tables", [])]:
        if include and str(item["id"]) not in include:
            continue
        raw = http.get_bytes(f"{base}/{item['id']}", {"f": "json"})
        meta = json.loads(raw)
        if "error" in meta:
            raise HttpError(None, f"layer {item['id']}: {meta['error'].get('message')}")
        if meta.get("type") not in DATA_TYPES:
            tables.append(Table(str(item["id"]), meta.get("name", item["name"]), None, kind="group"))
            continue
        oid = next((f["name"] for f in meta.get("fields", []) if f["type"] == OID), meta.get("objectIdField"))
        sr = meta.get("sourceSpatialReference") or meta.get("extent", {}).get("spatialReference") or {}
        wkid = sr.get("wkid") or sr.get("latestWkid")
        tables.append(
            Table(
                id=str(item["id"]),
                name=meta.get("name", item["name"]),
                rows=_count(http, f"{base}/{item['id']}"),
                fields=[{"name": f["name"], "type": f["type"]} for f in meta.get("fields", [])],
                geometry=meta.get("geometryType"),
                modified=_date((meta.get("editingInfo") or {}).get("dataLastEditDate")),
                key=oid,
                kind="data",
                extra={
                    "meta": raw,
                    "wkid": wkid,
                    "max": int(meta.get("maxRecordCount") or 1000),
                    "crs": f"EPSG:{wkid}" if wkid else None,
                    "kind": meta.get("type"),
                },
            )
        )
    return tables


def _rows(http: Http, base: str, t: Table, page_size: int, window: int, f: Fetched) -> Iterator[dict]:
    oid, geo = t.key, t.geometry is not None
    common = {"outFields": "*", "orderByFields": oid, "resultRecordCount": page_size}
    if geo and t.extra.get("wkid"):
        common["outSR"] = t.extra["wkid"]
    last, total = None, 0
    while True:
        where = "1=1" if last is None else f"{oid}>{last}"
        page = _try(http, base, where=where, returnGeometry="true" if geo else "false", **common)
        if page is None and not geo:  # a table: the attributes by smaller windows
            feats = [{"attributes": a, "geometry": None} for a in _attributes(http, base, t, where, common, window)]
        elif page is None:  # the server fails this window with geometry: take the page degraded
            feats = _degraded(http, base, t, where, common, window, f)
        else:
            feats = [{"attributes": x["attributes"], "geometry": x.get("geometry")} for x in page["features"]]
        if not feats:
            return
        for row in feats:
            yield row
        total += len(feats)
        last = max(r["attributes"][oid] for r in feats)
        print(f"  {t.id}: {total:,} rows", file=sys.stderr)
        if len(feats) < page_size:
            return


def _try(http: Http, base: str, again: int = 2, **params) -> dict | None:
    """The page, or None when the server refuses it (an ArcGIS error body or HTTP 4xx other than 429) `again` more
    times after the first, with the client's backoff between: ArcGIS answers a passing overload with an error body and
    HTTP 200, which the client cannot tell from a real refusal. A transport failure after the retries is not a refusal:
    it raises."""
    for attempt in range(again + 1):
        try:
            page = _query(http, base, **params)
        except HttpError as e:
            if e.status is not None and 400 <= e.status < 500 and e.status != 429:
                page = {"error": {"code": e.status, "message": str(e)}}
            else:
                raise
        if "error" not in page:
            return page
        if attempt < again:
            http._backoff(attempt, f"ArcGIS error {page['error'].get('code')}")
    return None


def _attributes(http: Http, base: str, t: Table, where: str, common: dict, window: int) -> list[dict]:
    """The page's attributes without geometry. When the server refuses the page, its object ids are read first
    (`returnIdsOnly`, which carries no attributes), then their attributes by windows of `window` ids, a refused
    window halved down to a single row. A single row whose attributes the server refuses fails the table: it is never
    left out quietly."""
    oid = t.key
    page = _try(http, base, where=where, returnGeometry="false", **common)
    if page is not None:
        return [x["attributes"] for x in page["features"]]
    got = _try(http, base, where=where, returnIdsOnly="true")
    if got is None:
        raise HttpError(None, f"layer {t.id}: attributes and object ids refused where {where}")
    ids = sorted(got.get("objectIds") or [])[: common["resultRecordCount"]]
    out: list[dict] = []

    def cover(chunk: list[int]) -> None:
        p = _try(
            http,
            base,
            where=f"{oid}>={chunk[0]} AND {oid}<={chunk[-1]}",
            returnGeometry="false",
            **{**common, "resultRecordCount": len(chunk)},
        )
        if p is not None:
            out.extend(x["attributes"] for x in p["features"])
            return
        if len(chunk) == 1:
            raise HttpError(None, f"layer {t.id}: attributes refused for {oid} {chunk[0]} alone")
        cover(chunk[: len(chunk) // 2])
        cover(chunk[len(chunk) // 2 :])

    for i in range(0, len(ids), window):
        cover(ids[i : i + window])
    print(f"  {t.id}: page where {where} read in windows of {window} ids ({len(out):,} rows)", file=sys.stderr)
    return out


def _degraded(http, base, t, where, common, window, f: Fetched) -> list[dict]:
    """Attributes for the page without geometry (so the table stays complete; see `_attributes`), then geometry for what the server
    will give, by windows of object ids. A failing window is probed at five single rows; if all fail the window is
    taken as failing as a whole, else it is bisected. A row with no geometry keeps `null`: it is never given one.
    Each row left without geometry here is counted in `f.gaps`."""
    oid = t.key
    attrs = _attributes(http, base, t, where, common, window)
    geom: dict[int, dict] = {}

    def get(lo: int, hi: int):
        p = _try(
            http,
            base,
            again=0,
            where=f"{oid}>={lo} AND {oid}<={hi}",
            outFields=oid,
            returnGeometry="true",
            **({"outSR": common["outSR"]} if "outSR" in common else {}),
        )
        return None if p is None else {x["attributes"][oid]: x["geometry"] for x in p["features"] if x.get("geometry")}

    def cover(ids: list[int]) -> None:
        got = get(ids[0], ids[-1])
        if got is not None:
            geom.update(got)
            return
        if len(ids) == 1:
            return
        n = len(ids)
        if all(get(i, i) is None for i in sorted({ids[0], ids[n // 4], ids[n // 2], ids[(3 * n) // 4], ids[-1]})):
            return
        cover(ids[: n // 2])
        cover(ids[n // 2 :])

    ids = sorted(a[oid] for a in attrs)
    for i in range(0, len(ids), window):
        cover(ids[i : i + window])
    f.gaps += sum(1 for a in attrs if a[oid] not in geom)
    return [{"attributes": a, "geometry": geom.get(a[oid])} for a in attrs]


def fetch(product: dict, t: Table, http: Http, store=None) -> Fetched:
    base = f"{product['url'].rstrip('/')}/{t.id}"
    f = Fetched(meta=(t.extra["meta"], "layer.json"), step=1, crs=t.extra.get("crs"))
    page_size = min(int(product.get("page_size", 1000)), t.extra["max"])
    f.rows = _rows(http, base, t, page_size, int(product.get("geometry_window", 500)), f)
    f.attempts = [
        {"step": 1, "how": "plain", "host": http_host(base), "ok": True, "status": 200, "note": "paged by object id"}
    ]
    return f


def http_host(url: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(url).netloc
