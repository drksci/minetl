"""Storage port (SPEC section 8): every read and write of a data layer goes through here.

Logical URIs are ``ama://<layer>/<path>``. ``catalog/storage.yaml`` says where each layer
lives, so moving a layer is configuration only. One fsspec-backed implementation;
``resolve()`` hands pyarrow and DuckDB the filesystem and path of a URI.

    store = open_store()
    store.write("ama://gold/index.json", b"{}")
    fs, path = store.resolve("ama://silver/au_sa_mindep/bucket-03.parquet")
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import re
from typing import Any, Iterator, NamedTuple, Protocol

import fsspec
import yaml
from fsspec.spec import AbstractFileSystem

from . import config

SCHEME = "ama://"
READ_ONLY_PROTOCOLS = {"http", "https"}
_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class ReadOnlyError(PermissionError):
    """A write was attempted on a layer that is read-only (configured, or HTTP)."""


class ObjectInfo(NamedTuple):
    uri: str
    size: int
    etag: str  # always "sha256:<hex>" of the content


class Store(Protocol):
    def list(self, prefix: str) -> Iterator[ObjectInfo]: ...
    def exists(self, uri: str) -> bool: ...
    def read(self, uri: str) -> bytes: ...
    def read_range(self, uri: str, start: int, end: int) -> bytes: ...
    def write(self, uri: str, data: bytes, *, if_absent: bool = False) -> ObjectInfo: ...
    def etag(self, uri: str) -> str: ...
    def resolve(self, uri: str) -> tuple[AbstractFileSystem, str]: ...
    def public_url(self, uri: str) -> str | None: ...


def sha256_etag(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def split_uri(uri: str) -> tuple[str, str]:
    """``ama://gold/sites/XX/a.parquet`` -> ``("gold", "sites/XX/a.parquet")``; path may be empty."""
    if not uri.startswith(SCHEME):
        raise ValueError(f"not an ama:// uri: {uri!r}")
    layer, _, path = uri[len(SCHEME) :].partition("/")
    if not layer or ".." in path.split("/") or path.startswith("/") or "//" in path:
        raise ValueError(f"bad ama:// uri: {uri!r}")
    return layer, path


def expand(text: str, env: dict[str, str] | None = None) -> str:
    """Replace ``${VAR}`` from the environment; ``REPO`` defaults to the repository root."""
    env = os.environ if env is None else env

    def sub(m: re.Match) -> str:
        name = m.group(1)
        if name in env:
            return env[name]
        if name == "REPO":
            return str(config.ROOT)
        raise KeyError(f"storage.yaml needs environment variable {name}, which is not set")

    return _VAR.sub(sub, text)


def _expand_tree(value: Any, env) -> Any:
    if isinstance(value, str):
        return expand(value, env)
    if isinstance(value, dict):
        return {k: _expand_tree(v, env) for k, v in value.items()}
    return value


def load_config(path: pathlib.Path | None = None) -> dict:
    return yaml.safe_load((path or config.CATALOG / "storage.yaml").read_text()) or {}


def _join(base: str, *parts: str) -> str:
    return "/".join([base.rstrip("/"), *[p.strip("/") for p in parts if p]])


class FsspecStore:
    """`Store` over fsspec. Filesystems are created lazily, one per layer."""

    def __init__(self, cfg: dict, env: dict[str, str] | None = None):
        if "default" not in cfg and not cfg.get("layers"):
            raise ValueError("storage config needs `default` or `layers`")
        self._cfg = cfg
        self._env = env
        self._layers: dict[str, tuple[AbstractFileSystem, str, dict]] = {}
        self._infos: dict[str, dict] = {}

    # -- configuration ------------------------------------------------------------

    def _info(self, layer: str) -> dict:
        """Expanded configuration of a layer. Builds no filesystem, so it never touches a network."""
        if layer not in self._infos:
            own = (self._cfg.get("layers") or {}).get(layer) or {}
            default = self._cfg.get("default") or {}
            if "base" in own:
                base, public = own["base"], own.get("public")
            elif "base" in default:
                base = _join(default["base"], layer)
                public = _join(default["public"], layer) if default.get("public") else None
                public = own.get("public", public)
            else:
                raise KeyError(f"layer {layer!r} has no base and there is no default")
            base = expand(base, self._env)
            protocol = fsspec.core.split_protocol(base)[0] or "file"
            options = _expand_tree(own.get("options") or {}, self._env)
            if protocol in ("file", "local"):
                options.setdefault("auto_mkdir", True)
            self._infos[layer] = {
                "base": base,
                "options": options,
                "readonly": bool(own.get("readonly", False)) or protocol in READ_ONLY_PROTOCOLS,
                "public": expand(public, self._env) if public else None,
            }
        return self._infos[layer]

    def _layer(self, layer: str) -> tuple[AbstractFileSystem, str, dict]:
        """(filesystem, root path of the layer, layer info)."""
        if layer not in self._layers:
            info = self._info(layer)
            fs, root = fsspec.core.url_to_fs(info["base"], **info["options"])
            self._layers[layer] = (fs, fs._strip_protocol(root).rstrip("/"), info)
        return self._layers[layer]

    def _locate(self, uri: str) -> tuple[AbstractFileSystem, str, str, dict]:
        layer, path = split_uri(uri)
        fs, root, info = self._layer(layer)
        return fs, (_join(root, path) if path else root), path, info

    # -- reads --------------------------------------------------------------------

    def exists(self, uri: str) -> bool:
        fs, full, _, _ = self._locate(uri)
        return fs.isfile(full)

    def read(self, uri: str) -> bytes:
        fs, full, _, _ = self._locate(uri)
        return fs.cat_file(full)  # FileNotFoundError when missing

    def read_range(self, uri: str, start: int, end: int) -> bytes:
        """Bytes ``[start, end)``. Raises ``ValueError`` when the range is not inside the object."""
        fs, full, _, _ = self._locate(uri)
        size = fs.size(full)  # FileNotFoundError when missing
        if not (0 <= start <= end <= size):
            raise ValueError(f"range {start}:{end} outside 0:{size} for {uri}")
        return fs.cat_file(full, start=start, end=end)

    def etag(self, uri: str) -> str:
        return sha256_etag(self.read(uri))

    def list(self, prefix: str) -> Iterator[ObjectInfo]:
        """Objects whose key starts with ``prefix`` (a string prefix, as in S3), sorted by uri."""
        layer, key_prefix = split_uri(prefix)
        fs, root, _ = self._layer(layer)
        folder = key_prefix.rpartition("/")[0]
        top = _join(root, folder) if folder else root
        if not fs.exists(top):
            return
        found = []
        for full in fs.find(top):
            full = fs._strip_protocol(full)
            key = full[len(root) :].lstrip("/")
            if key.startswith(key_prefix):
                found.append(key)
        for key in sorted(found):
            data = fs.cat_file(_join(root, key))
            yield ObjectInfo(f"{SCHEME}{layer}/{key}", len(data), sha256_etag(data))

    # -- writes -------------------------------------------------------------------

    def write(self, uri: str, data: bytes, *, if_absent: bool = False) -> ObjectInfo:
        layer, path = split_uri(uri)
        if self._info(layer)["readonly"]:
            raise ReadOnlyError(f"layer of {uri} is read-only")
        fs, full, _, _ = self._locate(uri)
        if not path:
            raise ValueError(f"cannot write to a layer root: {uri!r}")
        if if_absent and fs.isfile(full):
            raise FileExistsError(uri)
        if if_absent:
            with fs.open(full, "xb") as f:  # exclusive create where the backend supports it
                f.write(data)
        else:
            fs.pipe_file(full, data)
        return ObjectInfo(uri, len(data), sha256_etag(data))

    def delete(self, uri: str) -> None:
        """Not in SPEC section 8's protocol; gold needs it to remove stale files."""
        if self._info(split_uri(uri)[0])["readonly"]:
            raise ReadOnlyError(f"layer of {uri} is read-only")
        fs, full, _, _ = self._locate(uri)
        fs.rm_file(full)

    # -- hand-off -----------------------------------------------------------------

    def resolve(self, uri: str) -> tuple[AbstractFileSystem, str]:
        """Filesystem and path of ``uri``, usable as ``pq.read_table(path, filesystem=fs)``.

        For DuckDB: ``con.register_filesystem(fs)`` then ``f"{fs.protocol}://{path}"``
        (``fs.protocol`` may be a tuple; use the first).
        """
        fs, full, _, _ = self._locate(uri)
        return fs, full

    def public_url(self, uri: str) -> str | None:
        layer, path = split_uri(uri)
        info = self._info(layer)
        return _join(info["public"], path) if info["public"] else None


def open_store(cfg: dict | None = None, env: dict[str, str] | None = None) -> FsspecStore:
    """The store described by ``catalog/storage.yaml`` (or the given config dict)."""
    return FsspecStore(load_config() if cfg is None else cfg, env)


def local_layer(layer: str, directory: pathlib.Path) -> FsspecStore:
    """A store whose one layer lives in a local directory (tests, one-off output folders)."""
    return FsspecStore({"layers": {layer: {"base": pathlib.Path(directory).resolve().as_uri()}}})
