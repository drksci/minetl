"""The `hub_staged` connector: feature layers staged once, read from the staging area with no network (D83, D163).

Some Queensland layers were captured as whole files before minetl existed and are kept in the private bucket
`drksci/ama-evidence`, which minetl reads once to stage them (`acquire`) and then never again. Each layer is two files,
addressed by their SHA-256 (of the bytes the file holds, so of the ndjson inside a `.zst`) and listed in the catalogue
entry's `pins`:

    <product>/<table>/<sha256>.layer.json    the layer's metadata, exactly as the service served it
    <product>/<table>/<sha256>.ndjson.zst    one feature a line, `{"attributes": ..., "geometry": ...}` as served

The staging area under a local root mirrors that layout (`staged/<product>/<table>/...`), so a file has the same address
in `minetl-ops/staged/`. A pinned file that is absent or whose bytes do not hash to its name is an error, never a
refetch: the pin is the evidence. The connector yields the rows in pages of `page_size` features, each a JSON body
of the same shape an ArcGIS query gives, so extraction builds the table exactly as it does for a live layer.
"""

from __future__ import annotations

import io
import json
import pathlib
from collections.abc import Iterator

import zstandard

from minetl.connectors.arcgis import JSON, LayerInfo
from minetl.connectors.ports import BucketReader, Page, PageCache, Probe
from minetl.connectors.staged import LAYER_SUFFIX, ROWS_SUFFIX, LayerPin, layer_path, stage_layer_file, staged_sha256
from minetl.core.errors import ChangedShapeError, RefusedError

PAGE_SIZE = 2000


def acquire(root: pathlib.Path, product: str, pins: dict[str, LayerPin], bucket: BucketReader) -> int:
    """Stage every pinned file that is not staged yet from `bucket` (laid out as `<product>/<table>/<sha><suffix>`).

    Returns how many files were downloaded. A download is hashed before it is kept; nothing in the bucket changes.
    """
    fetched = 0
    for table, pin in sorted(pins.items()):
        for sha, suffix in ((pin.layer, LAYER_SUFFIX), (pin.rows, ROWS_SUFFIX)):
            if layer_path(root, product, table, sha, suffix).exists():
                continue
            scratch = root / "work" / f"{sha}.download"
            scratch.parent.mkdir(parents=True, exist_ok=True)
            bucket.download(f"{product}/{table}/{sha}{suffix}", scratch)
            try:
                stage_layer_file(root, product, table, scratch, suffix, sha)
            finally:
                scratch.unlink(missing_ok=True)
            fetched += 1
    return fetched


class HubStagedConnector:
    """Implements `connectors.ports.LayerReader` for one staged layer."""

    kind = "hub_staged"

    def __init__(
        self, root: pathlib.Path, product: str, table: str, pin: LayerPin, *, page_size: int = PAGE_SIZE
    ) -> None:
        self._layer_file = layer_path(root, product, table, pin.layer, LAYER_SUFFIX)
        self._rows_file = layer_path(root, product, table, pin.rows, ROWS_SUFFIX)
        self._pin = pin
        self._table = table
        self._size = page_size
        self.cache: PageCache | None = None  # nothing here is fetched, so there is nothing to resume
        self._info: LayerInfo | None = None

    @property
    def digest(self) -> str | None:
        return self._pin.layer[:16]

    @property
    def etag(self) -> str | None:
        return None

    def _verified(self, path: pathlib.Path, sha256: str, suffix: str) -> pathlib.Path:
        if not path.is_file():
            raise RefusedError(f"staged layer {self._table}: {path.name} is not staged; run `minetl stage-evidence`")
        if staged_sha256(path, suffix) != sha256:
            raise ChangedShapeError(f"staged layer {self._table}: {path.name} does not hash to its name")
        return path

    def layer(self) -> LayerInfo:
        if self._info is None:
            body = self._verified(self._layer_file, self._pin.layer, LAYER_SUFFIX).read_bytes()
            self._info = LayerInfo.parse(body, None)
        return self._info

    def probe(self) -> Probe:
        """The pins are the fingerprint, and it is strong: a pinned file cannot change."""
        self._verified(self._layer_file, self._pin.layer, LAYER_SUFFIX)
        return Probe(fingerprint=f"layer={self._pin.layer};rows={self._pin.rows}", strong=True)

    def count(self) -> int | None:
        return None  # a staged file does not report a count of its own to check the rows against

    def pages(self) -> Iterator[Page]:
        path = self._verified(self._rows_file, self._pin.rows, ROWS_SUFFIX)
        with path.open("rb") as raw, zstandard.ZstdDecompressor().stream_reader(raw) as stream:
            batch: list[object] = []
            index = 0
            for line in io.TextIOWrapper(stream, encoding="utf-8"):
                if not line.strip():
                    continue
                batch.append(json.loads(line))
                if len(batch) == self._size:
                    yield self._page(index, batch)
                    index += 1
                    batch = []
            if batch or index == 0:
                yield self._page(index, batch)

    @staticmethod
    def _page(index: int, features: list[object]) -> Page:
        body = json.dumps({"features": features}, separators=(",", ":"), ensure_ascii=False).encode()
        return Page(index=index, body=body, media_type=JSON)

    def geometry_pages(self) -> Iterator[Page]:
        return iter(())
