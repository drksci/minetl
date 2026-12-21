"""The local staging area: inputs the pipeline reads but does not fetch itself, stored by SHA-256.

It mirrors the private bucket's `staged/` folder (`drksci/minetl-ops/staged/<product>/<sha256>.<ext>`, created in
S1.5), so a file staged here has the address it will have there. Nothing here talks to Hugging Face.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import shutil
import zipfile

import zstandard
from pydantic import BaseModel, ConfigDict

from minetl.core.errors import ChangedShapeError

_CHUNK = 1 << 20
ACCESS_SUFFIXES = (".mdb", ".accdb")


def default_root() -> pathlib.Path:
    """`$MINETL_HOME`, else `~/.minetl`: where staged inputs, the source layer and state live on a machine."""
    return pathlib.Path(os.environ.get("MINETL_HOME") or pathlib.Path.home() / ".minetl")


class StagedFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    product: str
    sha256: str
    bytes: int
    path: pathlib.Path
    bucket_key: str  # where it will live in minetl-ops: staged/<product>/<sha256>.<ext>


def sha256_of(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def stage(root: pathlib.Path, product: str, file: pathlib.Path, *, expect_sha256: str | None = None) -> StagedFile:
    """Copy `file` to `<root>/staged/<product>/<sha256><suffix>`. Idempotent; refuses a file whose hash is not the one
    expected, so a pinned input can never be silently replaced."""
    digest = sha256_of(file)
    if expect_sha256 is not None and digest != expect_sha256:
        raise ChangedShapeError(f"{file.name} hashes to {digest}, expected {expect_sha256}")
    name = f"{digest}{file.suffix.lower()}"
    dest = root / "staged" / product / name
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        shutil.copyfile(file, tmp)
        tmp.replace(dest)
    return StagedFile(
        product=product, sha256=digest, bytes=dest.stat().st_size, path=dest, bucket_key=f"staged/{product}/{name}"
    )


LAYER_SUFFIX = ".layer.json"  # a staged feature layer is two files: its metadata and its rows
ROWS_SUFFIX = ".ndjson.zst"


class LayerPin(BaseModel):
    """The two files of one staged feature layer, by hash (the catalogue entry's `pins`)."""

    model_config = ConfigDict(frozen=True)

    layer: str  # sha256 of `<sha256>.layer.json`: the layer's metadata as the service served it
    rows: (
        str  # sha256 of the ndjson inside `<sha256>.ndjson.zst`: one feature a line, attributes and geometry as served
    )


def staged_sha256(path: pathlib.Path, suffix: str) -> str:
    """The hash a staged layer file of this `suffix` is named by: of its bytes, or for `.zst` of the bytes it holds."""
    if not suffix.endswith(".zst"):
        return sha256_of(path)
    h = hashlib.sha256()
    with path.open("rb") as raw, zstandard.ZstdDecompressor().stream_reader(raw) as stream:
        while chunk := stream.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def layer_path(root: pathlib.Path, product: str, table: str, sha256: str, suffix: str) -> pathlib.Path:
    """Where a staged layer file lives: the layout of `ama-evidence` and of `minetl-ops/staged/`."""
    return root / "staged" / product / table / f"{sha256}{suffix}"


def stage_layer_file(
    root: pathlib.Path, product: str, table: str, file: pathlib.Path, suffix: str, sha256: str
) -> pathlib.Path:
    """Copy `file` to its address, refusing a file whose hash is not `sha256`. Idempotent."""
    digest = staged_sha256(file, suffix)
    if digest != sha256:
        raise ChangedShapeError(f"{file.name} hashes to {digest}, expected {sha256}")
    dest = layer_path(root, product, table, sha256, suffix)
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        shutil.copyfile(file, tmp)
        tmp.replace(dest)
    return dest


def unpack_access(staged: StagedFile, root: pathlib.Path) -> list[pathlib.Path]:
    """The Access databases (`.mdb`, `.accdb`) inside a staged zip, extracted under `<root>/work/<sha256>/`
    (a cache, safe to delete). Member names are never used as paths."""
    out: list[pathlib.Path] = []
    work = root / "work" / staged.sha256
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(staged.path) as z:
        members = sorted(
            (i for i in z.infolist() if i.filename.lower().endswith(ACCESS_SUFFIXES)), key=lambda i: i.filename
        )
        for n, info in enumerate(members):
            dest = work / f"{n}{pathlib.PurePosixPath(info.filename).suffix.lower()}"
            if not dest.exists() or dest.stat().st_size != info.file_size:
                with z.open(info) as src, dest.open("wb") as dst:
                    shutil.copyfileobj(src, dst, _CHUNK)
            out.append(dest)
    return out


def member_names(staged: StagedFile) -> list[str]:
    with zipfile.ZipFile(staged.path) as z:
        return sorted(i.filename for i in z.infolist() if i.filename.lower().endswith(ACCESS_SUFFIXES))
