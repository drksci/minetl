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
import pathlib
import sys

from .. import config

LOCAL = config.ROOT / "evidence"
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
    new = [
        (str(p), p.relative_to(root).as_posix())
        for p in _local_files(root)
        if p.relative_to(root).as_posix() not in held
    ]
    for i in range(0, len(new), CHUNK):
        batch_bucket_files(bucket, add=new[i : i + CHUNK])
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
        download_bucket_files(bucket, files=files[i : i + CHUNK])
    return len(files)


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
