"""A feature layer read from pinned copies instead of its server (the access ladder's last rung, D83).

Some layers were captured as whole files before minetl existed. Each is two files, named by their SHA-256 (of the bytes
they hold, so of the ndjson inside a `.zst`) and pinned in the catalogue entry's `options.staged.pins`:

    staged/<product>/<table>/<sha256>.layer.json    the layer's metadata, exactly as the service served it
    staged/<product>/<table>/<sha256>.ndjson.zst    one feature a line, `{"attributes": ..., "geometry": ...}` as served

`acquire` copies pinned files from another object store (the bucket they were captured into) into the staging store,
checking each hash; after that nothing reads the network. A pinned file that is absent or whose bytes do not hash to
its name is an error, never a refetch: the pin is the evidence. Rows come in pages of `page_size` features, each a JSON
body of the shape an ArcGIS query gives, so decoding is the same as for a live layer.
"""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Iterator

import zstandard
from pydantic import BaseModel, ConfigDict

from minetl.connectors.arcgis_layer import LayerInfo
from minetl.connectors.arcgis_table import left_out
from minetl.connectors.ports import PageCache, Probe
from minetl.core.errors import ChangedShapeError, NotStagedError, UpstreamError
from minetl.core.objects import ObjectStore
from minetl.core.paths import staged_path

LAYER_SUFFIX = ".layer.json"
ROWS_SUFFIX = ".ndjson.zst"
PAGE_SIZE = 2000


class LayerPin(BaseModel):
    """The two files of one staged layer, by hash."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    layer: str
    """The sha256 of `<sha256>.layer.json`."""
    rows: str
    """The sha256 of the ndjson inside `<sha256>.ndjson.zst`."""


class StagedOptions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    product: str
    """The folder the layers are filed under."""
    pins: dict[str, LayerPin]
    """Table -> its files."""


def content_sha256(data: bytes, suffix: str) -> str:
    """The hash a staged file of this `suffix` is named by: of its bytes, or for `.zst` of the bytes it holds."""
    if not suffix.endswith(".zst"):
        return hashlib.sha256(data).hexdigest()
    h = hashlib.sha256()
    with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)) as stream:
        while chunk := stream.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def acquire(
    product: str, pins: dict[str, LayerPin], origin: ObjectStore, staging: ObjectStore, *, origin_root: str = "staged/"
) -> int:
    """Stage every pinned file that `staging` lacks from `origin`, checked by hash; returns how many. The origin holds
    the same files under `origin_root` instead of `staged/` (the evidence bucket keeps them at its top level).
    Nothing in `origin` changes."""
    fetched = 0
    for table, pin in sorted(pins.items()):
        for sha, suffix in ((pin.layer, LAYER_SUFFIX), (pin.rows, ROWS_SUFFIX)):
            path = staged_path(product, table, sha, suffix)
            if staging.exists(path):
                continue
            data = origin.get(origin_root + path.removeprefix("staged/"))
            if data is None:
                raise UpstreamError(f"the origin has no file {path}", status=404)
            if (got := content_sha256(data, suffix)) != sha:
                raise ChangedShapeError(f"{path} hashes to {got}")
            staging.put(path, data)
            fetched += 1
    return fetched


class StagedLayer:
    """One staged layer: its metadata, probe and pages."""

    def __init__(self, staging: ObjectStore, options: StagedOptions, table: str, *, page_size: int = PAGE_SIZE) -> None:
        pin = options.pins.get(table)
        if pin is None:
            raise ChangedShapeError(f"no pin for layer {table}")
        self._staging, self._table, self._pin, self._size = staging, table, pin, page_size
        self.layer_path = staged_path(options.product, table, pin.layer, LAYER_SUFFIX)
        self._rows_path = staged_path(options.product, table, pin.rows, ROWS_SUFFIX)
        self.cache: PageCache | None = None  # nothing here is fetched, so there is nothing to resume
        self._info: LayerInfo | None = None

    @property
    def digest(self) -> str | None:
        return self._pin.layer[:16]

    @property
    def etag(self) -> str | None:
        return None

    @property
    def left_out(self) -> tuple[str, ...]:
        return left_out(self._info) if self._info else ()

    def _verified(self, path: str, sha256: str, suffix: str) -> bytes:
        data = self._staging.get(path)
        if data is None:
            raise NotStagedError(f"staged layer {self._table}: {path} is not staged; run `minetl stage-evidence`")
        if content_sha256(data, suffix) != sha256:
            raise ChangedShapeError(f"staged layer {self._table}: {path} does not hash to its name")
        return data

    def metadata(self) -> bytes:
        return self._verified(self.layer_path, self._pin.layer, LAYER_SUFFIX)

    def layer(self) -> LayerInfo:
        if self._info is None:
            self._info = LayerInfo.parse(self.metadata(), None)
        return self._info

    def probe(self) -> Probe:
        """The pins are the fingerprint, and it is strong: a pinned file cannot change."""
        self.layer()
        return Probe(fingerprint=f"layer={self._pin.layer};rows={self._pin.rows}", strong=True)

    def count(self) -> int | None:
        return None  # a staged file does not report a count of its own to check the rows against

    def pages(self) -> Iterator[bytes]:
        data = self._verified(self._rows_path, self._pin.rows, ROWS_SUFFIX)
        with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)) as stream:
            batch: list[object] = []
            emitted = False
            for line in io.TextIOWrapper(stream, encoding="utf-8"):
                if not line.strip():
                    continue
                batch.append(json.loads(line))
                if len(batch) == self._size:
                    yield _body(batch)
                    emitted, batch = True, []
            if batch or not emitted:
                yield _body(batch)

    def geometry_pages(self) -> Iterator[bytes]:
        return iter(())


def _body(features: list[object]) -> bytes:
    return json.dumps({"features": features}, separators=(",", ":"), ensure_ascii=False).encode()
