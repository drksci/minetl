"""`pinned` (SPEC-INGEST 4.4, ladder step 5): verify the stored object against the catalogue's pin, and read the
publisher's metadata (readable where the file is not) to report a change in its listed size or date."""

from __future__ import annotations

import hashlib

from .. import evidence


def stored(store, product_id: str, pin: dict, ext: str) -> bytes | None:
    """The stored original when it exists and its bytes hash to the pin, else None."""
    uri = evidence.uri_of(product_id, None, pin["sha256"], ext)
    if not store.exists(uri):
        return None
    data = store.read(uri)
    return data if hashlib.sha256(data).hexdigest() == pin["sha256"] and len(data) == pin["bytes"] else None


def metadata_change(pin: dict, listed: dict) -> str | None:
    """A sentence when the publisher's listed size or modified date differs from the pin, else None."""
    if listed.get("size") is not None and int(listed["size"]) != pin["bytes"]:
        return f"publisher lists {int(listed['size']):,} bytes, the pin is {pin['bytes']:,}"
    if pin.get("modified") and listed.get("modified") and str(listed["modified"])[:19] != str(pin["modified"])[:19]:
        return f"publisher lists modified {listed['modified']}, the pin is {pin['modified']}"
    return None
