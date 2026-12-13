"""Where generated pages that are too many for static assets go: a bucket (docs/SPEC-APP.md section 3a, D80).

Two stores with one interface, so the generator is tested against a directory and used against R2:

- ``DirBucket``: a local directory standing in for the bucket (tests, dry runs of an upload).
- ``R2Bucket``: Cloudflare R2 through the REST API with an API token (``CLOUDFLARE_API_TOKEN``,
  ``CLOUDFLARE_ACCOUNT_ID``). No S3-style keys. Objects are written with ``PUT .../r2/buckets/<bucket>/objects/<key>``.

The bucket holds ``manifest.json`` (what is stored, key -> content hash), written last, so a run that fails halfway
is simply finished by the next one.
"""
from __future__ import annotations

import itertools
import json
import os
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable, Protocol

MANIFEST_KEY = "manifest.json"
CONTENT_TYPE = "text/html; charset=utf-8"


class Bucket(Protocol):
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def delete(self, key: str) -> None: ...


class DirBucket:
    def __init__(self, root: pathlib.Path) -> None:
        self.root = root

    def _path(self, key: str) -> pathlib.Path:
        return self.root / key

    def get(self, key: str) -> bytes | None:
        p = self._path(key)
        return p.read_bytes() if p.is_file() else None

    def put(self, key: str, data: bytes, content_type: str = CONTENT_TYPE) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class R2Bucket:
    """R2 through Cloudflare's REST API. The token is read from the environment and never printed."""

    def __init__(self, name: str, account: str | None = None, token: str | None = None) -> None:
        self.name = name
        self.account = account or os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
        self.token = token or os.environ.get("CLOUDFLARE_API_TOKEN", "")
        if not (self.account and self.token):
            raise MissingCredentials("CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID must both be set")

    def _url(self, key: str) -> str:
        # slashes in a key are sent literally; everything else reserved is percent-encoded
        return f"https://api.cloudflare.com/client/v4/accounts/{self.account}/r2/buckets/{self.name}/objects/{urllib.parse.quote(key, safe='/')}"

    def _call(self, method: str, key: str, data: bytes | None = None, content_type: str | None = None, tries: int = 4) -> bytes | None:
        headers = {"Authorization": f"Bearer {self.token}"}
        if content_type:
            headers["Content-Type"] = content_type
        for attempt in range(tries):
            try:
                req = urllib.request.Request(self._url(key), data=data, headers=headers, method=method)
                with urllib.request.urlopen(req, timeout=60) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code == 404 and method == "GET":
                    return None
                if e.code in (401, 403):
                    raise MissingCredentials(f"R2 refused the token for bucket {self.name!r} (HTTP {e.code}): it needs R2 write permission") from None
                if e.code == 404:
                    raise BucketMissing(f"bucket {self.name!r} not found (HTTP 404)") from None
                if e.code < 500 and e.code != 429 or attempt == tries - 1:
                    raise
            except (urllib.error.URLError, TimeoutError):
                if attempt == tries - 1:
                    raise
            time.sleep(2 ** attempt)
        return None

    def get(self, key: str) -> bytes | None:
        return self._call("GET", key)

    def put(self, key: str, data: bytes, content_type: str = CONTENT_TYPE) -> None:
        self._call("PUT", key, data, content_type)

    def delete(self, key: str) -> None:
        self._call("DELETE", key)


class MissingCredentials(RuntimeError):
    pass


class BucketMissing(RuntimeError):
    pass


def read_manifest(bucket: Bucket) -> dict[str, str]:
    raw = bucket.get(MANIFEST_KEY)
    return json.loads(raw)["pages"] if raw else {}


def write_manifest(bucket: Bucket, pages: dict[str, str]) -> None:
    bucket.put(MANIFEST_KEY, (json.dumps({"pages": pages}, sort_keys=True, separators=(",", ":")) + "\n").encode(), "application/json")


def put_all(bucket: Bucket, items: Iterable[tuple[str, bytes]], workers: int = 16, batch: int = 1000) -> int:
    """Upload ``(key, bytes)`` pairs concurrently, a batch at a time (so the pages are never all in memory); returns how
    many were stored. Raises on the first failure."""
    n = 0
    it = iter(items)
    with ThreadPoolExecutor(workers) as pool:
        while chunk := list(itertools.islice(it, batch)):
            n += sum(1 for _ in pool.map(lambda kv: bucket.put(kv[0], kv[1], CONTENT_TYPE), chunk))
    return n
