"""Evidence store (SPEC-INGEST 4.5): immutable objects addressed by their hash, through the `Store` port.

    ama://evidence/<product>/<sha256>.<ext>                     an original file, byte for byte
    ama://evidence/<product>/<table>/<sha256>.ndjson.zst        a service table: one canonical JSON row per line
    ama://evidence/<product>/<table>/<sha256>.layer.json | .describe.xml   what the service said about the table

The hash of a table is taken over the canonical rows (sorted keys, no spaces, UTF-8, one per line, in the
publisher's key order) of **every** page, before compression, so it does not depend on the compressor.
Writing is `if_absent`: an existing hash is never rewritten.
"""
from __future__ import annotations

import hashlib
import io
import json
from typing import Iterable, NamedTuple

import zstandard

from ..store import FsspecStore, Store

LAYER = "evidence"
ZSTD_LEVEL = 10


class Obj(NamedTuple):
    role: str       # original | data | meta
    uri: str
    sha256: str
    bytes: int      # size of the content before compression
    rows: int | None
    written: bool   # False when the object already existed


def evidence_store(base: str | None = None) -> Store:
    """The store for layer `evidence`: `catalog/storage.yaml`, or `base` (a path or fsspec URL) when given."""
    from ..store import open_store
    if base is None:
        return open_store()
    if "://" not in base:
        import pathlib
        base = pathlib.Path(base).resolve().as_uri()
    return FsspecStore({"layers": {LAYER: {"base": base}}})


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def uri_of(product: str, table: str | None, sha: str, ext: str) -> str:
    return f"ama://{LAYER}/{product}/{table + '/' if table else ''}{sha}.{ext}"


def _put(store: Store, uri: str, data: bytes) -> bool:
    if store.exists(uri):
        return False
    try:
        store.write(uri, data, if_absent=True)
    except FileExistsError:
        return False
    return True


def write_original(store: Store, product: str, data: bytes, ext: str) -> Obj:
    sha = hashlib.sha256(data).hexdigest()
    uri = uri_of(product, None, sha, ext)
    return Obj("original", uri, sha, len(data), None, _put(store, uri, data))


def write_meta(store: Store, product: str, table: str, data: bytes, ext: str) -> Obj:
    sha = hashlib.sha256(data).hexdigest()
    uri = uri_of(product, table, sha, ext)
    return Obj("meta", uri, sha, len(data), None, _put(store, uri, data))


class TableWriter:
    """Accumulates canonical rows (hash and compressed bytes); nothing reaches the store until `commit`, so a
    table that fails its completeness check leaves no object behind."""

    def __init__(self):
        self._hash, self._buf = hashlib.sha256(), io.BytesIO()
        self._z = zstandard.ZstdCompressor(level=ZSTD_LEVEL).stream_writer(self._buf, closefd=False)
        self.rows = self.size = 0

    def add(self, rows: Iterable[dict]) -> None:
        for row in rows:
            line = canonical(row) + b"\n"
            self._hash.update(line)
            self._z.write(line)
            self.rows += 1
            self.size += len(line)

    def commit(self, store: Store, product: str, table: str) -> Obj:
        self._z.close()
        sha = self._hash.hexdigest()
        uri = uri_of(product, table, sha, "ndjson.zst")
        return Obj("data", uri, sha, self.size, self.rows, _put(store, uri, self._buf.getvalue()))


def read_rows(store: Store, uri: str) -> Iterable[dict]:
    """The rows of a stored table object, in stored order."""
    raw = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(store.read(uri)))
    for line in io.TextIOWrapper(raw, encoding="utf-8"):
        yield json.loads(line)
