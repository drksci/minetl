"""`publish`: copy the local buffer store to the public source dataset (NAMING.md section 2), add only.

A source's raw files go first, then its tables, then its snapshots, so a snapshot is never public before what it
names; a crash anywhere is repaired by running again. A path the dataset already has is never overwritten. What the
licence of a source does not clearly allow stays on this machine: only the record of what was fetched goes out.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import raw_path, raw_prefix, snapshot_path, snapshot_prefix, tables_prefix
from minetl.core.errors import StoreConflictError
from minetl.core.remote import RemoteFile
from minetl.core.sourceinfo import SourceInfo
from minetl.landing.ports import Snapshot
from minetl.landing.raw import StoreRaw
from minetl.runner import card
from minetl.services.hf import HfRepo
from minetl.sources.catalogue import load_source_infos
from minetl.store.files import FsFiles

REPO_ID = "drksci/minetl-source"
README = "README.md"
MAX_FILES = 99  # a commit holds fewer than a hundred files
MAX_BYTES = 3 * 10**9
BUFFER_BYTES = 50 * 10**9

_UNNAMED = re.compile(r"unknown|unclear|confirm|per[ -](item|dataset)", re.I)
_URL = re.compile(r"[a-z][a-z0-9+.-]*://[^\s\"'<>\\]+", re.I)
_SECRET_PART = re.compile(r"token|apikey|accesskey|secret|passw|signature|credential")
_SECRET_NAMES = frozenset({"key", "sig", "auth", "pwd", "pw"})


def hold_reason(info: SourceInfo | None) -> str | None:
    """Why a source's bytes may not be published, or None when its entry clearly allows it. The default is to hold."""
    if info is None:
        return "not in the catalogue"
    if info.redistribute is not True:
        return "redistribution is not confirmed"
    if not info.licence:
        return "no licence is named"
    if info.licence_evidence != "confirmed":
        return "the licence is not confirmed from the publisher's own statement"
    if _UNNAMED.search(info.licence):
        return f"no single named licence ({info.licence})"
    return None


def _is_secret_name(name: str) -> bool:
    bare = re.sub(r"[-_.]", "", name.lower())
    return bare in _SECRET_NAMES or bool(_SECRET_PART.search(bare))


def has_secret(value: object) -> bool:
    """Whether anything in a record looks like a credential: a URL with a user part or a key-like query parameter, or
    a parameter of such a name."""
    if isinstance(value, dict):
        items = cast("dict[str, Any]", value).items()
        return any((bool(v) and _is_secret_name(k)) or has_secret(v) for k, v in items)
    if isinstance(value, list | tuple):
        return any(has_secret(v) for v in cast("Sequence[Any]", value))
    if not isinstance(value, str):
        return False
    for found in _URL.finditer(value):
        parts = urlsplit(str(found.group()))
        if "@" in parts.netloc:
            return True
        if any(_is_secret_name(k) for k, _ in parse_qsl(parts.query) + parse_qsl(parts.fragment)):
            return True
    return False


class Buffer:
    """The local store as files on this machine."""

    def __init__(self, url: str) -> None:
        root = FsFiles(url).local_path("")
        if root is None:
            raise ValueError("publish reads a local store (file://...)")
        self.root = Path(root)
        self._raw = StoreRaw(FsFiles(url), self.root)  # only its snapshot reading is used

    def sources(self) -> list[str]:
        return sorted({p.name for p in (self.root / "snapshots").glob("*") if p.is_dir()})

    def files(self, prefix: str) -> list[str]:
        """Store-relative paths, without the hidden temporary names of a write in progress."""
        found = (p for p in (self.root / prefix).rglob("*") if p.is_file())
        rel = (p.relative_to(self.root) for p in found)
        return sorted(p.as_posix() for p in rel if not any(part.startswith(".") for part in p.parts))

    def snapshots(self, source: str) -> list[Snapshot]:
        """Every snapshot of a source, oldest first."""
        found = [
            Snapshot.from_json(json.loads((self.root / p).read_text()))
            for p in self.files(snapshot_prefix(source))
            if p.endswith(".json")
        ]
        return sorted(found, key=lambda s: (s.fetched_at, s.snapshot_id))

    def latest(self, source: str) -> Snapshot | None:
        return asyncio.run(self._raw.snapshot(source))

    def size(self) -> int:
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _same(path: Path, remote: RemoteFile) -> bool:
    """Whether a local file holds the bytes the dataset lists, by the hash the listing gives. Nothing is downloaded."""
    size = path.stat().st_size
    if size != remote.size:
        return False
    if remote.lfs_sha256:
        return _sha256(path) == remote.lfs_sha256
    git = hashlib.sha1(b"blob %d\0" % size)
    git.update(path.read_bytes())
    return git.hexdigest() == remote.blob_id


@dataclass
class Changes:
    """What one source still has to send, in the order it must be sent."""

    upload: list[str] = field(default_factory=list[str])
    changed_tables: list[str] = field(default_factory=list[str])
    conflicts: list[str] = field(default_factory=list[str])


def changes(buffer: Buffer, source: str, tree: dict[str, RemoteFile], *, held: bool) -> Changes:
    out = Changes()
    # Snapshots are listed before the files they name, so a fetch that runs meanwhile cannot get ahead of its bytes.
    complete = {snapshot_path(source, s.snapshot_id): s for s in buffer.snapshots(source) if s.is_complete}
    if not complete:  # a sample is never published
        return out
    raw = [] if held else buffer.files(raw_prefix(source))
    tables = [] if held else buffer.files(tables_prefix(source))
    for path in [*raw, *complete]:
        there = tree.get(path)
        if there is None:
            out.upload.append(path)
        elif not _same(buffer.root / path, there):
            out.conflicts.append(path)
    folders: dict[str, list[str]] = {}
    for path in tables:
        folders.setdefault(path.rsplit("/", 1)[0], []).append(path)
    new_tables: list[str] = []
    for parts in folders.values():
        differ = [p for p in parts if p in tree and not _same(buffer.root / p, tree[p])]
        out.changed_tables += differ
        if not differ:  # new parts beside stale ones would make a table that never existed
            new_tables += [p for p in parts if p not in tree]
    snapshots = [p for p in out.upload if p in complete]
    out.upload = [p for p in out.upload if p not in complete] + new_tables + snapshots
    return out


def batches(buffer: Buffer, paths: Sequence[str]) -> Iterator[list[str]]:
    batch: list[str] = []
    size = 0
    for path in paths:
        bytes_ = (buffer.root / path).stat().st_size
        if batch and (len(batch) >= MAX_FILES or size + bytes_ > MAX_BYTES):
            yield batch
            batch, size = [], 0
        batch.append(path)
        size += bytes_
    if batch:
        yield batch


@dataclass
class Report:
    uploaded: int = 0
    byte_count: int = 0
    commits: int = 0
    cleared: int = 0
    changed_tables: set[str] = field(default_factory=set[str])
    held: dict[str, str] = field(default_factory=dict[str, str])
    failed: dict[str, str] = field(default_factory=dict[str, str])


def _remote(repo: HfRepo) -> tuple[str, dict[str, RemoteFile]]:
    head = repo.head()
    if head is None:
        raise StoreConflictError(f"{repo.repo_id} has no main branch")
    return head, repo.tree(head)


def publish(
    store: str,
    catalog: Path,
    repo: HfRepo,
    sources: Sequence[str] = (),
    *,
    dry_run: bool = False,
    buffer_bytes: int = BUFFER_BYTES,
    log: Callable[[str], None] = lambda _: None,
) -> Report:
    buffer, infos, report = Buffer(store), load_source_infos(catalog), Report()
    if not dry_run:
        repo.ensure()
    exists = not dry_run or repo.exists()
    for source in sources or buffer.sources():
        reason = hold_reason(infos.get(source))
        snapshots = buffer.snapshots(source)
        if not snapshots:
            report.failed[source] = "no snapshot in the store"
            continue
        if reason:
            report.held[source] = reason
        bad = next((s for s in snapshots if has_secret(s.to_json())), None)
        if bad is not None:
            path = snapshot_path(source, bad.snapshot_id)
            report.failed[source] = f"{path} holds what looks like a credential; nothing of this source was sent"
            continue
        for attempt in (1, 2):
            head, tree = _remote(repo) if exists else ("", {})
            todo = changes(buffer, source, tree, held=reason is not None)
            report.changed_tables.update(todo.changed_tables)
            if todo.conflicts:
                report.failed[source] = f"the dataset holds other bytes at: {', '.join(todo.conflicts)}"
                break
            size = sum((buffer.root / p).stat().st_size for p in todo.upload)
            log(f"{source}: {'would upload' if dry_run else 'uploading'} files={len(todo.upload)} bytes={size}")
            if dry_run:
                report.uploaded += len(todo.upload)
                report.byte_count += size
                break
            try:
                for batch in batches(buffer, todo.upload):
                    head = repo.commit(
                        add={p: buffer.root / p for p in batch},
                        delete=(),
                        message=f"{source}: {len(batch)} files",
                        parent=head,
                    )
                    report.commits += 1
                    report.uploaded += len(batch)
                    report.byte_count += sum((buffer.root / p).stat().st_size for p in batch)
                break
            except StoreConflictError:
                if attempt == 2:
                    raise
    if not dry_run:
        _write_card(buffer, infos, repo, report)
        report.cleared = clear(buffer, infos, _remote(repo)[1], buffer_bytes)
    return report


def _card_row(buffer: Buffer, source: str, info: SourceInfo | None, tree: dict[str, RemoteFile]) -> card.Source | None:
    public = [s for s in buffer.snapshots(source) if s.is_complete and snapshot_path(source, s.snapshot_id) in tree]
    if not public:
        return None
    last, reason = public[-1], hold_reason(info)
    rows: int | None = None
    state = f"record only: {reason}" if reason else "published"
    if reason is None:
        tables = [p for p in buffer.files(tables_prefix(source)) if p.endswith(".parquet")]
        if all(p in tree and _same(buffer.root / p, tree[p]) for p in tables):
            metadata = cast("Any", pq).read_metadata
            rows = sum(int(metadata(buffer.root / p).num_rows) for p in tables) if tables else None
        else:
            state = "published; newer tables are not yet published"
    url = info.url if info and info.url and not has_secret(info.url) else None
    return card.Source(
        source_id=source,
        title=info.title if info else source,
        publisher=info.publisher if info else "",
        licence=info.licence if info else None,
        licence_url=info.licence_url if info else None,
        attribution=info.attribution if info else None,
        url=url,
        fetched_on=last.fetched_at[:10],
        row_count=rows,
        byte_count=sum(u.byte_count for u in last.units),
        state=state,
    )


def _write_card(buffer: Buffer, infos: dict[str, SourceInfo], repo: HfRepo, report: Report) -> None:
    """Replace the dataset card when its text changed. It describes what the dataset holds, not what was asked for."""
    for attempt in (1, 2):
        head, tree = _remote(repo)
        rows = [r for s in buffer.sources() if (r := _card_row(buffer, s, infos.get(s), tree))]
        if not rows:
            return
        text = card.render(repo.repo_id, rows, list(tree)).encode()
        held = tree.get(README)
        if held is not None and held.blob_id == hashlib.sha1(b"blob %d\0" % len(text) + text).hexdigest():
            return
        try:
            repo.commit(add={README: text}, delete=(), message="dataset card", parent=head)
            report.commits += 1
            return
        except StoreConflictError:
            if attempt == 2:
                raise


def clear(buffer: Buffer, infos: dict[str, SourceInfo], tree: dict[str, RemoteFile], cap: int) -> int:
    """While the store is over `cap`, delete raw files the dataset holds with the same hash, those last named by the
    oldest snapshots first. Snapshots and tables stay; so does anything held for licence or named by no snapshot."""
    size = buffer.size()
    if size <= cap:
        return 0
    named: dict[str, str] = {}  # raw path -> when the newest snapshot that names it was fetched
    for source in buffer.sources():
        if hold_reason(infos.get(source)):
            continue
        prefix = raw_prefix(source)
        raw = buffer.files(prefix)
        for snapshot in buffer.snapshots(source):
            packs = tuple({u.pack for u in snapshot.units if u.pack})
            loose = {raw_path(source, u.sha256, u.ext) for u in snapshot.units if u.pack is None}
            for path in raw:
                name = path.removeprefix(prefix)
                if path in loose or ("/" not in name and packs and name.startswith(packs)):
                    named[path] = max(named.get(path, ""), snapshot.fetched_at)
    cleared = 0
    for _, path in sorted((when, path) for path, when in named.items()):
        if size <= cap:
            break
        file = buffer.root / path
        if path in tree and _same(file, tree[path]):
            size -= file.stat().st_size
            file.unlink()
            cleared += 1
    return cleared


@dataclass
class Check:
    bodies_ok: int = 0
    bodies_bad: int = 0
    bodies_missing: int = 0
    tables_ok: int = 0
    tables_differ: int = 0
    tables_missing: int = 0
    snapshot_ok: bool = False
    held: str | None = None

    @property
    def is_ok(self) -> bool:
        wrong = self.bodies_bad + self.bodies_missing + self.tables_differ + self.tables_missing
        return self.snapshot_ok and not wrong


def _pack_hashes(path: Path) -> set[str]:
    """The hashes of the bodies a pack really holds, computed from the bytes; none when it cannot be read."""
    try:
        with pq.ParquetFile(path) as pack:
            return {
                hashlib.sha256(body).hexdigest()
                for batch in pack.iter_batches(batch_size=8, columns=["body"])
                for body in batch.column("body").to_pylist()
            }
    except (pa.ArrowException, OSError):
        return set()


def verify(store: str, catalog: Path, repo: HfRepo, source: str) -> Check:
    """Read a source back from the dataset (`repo` is anonymous) and compare it with what the snapshot records."""
    buffer = Buffer(store)
    out = Check(held=hold_reason(load_source_infos(catalog).get(source)))
    latest = buffer.latest(source)
    if latest is None:
        raise ValueError(f"{source}: no whole snapshot in the store")
    head, tree = _remote(repo)
    with tempfile.TemporaryDirectory(prefix="minetl-verify-") as tmp:

        def fetched(path: str) -> Path:
            return repo.fetch(path, head, Path(tmp))

        record = snapshot_path(source, latest.snapshot_id)
        out.snapshot_ok = record in tree and fetched(record).read_bytes() == (buffer.root / record).read_bytes()
        if out.held:
            return out
        packs: dict[str, set[str]] = {}
        for unit in latest.stored:
            if unit.pack is None:
                path = raw_path(source, unit.sha256, unit.ext)
                if path not in tree:
                    out.bodies_missing += 1
                    continue
                is_ok = _sha256(fetched(path)) == unit.sha256
            else:
                prefix = raw_prefix(source) + unit.pack
                names = [p for p in tree if p.startswith(prefix)]
                if not names:
                    out.bodies_missing += 1
                    continue
                for name in names:
                    if name not in packs:
                        packs[name] = _pack_hashes(fetched(name))
                is_ok = any(unit.sha256 in packs[n] for n in names)
            out.bodies_ok += is_ok
            out.bodies_bad += not is_ok
        for path in buffer.files(tables_prefix(source)):
            if path not in tree:
                out.tables_missing += 1
            elif _sha256(fetched(path)) == _sha256(buffer.root / path):
                out.tables_ok += 1
            else:
                out.tables_differ += 1
    return out
