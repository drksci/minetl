"""`package`: a file the publisher offers (a URL, a CKAN resource). The original bytes are the evidence; nothing is
extracted here. Steps 1 to 4 of the access ladder, then step 5, the pin (adapters/pinned.py)."""
from __future__ import annotations

import hashlib
import json
import pathlib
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
    return {"size": r.get("size"), "modified": r.get("last_modified") or r.get("created") or res.get("metadata_modified"),
            "name": r.get("name")}


def discover(product: dict, http: Http) -> list[Table]:
    info = listed(product, http)
    return [Table(id=table_id(product), name=info.get("name") or product["title"], rows=None, modified=info.get("modified"),
                  extra={"listed": info, "ext": ext_of(product)})]


def fetch(product: dict, t: Table, http: Http, store=None, ladder: Ladder | None = None) -> Fetched:
    pin, ext = product.get("pin"), ext_of(product)
    ladder = ladder or Ladder(http)
    if pin and store is not None:  # a pinned product never depends on step 3 or 4 succeeding that day
        data = pinned.stored(store, product["id"], pin, ext)
        if data is not None:
            return Fetched(original=(data, ext), step=5, note="verified against the pin",
                           attempts=[{"step": 5, "how": "pin", "host": "evidence", "ok": True, "status": None, "note": "stored object matches the pin"}])
    try:
        data, step = ladder.fetch_file(product["url"], alternatives=tuple(product.get("distributions") or ()),
                                       start=int(product.get("access_step", 1)), tool=product.get("tool"))
    except HttpError:
        raise PinNeeded(None, "no access step delivered the file and no stored object matches the pin; "
                              "supply a copy and pin it (D83 step 5)") from None
    if pin and (hashlib.sha256(data).hexdigest() != pin["sha256"] or len(data) != pin["bytes"]):
        raise ValueError(f"the file differs from the pin (sha256 {hashlib.sha256(data).hexdigest()[:12]}…, {len(data):,} bytes): "
                         "the publisher changed it; review and re-pin in the catalogue")
    return Fetched(original=(data, ext), step=step, attempts=ladder.attempts)
