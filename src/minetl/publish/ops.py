"""What a Job does with the private ops bucket, over the `ObjectStore` port: a lease and a working root that survives
between runs (CocoIndex state, the source layer, run records).

The lease is advisory and only guards waste: two Jobs overlapping would both extract. Correctness never depends on
it, because an edition is a conditional commit on the repository head (`StoreConflictError`).

The working root is saved file by file with a manifest of hashes (`.manifest.json` under the prefix), so a save
uploads only files that differ and a restore downloads only files the machine does not already hold.
"""

from __future__ import annotations

import fnmatch
import json
from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from minetl.core.canon import sha256_hex
from minetl.core.errors import MinetlError
from minetl.core.objects import ObjectStore
from minetl.publish.layout import HOME_PREFIX, lease_key

LEASE_TTL = timedelta(hours=2)
MANIFEST = ".manifest.json"
# What the Job persists: the folders it owns. A working root may be shared with other commands (captures, caches,
# staged inputs), and those are never the Job's to send.
OWNED = ("source", "harmonised", "registry", "ids", "derived", "state", "runs", "quarantine", "_cache")


class LeaseHeldError(MinetlError):
    """Another run holds an unexpired lease."""


@contextmanager
def lease(
    ops: ObjectStore, job: str, *, owner: str, now: Callable[[], datetime] = lambda: datetime.now(UTC)
) -> Generator[None]:
    """Hold the job's lease for the block. An unexpired lease of another owner refuses; an expired one is taken over
    (a crashed run). The lease is re-read after writing, so two writers in the same second do not both proceed."""
    key = lease_key(job)
    at = now()
    raw = ops.get(key)
    if raw:
        held = json.loads(raw)
        if held["owner"] not in (None, owner) and datetime.fromisoformat(held["expires"]) > at:
            raise LeaseHeldError(f"{job} is leased to {held['owner']} until {held['expires']}")
    body = {"owner": owner, "taken": at.isoformat(), "expires": (at + LEASE_TTL).isoformat()}
    ops.put(key, json.dumps(body).encode(), overwrite=True)
    again = ops.get(key)
    if again is None or json.loads(again)["owner"] != owner:
        raise LeaseHeldError(f"{job}: lost the lease to another run")
    try:
        yield
    finally:  # the port has no delete: an expired, ownerless lease is a released one
        ops.put(
            key,
            json.dumps({"owner": None, "taken": at.isoformat(), "expires": at.isoformat()}).encode(),
            overwrite=True,
        )


def _local_files(directory: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for p in sorted(directory.rglob("*")):
        rel = p.relative_to(directory).as_posix()
        if p.is_file() and rel.split("/", 1)[0] in OWNED and not fnmatch.fnmatch(rel, "*.part"):
            found[rel] = p
    return found


def _remote_manifest(ops: ObjectStore, prefix: str) -> dict[str, str]:
    raw = ops.get(f"{prefix}/{MANIFEST}")
    return json.loads(raw) if raw else {}


def save_home(ops: ObjectStore, directory: Path, prefix: str = HOME_PREFIX) -> int:
    """Upload the files whose hash differs from the saved manifest, then the manifest; returns how many were sent."""
    remote = _remote_manifest(ops, prefix)
    local = {rel: sha256_hex(p.read_bytes()) for rel, p in _local_files(directory).items()}
    sent = 0
    for rel, digest in local.items():
        if remote.get(rel) != digest:
            ops.put(f"{prefix}/{rel}", (directory / rel).read_bytes(), overwrite=True)
            sent += 1
    ops.put(f"{prefix}/{MANIFEST}", json.dumps(local, sort_keys=True).encode(), overwrite=True)
    return sent


def restore_home(ops: ObjectStore, directory: Path, prefix: str = HOME_PREFIX) -> int:
    """Download the files this machine lacks or holds differently; returns how many were fetched."""
    remote = _remote_manifest(ops, prefix)
    directory.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for rel, digest in remote.items():
        target = directory / rel
        if target.is_file() and sha256_hex(target.read_bytes()) == digest:
            continue
        data = ops.get(f"{prefix}/{rel}")
        if data is None:
            raise MinetlError(f"{prefix}/{rel} is in the manifest but not in the bucket")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        fetched += 1
    return fetched
