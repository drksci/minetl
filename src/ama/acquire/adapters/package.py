"""`package`: a file the publisher offers (a URL, a CKAN resource). The original bytes are the evidence; nothing is
extracted here. Steps 1 to 4 of the access ladder, then step 5, the pin (adapters/pinned.py).

Two search modes land a catalogue's records as rows (the index of a report system: metadata only, never the files):
  mode: ckan_search     url = the CKAN action API base; `searches: {table: {fq: "type:report"}}`; paged by key
                        (keyset: sorted on `id`, each page asks for ids after the last one seen, so a record added or
                        re-indexed while paging can neither repeat nor shift a page); a row is the package record as
                        the portal gives it
  mode: dspace_search   url = the DSpace 7+ REST base; `searches: {table: {scope: <collection uuid>}}`; paged with
                        `page`/`size`; a row is the item object (its metadata map included)
Both take `snapshot_lag_hours`: a cut-off date `lag` hours before now, applied to the count and to every page
(CKAN `metadata_created`, DSpace `dc.date.accessioned_dt`), so a portal that grows during a long fetch still adds up.
The table's publisher count is the portal's own total; landed rows must equal it, and a repeated id fails the table."""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys
from typing import Iterator
from urllib.parse import urlsplit

from ..catalog import safe_id
from ..ladder import Http, HttpError, Ladder, PinNeeded
from . import Fetched, Table, pinned


def table_id(product: dict) -> str:
    return safe_id(product.get("table_id") or pathlib.PurePosixPath(urlsplit(product["url"]).path).stem)


def ext_of(product: dict) -> str:
    return product.get("ext") or pathlib.PurePosixPath(urlsplit(product["url"]).path).suffix.lstrip(".") or "bin"


def listed(product: dict, http: Http) -> dict:
    """What the publisher's metadata says about the file: {size, modified, name}; {} when it cannot be read."""
    if not product.get("metadata_url"):
        return {}
    try:
        res = http.get_json(product["metadata_url"]).get("result", {})
    except (HttpError, ValueError):
        return {}
    items = res.get("resources") or []
    r = next((x for x in items if x.get("url") == product["url"]), items[0] if items else {})
    return {
        "size": r.get("size"),
        "modified": r.get("last_modified") or r.get("created") or res.get("metadata_modified"),
        "name": r.get("name"),
    }


SEARCH_MODES = ("ckan_search", "dspace_search")


def _qs(base: str, path: str) -> str:
    return base.rstrip("/") + "/" + path


def ckan_fq(fq: str, cut: str | None = None, after: str | None = None) -> str:
    """The Solr filter of one CKAN page: the search's own filter, the snapshot cut-off, and the keyset bound. Every
    clause is required (`+`), so the result does not depend on the portal's default operator."""
    parts = [f"+({fq})"]
    if cut:
        parts.append(f"+metadata_created:[* TO {cut}]")
    if after is not None:
        parts.append(f'+id:{{"{after}" TO *]')
    return " ".join(parts) if len(parts) > 1 else fq


def _ckan(product: dict, http: Http, name: str, rows: int, cut: str | None = None, after: str | None = None) -> dict:
    fq = ckan_fq(product["searches"][name]["fq"], cut, after)
    res = http.get_json(_qs(product["url"], "package_search"), {"fq": fq, "rows": rows, "start": 0, "sort": "id asc"})
    if not res.get("success"):
        raise HttpError(None, f"CKAN refused the search for {name}: {str(res.get('error'))[:100]}")
    return res["result"]


def _dspace(product: dict, http: Http, name: str, page: int, size: int, cut: str | None = None) -> dict:
    scope = product["searches"][name]["scope"]
    params = {"scope": scope, "dsoType": "ITEM", "page": page, "size": size, "sort": "dc.date.accessioned,ASC"}
    if cut:  # a snapshot: only items accessioned before the cut-off, so a collection that grows during a long fetch still adds up
        params["query"] = f"dc.date.accessioned_dt:[* TO {cut}]"
    res = http.get_json(_qs(product["url"], "discover/search/objects"), params)
    return res["_embedded"]["searchResult"]


def _cut(product: dict) -> str | None:
    """The snapshot cut-off (UTC, `snapshot_lag_hours` before now, so the portal's index has caught up), or None."""
    hours = product.get("snapshot_lag_hours")
    if hours is None:
        return None
    import datetime as dt

    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=float(hours))).strftime("%Y-%m-%dT%H:%M:%SZ")


def _search_tables(product: dict, http: Http) -> list[Table]:
    ckan = product["mode"] == "ckan_search"
    out = []
    for name, spec in product["searches"].items():
        cut = _cut(product)
        if ckan:
            n, key = int(_ckan(product, http, name, 0, cut)["count"]), "id"
        else:
            n, key = int(_dspace(product, http, name, 0, 1, cut)["page"]["totalElements"]), "uuid"
        out.append(
            Table(id=safe_id(name), name=spec.get("name", name), rows=n, key=key, extra={"search": name, "cut": cut})
        )
    return out


def _search_rows(product: dict, t: Table, http: Http) -> Iterator[dict]:
    ckan, size = (
        product["mode"] == "ckan_search",
        int(product.get("page_size", 1000 if product["mode"] == "ckan_search" else 100)),
    )
    name, seen, got, last = t.extra["search"], set(), 0, None
    while True:
        if ckan:
            items = _ckan(product, http, name, size, t.extra.get("cut"), last)["results"]
            back = [x[t.key] for x in items if last is not None and x[t.key] <= last]
            if back:  # the portal ignored the keyset bound: it would page forever or repeat
                raise ValueError(
                    f"{t.id}: the portal repeated {t.key} {back[0]} while paging (at or before the last seen, {last}); "
                    "the count check cannot be trusted"
                )
            if items:
                last = max(x[t.key] for x in items)
        else:
            items = [
                o["_embedded"]["indexableObject"]
                for o in _dspace(product, http, name, got // size, size, t.extra.get("cut"))
                .get("_embedded", {})
                .get("objects", [])
            ]
        for x in items:
            if x[t.key] in seen:
                raise ValueError(
                    f"{t.id}: the portal repeated {t.key} {x[t.key]} while paging; the count check cannot be trusted"
                )
            seen.add(x[t.key])
            yield x
        got += len(items)
        print(f"  {t.id}: {got:,} rows", file=sys.stderr)
        if len(items) < size or (t.rows is not None and got >= t.rows):
            return


def discover(product: dict, http: Http) -> list[Table]:
    if product.get("mode") in SEARCH_MODES:
        return _search_tables(product, http)
    info = listed(product, http)
    return [
        Table(
            id=table_id(product),
            name=info.get("name") or product["title"],
            rows=None,
            modified=info.get("modified"),
            extra={"listed": info, "ext": ext_of(product)},
        )
    ]


def fetch(product: dict, t: Table, http: Http, store=None, ladder: Ladder | None = None) -> Fetched:
    if product.get("mode") in SEARCH_MODES:
        host = urlsplit(product["url"]).netloc
        return Fetched(
            rows=_search_rows(product, t, http),
            step=1,
            attempts=[
                {
                    "step": 1,
                    "how": "plain",
                    "host": host,
                    "ok": True,
                    "status": 200,
                    "note": f"{product['mode']}, paged",
                }
            ],
        )
    pin, ext = product.get("pin"), ext_of(product)
    ladder = ladder or Ladder(http)
    if pin and store is not None:  # a pinned product never depends on step 3 or 4 succeeding that day
        data = pinned.stored(store, product["id"], pin, ext)
        if data is not None:
            return Fetched(
                original=(data, ext),
                step=5,
                note="verified against the pin",
                attempts=[
                    {
                        "step": 5,
                        "how": "pin",
                        "host": "evidence",
                        "ok": True,
                        "status": None,
                        "note": "stored object matches the pin",
                    }
                ],
            )
    try:
        data, step = ladder.fetch_file(
            product["url"],
            alternatives=tuple(product.get("distributions") or ()),
            start=int(product.get("access_step", 1)),
            tool=product.get("tool"),
        )
    except HttpError:
        raise PinNeeded(
            None,
            "no access step delivered the file and no stored object matches the pin; "
            "supply a copy and pin it (D83 step 5)",
        ) from None
    if pin and (hashlib.sha256(data).hexdigest() != pin["sha256"] or len(data) != pin["bytes"]):
        raise ValueError(
            f"the file differs from the pin (sha256 {hashlib.sha256(data).hexdigest()[:12]}…, {len(data):,} bytes): "
            "the publisher changed it; review and re-pin in the catalogue"
        )
    return Fetched(original=(data, ext), step=step, attempts=ladder.attempts)
