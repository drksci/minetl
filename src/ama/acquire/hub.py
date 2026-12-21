"""The private Hugging Face bucket for evidence (SPEC-INGEST 12), used by the evidence workflow only.

    python -m ama.acquire.hub ensure  drksci/ama-evidence
    python -m ama.acquire.hub pull    drksci/ama-evidence <prefix>...   # e.g. au_qld_minocc_db/
    python -m ama.acquire.hub push    drksci/ama-evidence
    python -m ama.acquire.hub list    drksci/ama-evidence > held.txt    # one object path per line (for AMA_EVIDENCE_HELD)

The token is read from the environment (`HF_TOKEN`) by `huggingface_hub`; it is never printed. Objects are
immutable and addressed by hash, so a push uploads only the files the bucket does not already hold.
Needs the `hub` dependency group (`uv sync --group hub`).
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys

from .. import config

LOCAL = config.ROOT / "evidence"
DEFAULT_BUCKET = "drksci/ama-evidence"  # override with AMA_EVIDENCE_BUCKET
CHUNK = 100  # files per call (Hub guidance: under 100 files per commit)


def _local_files(root: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in root.rglob("*") if p.is_file() and not p.name.endswith(".part"))


def ensure(bucket: str) -> None:
    from huggingface_hub import create_bucket
    create_bucket(bucket, private=True, exist_ok=True)


def push(bucket: str, root: pathlib.Path = LOCAL) -> tuple[int, int]:
    """Upload the local objects the bucket lacks. Returns (uploaded, already there)."""
    from huggingface_hub import batch_bucket_files, list_bucket_tree
    held = {i.path for i in list_bucket_tree(bucket, recursive=True) if i.type == "file"}
    new = [(str(p), p.relative_to(root).as_posix()) for p in _local_files(root) if p.relative_to(root).as_posix() not in held]
    for i in range(0, len(new), CHUNK):
        batch_bucket_files(bucket, add=new[i: i + CHUNK])
    return len(new), len(_local_files(root)) - len(new)


def pull(bucket: str, prefixes: list[str], root: pathlib.Path = LOCAL) -> int:
    from huggingface_hub import download_bucket_files, list_bucket_tree
    files = []
    for prefix in prefixes:
        for item in list_bucket_tree(bucket, recursive=True, prefix=prefix):
            dest = root / item.path
            if item.type == "file" and not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                files.append((item, str(dest)))
    for i in range(0, len(files), CHUNK):
        download_bucket_files(bucket, files=files[i: i + CHUNK])
    return len(files)


def pull_paths(bucket: str, paths: list[str], root: pathlib.Path = LOCAL) -> int:
    """Download exactly these object paths (relative to the bucket root) that are not already under `root`.
    A path the bucket does not hold is an error. Returns how many were downloaded."""
    from huggingface_hub import download_bucket_files
    files = []
    for path in sorted(set(paths)):
        dest = root / path
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            files.append((path, str(dest)))
    for i in range(0, len(files), CHUNK):
        download_bucket_files(bucket, files=files[i: i + CHUNK], raise_on_missing_files=True)
    return len(files)


def bucket_id() -> str:
    """The evidence bucket: `AMA_EVIDENCE_BUCKET`, else the project's bucket."""
    return os.environ.get("AMA_EVIDENCE_BUCKET") or DEFAULT_BUCKET


def token_available() -> tuple[bool, str]:
    """(True, "") when `huggingface_hub` is installed and a token is configured (HF_TOKEN or a saved login);
    otherwise (False, why). The token itself is never read into this program's output."""
    try:
        from huggingface_hub import get_token
    except ImportError:
        return False, "huggingface_hub is not installed (uv sync --group hub)"
    try:
        ok = bool(get_token())
    except Exception as e:  # noqa: BLE001 - an OIDC exchange that fails is reported, not raised
        return False, f"no usable Hugging Face token ({type(e).__name__})"
    return (True, "") if ok else (False, "no Hugging Face token (set HF_TOKEN)")


def held_paths(bucket: str) -> list[str]:
    """Every object path the bucket holds (the workflow gives this to `ama.sync` so an unchanged table is not re-fetched)."""
    from huggingface_hub import list_bucket_tree
    return sorted(i.path for i in list_bucket_tree(bucket, recursive=True) if i.type == "file")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ama.acquire.hub")
    ap.add_argument("action", choices=("ensure", "push", "pull", "list"))
    ap.add_argument("bucket")
    ap.add_argument("prefix", nargs="*")
    a = ap.parse_args(argv)
    if a.action == "ensure":
        ensure(a.bucket)
        print(f"bucket {a.bucket} exists (private)")
    elif a.action == "list":
        print("\n".join(held_paths(a.bucket)))
    elif a.action == "push":
        up, held = push(a.bucket)
        print(f"uploaded {up} object(s); {held} already in the bucket")
    else:
        print(f"downloaded {pull(a.bucket, a.prefix)} object(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
