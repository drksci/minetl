"""Where results are kept: content-addressed artifacts in the right store, each with a PROV sidecar (D153; PLATFORM
3.8).

Paths come from `core.paths` only. A private pointer `artifacts/<sha256>.json` in the ops bucket says where a sha
lives, so a
rendition request needs only the sha. A link-only item is not kept: the result records the URL and the licence,
nothing else."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict

from minetl.core.canon import canonical_json, sha256_hex
from minetl.core.ids import Kind, Urn
from minetl.core.objects import ObjectStore
from minetl.core.paths import OPS, artifact_pointer, original_location, prov_sidecar, rendition_location
from minetl.core.results import Result
from minetl.core.status import Destination


class Pointer(BaseModel):
    model_config = ConfigDict(frozen=True)

    sha256: str
    bucket: str
    path: str
    media_type: str
    product: str
    ext: str
    destination: Destination


def original_urn(sha256: str) -> Urn:
    return Urn(kind=Kind.ORIGINAL, id=f"sha256/{sha256}")


class ArtifactStore:
    def __init__(self, buckets: Mapping[str, ObjectStore]) -> None:
        self._buckets = dict(buckets)

    def bucket(self, name: str) -> ObjectStore:
        return self._buckets[name]

    def put(self, data: bytes, *, product: str, media_type: str, ext: str, destination: Destination) -> Result:
        sha = sha256_hex(data)
        urn = original_urn(sha)
        if destination is Destination.LINK_ONLY:
            return Result(urn=urn, sha256=sha, media_type=media_type, bytes=len(data), destination=destination.value)
        where = original_location(destination, product, sha, ext)
        self._buckets[where.bucket].put(where.path, data, overwrite=False)  # the same bytes again are a no-op
        pointer = Pointer(
            sha256=sha,
            bucket=where.bucket,
            path=where.path,
            media_type=media_type,
            product=product,
            ext=ext,
            destination=destination,
        )
        self._buckets[OPS].put(artifact_pointer(sha), canonical_json(pointer), overwrite=True)
        return Result(
            urn=urn,
            sha256=sha,
            media_type=media_type,
            bytes=len(data),
            store=f"{where.bucket}:{where.path}",
            destination=destination.value,
        )

    def pointer(self, sha256: str) -> Pointer | None:
        data = self._buckets[OPS].get(artifact_pointer(sha256))
        return None if data is None else Pointer.model_validate_json(data)

    def read(self, sha256: str) -> bytes | None:
        pointer = self.pointer(sha256)
        return None if pointer is None else self._buckets[pointer.bucket].get(pointer.path)

    def put_rendition(self, pointer: Pointer, target: str, ext: str, version: str, data: bytes) -> Result:
        where = rendition_location(pointer.destination, pointer.product, pointer.sha256, version, ext)
        self._buckets[where.bucket].put(where.path, data, overwrite=False)
        sha = sha256_hex(data)
        return Result(
            urn=original_urn(sha),
            role="rendition",
            sha256=sha,
            media_type=target,
            bytes=len(data),
            store=f"{where.bucket}:{where.path}",
            destination=pointer.destination.value,
        )

    def rendition(self, pointer: Pointer, ext: str, version: str) -> bytes | None:
        where = rendition_location(pointer.destination, pointer.product, pointer.sha256, version, ext)
        return self._buckets[where.bucket].get(where.path)

    def write_prov(self, result: Result, doc: dict[str, Any]) -> None:
        if result.store is None or result.sha256 is None:
            return
        bucket, _, path = result.store.partition(":")
        body = (json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
        self._buckets[bucket].put(prov_sidecar(path), body, overwrite=True)
