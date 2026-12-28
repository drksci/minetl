"""The source stage of publishing: copy the local buffer store to the public source dataset (NAMING.md section 2).

A source's raw files go first, then its tables, then its snapshots, so a snapshot is never public before what it
names; a crash anywhere is repaired by running again. Raw files and snapshots are add only: a published path is never
overwritten. Tables are current state: a table folder whose content changed is replaced whole in one commit. A source
whose publisher's terms rule out redistribution stays on this machine: only the record of what was fetched goes out.

The Hub limits how often a dataset is committed to, so one commit carries as many sources as `MAX_FILES` and
`MAX_BYTES` allow. A source is split across commits only when it does not fit in one.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import tempfile
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import batched
from pathlib import Path
from typing import Any, BinaryIO, cast
from urllib.parse import parse_qsl, urlsplit

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.connectors.ports import FIELD_ALIAS, FIELD_DESCRIPTION
from minetl.contracts import (
    raw_path,
    raw_prefix,
    snapshot_path,
    snapshot_prefix,
    source_card_path,
    table_resource,
    tables_prefix,
)
from minetl.contracts.metadata import META_CRS, META_GEO, META_KEY, META_KEY_FROM, META_SNAPSHOT, META_TABLES
from minetl.contracts.paths import CARDS, SNAPSHOTS
from minetl.core.arrow import is_added, is_spoiled
from minetl.core.errors import TransientError
from minetl.core.remote import RemoteFile, git_blob_id, same_content
from minetl.core.sourceinfo import SourceInfo
from minetl.landing.ports import Snapshot
from minetl.landing.raw import StoreRaw
from minetl.runner import card, card_page
from minetl.runner.catalogue import Catalogue, is_on_demand
from minetl.runner.holds import hold_reason
from minetl.sources.catalogue import load_source_infos
from minetl.store.files import FsFiles
from minetl.store.ports import Publisher, Stale
from minetl.store.tables import is_same_table

README = "README.md"
CARDS_MESSAGE = "cards"
MAX_FILES = 99  # a commit holds fewer than a hundred files
MAX_BYTES = 3 * 10**9
BUFFER_BYTES = 50 * 10**9


class RateLimited(TransientError):
    """The dataset host answered 429: nothing more may be sent for a while, `retry_after` seconds when it says."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message, status=429)
        self.retry_after = retry_after


def answered(exc: BaseException) -> int | None:
    """The HTTP status a failure carries, when the other side answered with one."""
    found = getattr(exc, "status", None) or getattr(getattr(exc, "response", None), "status_code", None)
    return found if isinstance(found, int) else None


def is_one_sources_fault(exc: Exception) -> bool:
    """Whether a refused commit may be one source's doing, so that each is worth sending alone: not when the host or
    the connection is what failed."""
    status = answered(exc)
    if status is not None:
        return status < 500 and status not in (401, 403, 429)
    return not isinstance(exc, (TransientError, ConnectionError, TimeoutError))


def is_hub_away(exc: Exception) -> bool:
    """Whether the dataset host is what failed: a 429, a server error or no answer at all."""
    return not is_one_sources_fault(exc) and answered(exc) not in (401, 403)


_URL = re.compile(r"[a-z][a-z0-9+.-]*://[^\s\"'<>\\]+", re.I)
_SECRET_PART = re.compile(r"token|apikey|accesskey|secret|passw|signature|credential")
_SECRET_NAMES = frozenset({"key", "sig", "auth", "pwd", "pw"})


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

    def chain(self, source: str) -> list[Snapshot]:
        """The snapshots that together hold the source now, oldest first."""
        return asyncio.run(self._raw.chain(source))

    def size(self) -> int:
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())


def file_sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _same(path: Path, remote: RemoteFile) -> bool:
    """Whether a local file holds the bytes the dataset lists, by the hash the listing gives. Nothing is downloaded."""
    if path.stat().st_size != remote.size:
        return False
    if remote.lfs_sha256:
        return file_sha256(path) == remote.lfs_sha256
    return git_blob_id(path) == remote.blob_id


def _footer_value(path: Path, key: str) -> str:
    """One value of a table file's footer; empty when it has none."""
    footer: Any = cast("Any", pq).read_metadata(path)
    return cast("dict[bytes, bytes]", footer.metadata or {}).get(key.encode(), b"").decode()


def _schema(file: Path | BinaryIO) -> pa.Schema:
    """A table file's columns and what it says of itself, read from its footer."""
    return cast("Any", pq).read_schema(file)


def _same_table(path: Path, remote: RemoteFile, repo: Publisher) -> bool:
    """Whether the dataset already holds this table: the same bytes, or else one whose footer, which is read by range,
    says the same."""
    if _same(path, remote):
        return True
    with repo.open(remote.path) as published:
        return is_same_table(_schema(path), _schema(published))


def _published(buffer: Buffer, repo: Publisher, tree: Mapping[str, RemoteFile]) -> Callable[[str], bool]:
    """Whether the dataset, whose head has this tree, already holds the local table at a path it lists."""
    return lambda path: _same_table(buffer.root / path, tree[path], repo)


@dataclass(frozen=True)
class Step:
    """Changes that must land in one commit."""

    add: tuple[str, ...] = ()
    delete: tuple[str, ...] = ()


@dataclass
class Changes:
    """What one source still has to send, in the order it must be sent."""

    steps: list[Step] = field(default_factory=list[Step])
    conflicts: list[str] = field(default_factory=list[str])


def changes(
    buffer: Buffer, source: str, tree: Mapping[str, RemoteFile], *, held: bool, is_published: Callable[[str], bool]
) -> Changes:
    """`is_published` says whether the dataset already holds the table at a path it lists."""
    out = Changes()
    # Snapshots are listed before the files they name, so a fetch that runs meanwhile cannot get ahead of its bytes.
    complete = {snapshot_path(source, s.snapshot_id): s for s in buffer.snapshots(source) if s.is_complete}
    if not complete:  # a sample is never published
        return out
    raw = [] if held else buffer.files(raw_prefix(source))
    tables = [] if held else buffer.files(tables_prefix(source))
    whole = {s.snapshot_id for s in complete.values()}
    new: list[Step] = []
    for path in [*raw, *complete]:
        there = tree.get(path)
        if there is None:
            new.append(Step(add=(path,)))
        elif not _same(buffer.root / path, there):
            out.conflicts.append(path)
    folders: dict[str, list[str]] = {}
    for path in tables:
        folders.setdefault(path.rsplit("/", 1)[0], []).append(path)
    replaced: list[Step] = []
    # Only a folder that is here is compared: a table this machine lacks is never a reason to delete one.
    for folder, parts in folders.items():
        if any(
            _footer_value(buffer.root / p, META_SNAPSHOT) not in whole for p in parts
        ):  # a sample never replaces a whole table
            continue
        stale = tuple(sorted(p for p in tree if p.rsplit("/", 1)[0] == folder and p not in parts))
        if stale or not all(p in tree and is_published(p) for p in parts):
            replaced.append(Step(add=tuple(parts), delete=stale))
    # A table that the decode of a whole listing no longer names has left the source; one this machine only lacks is
    # still named. A collection's parts each name their own, so nothing is concluded from them.
    named = set[str]()
    if not any(s.is_delta for s in complete.values()):
        of_whole = (p for p in tables if _footer_value(buffer.root / p, META_SNAPSHOT) in whole)
        named = {n for p in of_whole for n in _footer_value(buffer.root / p, META_TABLES).split(",") if n}
    there = (p for p in tree if named and p.startswith(tables_prefix(source)))
    if gone := tuple(sorted(p for p in there if table_resource(p) not in named)):
        replaced.append(Step(delete=gone))
    snapshots = [s for s in new if s.add[0] in complete]
    out.steps = [s for s in new if s.add[0] not in complete] + replaced + snapshots
    return out


def _source_message(source: str, add: Sequence[str]) -> str:
    """A commit that carries a snapshot names its id, so the commit list can be searched for it."""
    prefix = snapshot_prefix(source)
    ids = [Path(p).stem for p in add if p.startswith(prefix)]
    return f"{source}: {len(add)} files" + "".join(f"; snapshot {i}" for i in ids)


Commit = list[tuple[str, list[Step]]]  # each source's steps that one commit carries


def _message(commit: Commit) -> str:
    """One source's line; for several, a summary line and then a line for each."""
    lines = [_source_message(source, [p for s in steps for p in s.add]) for source, steps in commit]
    if len(lines) == 1:
        return lines[0]
    files = sum(len(s.add) for _, steps in commit for s in steps)
    return "\n".join([f"{len(lines)} sources: {files} files", *lines])


def _weight(buffer: Buffer, steps: Sequence[Step]) -> tuple[int, int]:
    """The files a commit of these steps names, and the bytes it sends."""
    files = sum(len(s.add) + len(s.delete) for s in steps)
    return files, sum((buffer.root / p).stat().st_size for s in steps for p in s.add)


def batches(buffer: Buffer, steps: Sequence[Step]) -> Iterator[list[Step]]:
    """Group steps into commits. A step is never split, so a table larger than a commit's limits gets one of its own."""
    batch: list[Step] = []
    files = size = 0
    for step in steps:
        more_files, more_bytes = _weight(buffer, [step])
        if batch and (files + more_files > MAX_FILES or size + more_bytes > MAX_BYTES):
            yield batch
            batch, files, size = [], 0, 0
        batch.append(step)
        files += more_files
        size += more_bytes
    if batch:
        yield batch


def _commits(buffer: Buffer, todo: Sequence[tuple[str, Sequence[Step]]]) -> Iterator[Commit]:
    """Pack sources into as few commits as the limits allow, in the order given. A source that does not fit in one
    commit gets commits of its own, in the order its steps must be sent."""
    gathered: Commit = []
    files = size = 0
    for source, steps in todo:
        parts = list(batches(buffer, steps))
        more_files, more_bytes = _weight(buffer, steps)
        if gathered and (len(parts) > 1 or files + more_files > MAX_FILES or size + more_bytes > MAX_BYTES):
            yield gathered
            gathered, files, size = [], 0, 0
        if len(parts) > 1:
            yield from ([(source, part)] for part in parts)
            continue
        gathered.append((source, parts[0]))
        files += more_files
        size += more_bytes
    if gathered:
        yield gathered


@dataclass
class Report:
    uploaded: int = 0
    removed: int = 0
    byte_count: int = 0
    commits: int = 0
    cleared: int = 0
    held: dict[str, str] = field(default_factory=dict[str, str])
    failed: dict[str, str] = field(default_factory=dict[str, str])
    waiting: dict[str, Exception] = field(default_factory=dict[str, Exception])  # not sent: the host was away


def _remote(repo: Publisher) -> tuple[str | None, Mapping[str, RemoteFile]]:
    """The head and its files; a dataset that is not there yet has neither."""
    head = repo.head()
    return head, repo.tree() if head else {}


class ReadOnce:
    """A `Publisher` whose dataset is read once: the head and the file list are kept, and read again only after a
    commit of its own, made or refused (`Stale`)."""

    def __init__(self, repo: Publisher) -> None:
        self.repo_id = repo.repo_id
        self._repo = repo
        self._is_ensured = False
        self._head: tuple[str | None] | None = None
        self._tree: Mapping[str, RemoteFile] | None = None

    def ensure(self) -> None:
        if not self._is_ensured:
            self._repo.ensure()
            self._is_ensured = True

    def head(self) -> str | None:
        if self._head is None:
            self._head = (self._repo.head(),)
        return self._head[0]

    def tree(self) -> Mapping[str, RemoteFile]:
        if self._tree is None:
            self._tree = self._repo.tree()
        return self._tree

    def read(self, path: str) -> bytes:
        return self._repo.read(path)

    def open(self, path: str) -> BinaryIO:
        return self._repo.open(path)

    def fetch(self, path: str, folder: Path) -> Path:
        return self._repo.fetch(path, folder)

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str:
        try:
            return self._repo.commit(parent, add, delete, message)
        finally:
            self._head = self._tree = None


def publish(
    store: str,
    catalog: Path,
    repo: Publisher,
    sources: Sequence[str] = (),
    *,
    infos: dict[str, SourceInfo] | None = None,
    on_error: Callable[[str, Exception], None] | None = None,
    buffer_bytes: int | None = BUFFER_BYTES,
    is_carded: bool = True,
    log: Callable[[str], None] = lambda _: None,
) -> Report:
    """Send what these sources have to send, several to a commit. `buffer_bytes=None` never clears the store: for a
    publisher whose copy does not last. With `is_carded` false, the card and the clearing are left to `card_and_clear`,
    once for many sources. `infos` is the catalogue's, when the caller has loaded it. With `on_error`, a source whose
    publishing raises is handed to it and the others go on; those that the host was away for are in the report's
    `waiting`. `RateLimited` is raised as it is: what was not sent stays in the store, and sending again finds what is
    left."""
    buffer, report = Buffer(store), Report()
    infos = load_source_infos(catalog) if infos is None else infos
    repo = repo if isinstance(repo, ReadOnce) else ReadOnce(repo)
    repo.ensure()
    on_demand = _on_demand(catalog, infos)
    pending = [s for s in sources or buffer.sources() if s not in on_demand]  # nothing of one is added
    for attempt in (1, 2):
        done: set[str] = set()
        try:
            repo.head()  # before the catalogue: a source that is withdrawn after this moves the head
            catalogue = Catalogue(catalog)
            withdrawn = catalogue.withdrawn
            pending = [s for s in pending if s not in withdrawn and not catalogue.is_unreadable(s)]
            _send(buffer, infos, repo, pending, report, done, on_error, log)
            break
        except Stale as exc:  # another writer: read the head again and plan what is left
            pending = [s for s in pending if s not in done]
            if attempt == 2:
                if on_error is None:
                    raise
                for source in pending:
                    on_error(source, exc)
    if is_carded:
        _card_and_clear(buffer, catalog, infos, on_demand, repo, report, buffer_bytes)
    return report


def _on_demand(catalog: Path, infos: Mapping[str, SourceInfo]) -> frozenset[str]:
    """The sources whose entry says they are read on demand."""
    catalogue = Catalogue(catalog)
    return frozenset(s for s in infos if is_on_demand(catalogue.raw_entry(s)))


def _plan(
    buffer: Buffer,
    infos: dict[str, SourceInfo],
    repo: Publisher,
    tree: Mapping[str, RemoteFile],
    source: str,
    report: Report,
) -> list[Step]:
    """What one source has to send, checked before it joins any commit; nothing when it may not be sent."""
    reason = hold_reason(infos.get(source))
    snapshots = buffer.snapshots(source)
    if not snapshots:
        report.failed[source] = "no snapshot in the store"
        return []
    if reason:
        report.held[source] = reason
    bad = next((s for s in snapshots if has_secret(s.to_json())), None)
    if bad is not None:
        path = snapshot_path(source, bad.snapshot_id)
        report.failed[source] = f"{path} holds what looks like a credential; nothing of this source was sent"
        return []
    todo = changes(buffer, source, tree, held=reason is not None, is_published=_published(buffer, repo, tree))
    if todo.conflicts:
        report.failed[source] = f"the dataset holds other bytes at: {', '.join(todo.conflicts)}"
        return []
    return todo.steps


def weigh(store: str, catalog: Path, repo: Publisher, source: str, infos: dict[str, SourceInfo]) -> tuple[int, int]:
    """The files and bytes a source would add to a commit now."""
    buffer = Buffer(store)
    tree = _remote(repo)[1]
    return _weight(buffer, _plan(buffer, infos, repo, tree, source, Report()))


def _commit(buffer: Buffer, repo: Publisher, head: str | None, commit: Commit, report: Report) -> str:
    add = [p for _, steps in commit for s in steps for p in s.add]
    delete = [p for _, steps in commit for s in steps for p in s.delete]
    head = repo.commit(add={p: buffer.root / p for p in add}, delete=delete, message=_message(commit), parent=head)
    report.commits += 1
    report.uploaded += len(add)
    report.removed += len(delete)
    report.byte_count += sum((buffer.root / p).stat().st_size for p in add)
    return head


def _send(
    buffer: Buffer,
    infos: dict[str, SourceInfo],
    repo: Publisher,
    sources: Sequence[str],
    report: Report,
    done: set[str],
    on_error: Callable[[str, Exception], None] | None,
    log: Callable[[str], None],
) -> None:
    """One pass over `sources` against one reading of the dataset. `done` gets each source that needs no more work:
    sent, nothing to send, or failed. A request that the host was away for says nothing of its source until a later
    commit gets through; the second such request in a row ends the pass, and what is left waits."""
    away = report.waiting
    away.clear()

    def failed(names: Sequence[str], exc: Exception) -> bool:
        """Whether the pass goes on."""
        if on_error is None:
            raise exc
        if is_hub_away(exc):
            is_second = bool(away)
            away.update(dict.fromkeys(names, exc))
            if is_second:
                away.update((s, exc) for s in sources if s not in done and s not in away)
            return not is_second
        for source in names:
            done.add(source)
            on_error(source, exc)
        return True

    head, tree = _remote(repo)
    todo: list[tuple[str, list[Step]]] = []
    for source in sources:
        try:
            steps = _plan(buffer, infos, repo, tree, source, report)
            if steps:
                files, size = _weight(buffer, steps)
                log(f"{source}: uploading files={files} bytes={size} removing={sum(len(s.delete) for s in steps)}")
                todo.append((source, steps))
            else:
                done.add(source)
        except RateLimited:
            raise
        except Exception as exc:
            if not failed([source], exc):
                return
    last = {source: steps[-1] for source, steps in todo}
    queue = deque(_commits(buffer, todo))
    while queue:
        commit = [(s, steps) for s, steps in queue.popleft() if s not in done and s not in away]
        if not commit:  # a source that failed sends no more
            continue
        try:
            head = _commit(buffer, repo, head, commit, report)
        except (Stale, RateLimited):
            raise
        except Exception as exc:
            if on_error is not None and len(commit) > 1 and is_one_sources_fault(exc):
                queue.extendleft([one] for one in reversed(commit))
            elif not failed([s for s, _ in commit], exc):
                return
            continue
        done.update(s for s, steps in commit if steps[-1] == last[s])
        for source, exc in away.items():  # the host is there: it was theirs
            done.add(source)
            if on_error is not None:
                on_error(source, exc)
        away.clear()


def _card_and_clear(
    buffer: Buffer,
    catalog: Path,
    infos: dict[str, SourceInfo],
    on_demand: frozenset[str],
    repo: Publisher,
    report: Report,
    buffer_bytes: int | None,
) -> None:
    _write_cards(buffer, catalog, infos, on_demand, repo, report)
    if buffer_bytes is not None:
        report.cleared = clear(buffer, infos, _remote(repo)[1], buffer_bytes)


def card_and_clear(
    store: str,
    catalog: Path,
    repo: Publisher,
    buffer_bytes: int | None = BUFFER_BYTES,
    *,
    infos: dict[str, SourceInfo] | None = None,
) -> Report:
    """Bring the cards up to what the dataset holds, and clear published raw files over the buffer's size."""
    report = Report()
    infos = load_source_infos(catalog) if infos is None else infos
    _card_and_clear(Buffer(store), catalog, infos, _on_demand(catalog, infos), repo, report, buffer_bytes)
    return report


def _table(resource: str, files: Sequence[Path]) -> card.Table:
    """A table as the footers of its parts describe it; no row is read. A part without a column holds none of it, and a
    nested column, or one whose file counted no nulls, is not measured."""
    types: dict[str, str] = {}
    filled: dict[str, int | None] = {}
    labels: dict[str, str] = {}
    ours: set[str] = set()
    meta: dict[bytes, bytes] = {}
    rows = 0
    for file in files:
        footer: Any = cast("Any", pq).read_metadata(file)
        schema = _schema(file)
        meta |= schema.metadata or {}
        for arrow in schema:
            if is_added(arrow):
                ours.add(arrow.name)
            said = {k.decode(): v.decode() for k, v in (arrow.metadata or {}).items()}
            if label := ": ".join(filter(None, (said.get(FIELD_ALIAS), said.get(FIELD_DESCRIPTION)))):
                labels[arrow.name] = label
        rows += footer.num_rows
        flat = {footer.schema.column(n).path: n for n in range(footer.num_columns)}
        groups = [footer.row_group(n) for n in range(footer.num_row_groups)]
        for column in footer.schema.to_arrow_schema():
            types.setdefault(column.name, str(column.type))
            before = filled.setdefault(column.name, 0)
            found = [g.column(flat[column.name]).statistics if column.name in flat else None for g in groups]
            stats = [s for s in found if s is not None and s.has_null_count]
            if before is None or len(stats) < len(groups):
                filled[column.name] = None
            else:
                filled[column.name] = before + footer.num_rows - sum(s.null_count for s in stats)
    columns = [
        card_page.Column(name, types[name], "-" if n is None else card_page.share(n, rows), label=labels.get(name))
        for name, n in filled.items()
    ]
    return card.Table(
        resource,
        rows,
        len(files),
        columns=tuple(c for c in columns if c.name not in ours),
        ours=tuple(c for c in columns if c.name in ours),
        key_from=meta.get(META_KEY_FROM.encode(), b"").decode(),
        key_column=meta.get(META_KEY.encode(), b"").decode(),
        crs=meta.get(META_CRS.encode(), b"").decode(),
        has_geometry=META_GEO.encode() in meta,
    )


def _tables(buffer: Buffer, paths: Sequence[str]) -> tuple[card.Table, ...]:
    parts: dict[str, list[Path]] = {}
    for path in sorted(paths):
        parts.setdefault(table_resource(path), []).append(buffer.root / path)
    return tuple(_table(resource, files) for resource, files in sorted(parts.items()))


def _card_row(
    buffer: Buffer,
    source: str,
    info: SourceInfo | None,
    tree: Mapping[str, RemoteFile],
    is_published: Callable[[str], bool],
    *,
    is_kept: bool,
    said: Mapping[str, Any],
) -> card.Source | None:
    public = [s for s in buffer.snapshots(source) if s.is_complete and snapshot_path(source, s.snapshot_id) in tree]
    if not public:
        return None
    last, reason = public[-1], hold_reason(info)
    ids = {s.snapshot_id for s in public}
    held = {u.unit_id: u for s in buffer.chain(source) if s.snapshot_id in ids for u in s.units}
    found: tuple[card.Table, ...] = ()
    state = f"record only: {reason}" if reason else "published"
    if not is_kept:
        state = "read on demand: nothing more is stored or published"
    if reason is None:
        tables = [p for p in buffer.files(tables_prefix(source)) if p.endswith(".parquet")]
        there = {p for p in tree if p.startswith(tables_prefix(source)) and p.endswith(".parquet")}
        if tables and there == set(tables) and all(is_published(p) for p in tables):  # else the rows are not measured
            found = _tables(buffer, tables)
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
        row_count=sum(t.row_count for t in found) if found else None,
        byte_count=sum(u.byte_count for u in held.values()),
        state=state,
        is_delta=last.is_delta,
        covers=", ".join(p for p in (info.admin1_name, info.country_name) if p) if info else "",
        kind=info.kind if info else "",
        summary=said.get("summary"),
        caveats=said.get("caveats"),
        tables=found,
        is_record_only=info is not None and reason is not None,
        has_raw=any(p.startswith(raw_prefix(source)) for p in tree),
        has_tables=any(p.startswith(tables_prefix(source)) for p in tree),
    )


def _is_unreadable(exc: Exception) -> bool:
    """Whether a stored snapshot or table is what cannot be read, and not the dataset or the disk."""
    return is_spoiled(exc) or isinstance(exc, (ValueError, KeyError, TypeError))


def _write_cards(
    buffer: Buffer,
    catalog: Path,
    infos: dict[str, SourceInfo],
    on_demand: frozenset[str],
    repo: Publisher,
    report: Report,
) -> None:
    """Replace the cards whose text changed: one a source, then the dataset's own, which links them. They describe what
    the dataset holds, not what was asked for. The card of a source that this machine lacks is left as it is, and so is
    one whose tables here are not the dataset's, which are what it describes. One that cannot be made, because its
    files here or its country's catalogue file cannot be read, stays too, and then so does the dataset's card, which
    would lose the source. When every source has been withdrawn the dataset's card lists none."""
    catalogue = Catalogue(catalog)
    for attempt in (1, 2):
        head, tree = _remote(repo)
        is_published = _published(buffer, repo, tree)
        rows: list[card.Source] = []
        unmade: list[str] = []
        for s in buffer.sources():
            if catalogue.is_unreadable(s):
                unmade.append(s)
                continue
            said = catalogue.raw_entry(s) if s in infos else {}
            try:
                row = _card_row(buffer, s, infos.get(s), tree, is_published, is_kept=s not in on_demand, said=said)
            except Exception as exc:
                if not _is_unreadable(exc):
                    raise
                unmade.append(s)
                continue
            if row:
                rows.append(row)
        if not rows and (README not in tree or any(p.startswith(SNAPSHOTS) for p in tree)):
            return
        texts: dict[str, bytes] = {}
        for r in rows:
            path = source_card_path(r.source_id)
            is_unmeasured = r.has_tables and not r.tables and not r.is_record_only
            is_unlisted = r.source_id not in infos  # its card still credits the publisher, and we no longer can
            if not ((is_unmeasured or is_unlisted) and path in tree):
                texts[path] = card.render_source(repo.repo_id, r).encode()
        if not unmade:
            texts[README] = card.render(repo.repo_id, rows, list(tree)).encode()
        changed = [p for p, text in texts.items() if not same_content(tree.get(p), text)]
        there = {p.split("/")[1] for p in tree if p.startswith(SNAPSHOTS)}
        stale = [p for p in tree if p.startswith(CARDS) and p not in texts and Path(p).stem not in there]
        try:
            with tempfile.TemporaryDirectory(prefix="minetl-cards-") as tmp:
                for path in changed:
                    (Path(tmp) / path).parent.mkdir(parents=True, exist_ok=True)
                    (Path(tmp) / path).write_bytes(texts[path])
                todo = [*((p, True) for p in stale), *((p, False) for p in changed)]
                for batch in batched(todo, MAX_FILES):
                    add = {p: Path(tmp) / p for p, is_gone in batch if not is_gone}
                    gone = [p for p, is_gone in batch if is_gone]
                    head = repo.commit(add=add, delete=gone, message=CARDS_MESSAGE, parent=head)
                    report.commits += 1
            return
        except Stale:
            if attempt == 2:
                raise


def clear(buffer: Buffer, infos: dict[str, SourceInfo], tree: Mapping[str, RemoteFile], cap: int) -> int:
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
        try:
            snapshots = buffer.snapshots(source)
        except Exception as exc:
            if not _is_unreadable(exc):
                raise
            continue  # what it names cannot be known, so none of its files goes
        for snapshot in snapshots:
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


def verify(store: str, catalog: Path, repo: Publisher, source: str) -> Check:
    """Read a source back from the dataset (`repo` is anonymous) and compare it with what the snapshot records."""
    buffer = Buffer(store)
    out = Check(held=hold_reason(load_source_infos(catalog).get(source)))
    chain = buffer.chain(source)
    if not chain:
        raise ValueError(f"{source}: no whole snapshot in the store")
    tree = _remote(repo)[1]
    with tempfile.TemporaryDirectory(prefix="minetl-verify-") as tmp:

        def fetched(path: str) -> Path:
            return repo.fetch(path, Path(tmp))

        records = [snapshot_path(source, s.snapshot_id) for s in chain]
        out.snapshot_ok = all(r in tree and fetched(r).read_bytes() == (buffer.root / r).read_bytes() for r in records)
        if out.held:
            return out
        packs: dict[str, set[str]] = {}
        held = {u.unit_id: u for s in chain for u in s.stored}
        for unit in held.values():
            if unit.pack is None:
                path = raw_path(source, unit.sha256, unit.ext)
                if path not in tree:
                    out.bodies_missing += 1
                    continue
                is_ok = file_sha256(fetched(path)) == unit.sha256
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
                continue
            got, ours = fetched(path), buffer.root / path
            is_ok = file_sha256(got) == file_sha256(ours) or is_same_table(_schema(ours), _schema(got))
            out.tables_ok += is_ok
            out.tables_differ += not is_ok
    return out
