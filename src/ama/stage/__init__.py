"""Stage and profile (SPEC-INGEST sections 5, 11 and 13.1).

Evidence in, lossless Parquet and column profiles out:

    python -m ama.stage [--product <id>]

Layers (all through the Store port): ``evidence`` is read; ``stage`` and ``profile`` are written.
Manifests that belong in git are written under ``data/manifests/{stage,relations,ledger}/``.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
import re

from .. import config, store as store_mod

# Part of every memo key (with the object's hash). Bump it when any helper in this package changes what
# it writes: CocoIndex does not fingerprint plain helper functions, only the memoised component.
STAGE_VERSION = 5  # 5: service units keyed on table id and objects; Access schema types with a comma. 4: Access header with a comma kept whole. 3: `_ord`
MAX_PART_BYTES = 25 * 1024 * 1024  # a staged Parquet file stays under this


@dataclasses.dataclass(frozen=True)
class Context:
    """Where evidence is read from and where outputs go."""

    store: store_mod.FsspecStore
    manifests: pathlib.Path  # the `data/manifests` directory

    def products_dir(self) -> pathlib.Path:
        return self.manifests / "products"

    def out_dir(self, kind: str) -> pathlib.Path:  # kind: stage | relations | ledger
        return self.manifests / kind


def default_context(store: store_mod.FsspecStore | None = None, manifests: pathlib.Path | None = None) -> Context:
    return Context(store or store_mod.open_store(), pathlib.Path(manifests) if manifests else config.MANIFESTS)


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def pretty(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=1) + "\n"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_name(text: str) -> str:
    """A table id or member path as one directory name: letters, digits, `.`, `_`, `-`."""
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_.") or "table"
    return s[:80]


def table_dir(table_id: str) -> str:
    """A stable directory name for a table id, from the id alone. An id that had to be changed to be a
    safe name gets a short hash of the id, so two different ids never share a directory."""
    d = safe_name(table_id)
    return d if d == table_id else f"{d[:70]}-{sha256_hex(table_id.encode())[:8]}"


def write_if_changed(path: pathlib.Path, text: str) -> bool:
    """Write a manifest only when its content changed (so git and mtimes stay quiet)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() == text:
        return False
    path.write_text(text)
    return True
