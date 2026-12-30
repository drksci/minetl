"""Steps as CocoIndex components.

A step is one producer on one partition with one input hash. Its component is memoised on (producer, version,
partition, input hash), so a second run with the same inputs calls nothing; its staging files are target states, so a
step that is no longer asked for has its files removed by CocoIndex. The engine counts producer calls itself.

When the engine's own state is lost, a step whose published output already names the same producer, version and input
hash is not run again: the published bytes are staged as they are (`Published`).
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
from collections.abc import Awaitable, Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

os.environ["COCOINDEX_DISABLE_USAGE_TRACKING"] = "1"  # before the import: it sends usage events otherwise

import cocoindex as coco
import pyarrow as pa
from cocoindex.connectors import localfs

from minetl.contracts import staging_path, table_staging_path
from minetl.contracts.metadata import META_CONTENT, META_INPUT, META_KIND, META_PRODUCER, META_VERSION
from minetl.contracts.sizes import ROW_GROUP_ROWS
from minetl.contracts.states import Cost, OutputKind
from minetl.core.arrow import parquet_bytes
from minetl.engine.readable import is_readable
from minetl.engine.stamp import hashed, stamp
from minetl.producers.spec import Output, ProducerSpec

ROW_GROUP = ROW_GROUP_ROWS
_UNREADABLE = ("MDB_INVALID", "MDB_CORRUPTED", "MDB_VERSION_MISMATCH", "MDB_PAGE_NOTFOUND")  # what LMDB says of state
OPEN = "open"  # in a state folder, while a process has it open
ENDED = 2  # processes in a row that a state may end without anything finished
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Step:
    """One producer run. On a miss `load` reads the inputs (async) and `compute` turns them into output name ->
    table (sync, in a thread); neither is called on a hit."""

    producer: ProducerSpec
    partition: str  # a source id, or `all`
    input_hash: str
    load: Callable[[], Awaitable[Any]] = field(compare=False, repr=False)
    compute: Callable[[Any], Mapping[str, pa.Table]] = field(compare=False, repr=False)
    source: str | None = None
    licence: str | None = None
    unit_id: str | None = None
    metadata: Mapping[str, str] = field(default_factory=lambda: {}, compare=False)  # extra file metadata
    part: int = 0  # which part of the partition it writes; steps of one partition differ in it
    piece: str = ""  # or the named piece of the partition that it makes, as a table of a source

    @property
    def key(self) -> tuple[str, str, int | str]:
        """What tells it from every other step of a stage."""
        return self.producer.id, self.partition, self.piece or self.part

    @property
    def writes(self) -> tuple[Output, ...]:
        return self.producer.outputs

    def __coco_memo_key__(self) -> object:
        more = tuple(x for x in (self.part, self.piece) if x)
        return (self.producer.id, self.producer.version, self.partition, self.input_hash, *more)

    def staged_files(self, root: Path) -> list[tuple[Output, Path]]:
        """This step's staging files under `root`. A step that declares no outputs (a decode: its tables are whatever
        the stored bodies hold) is asked of the files it left."""
        if self.writes:
            return [(o, root / self.staged(o)) for o in self.writes]
        tables = (root / table_staging_path(self.partition, "any", self.input_hash)).parent.parent
        files = sorted(tables.glob(f"*/{self.input_hash}.parquet"))
        return [(Output(f.parent.name, kind=OutputKind.TABLE), f) for f in files]

    def staged(self, output: Output) -> str:
        if output.kind == OutputKind.TABLE:
            return table_staging_path(self.partition, output.name, self.input_hash)
        return staging_path(output.name, self.partition, self.input_hash)


class Published(Protocol):
    """What is already published, for reuse. Returns a file's bytes when it was written by this exact step."""

    async def lookup(self, step: Step, output: Output) -> bytes | None: ...


class NothingPublished:
    async def lookup(self, step: Step, output: Output) -> bytes | None:
        return None


@dataclass
class Counts:
    calls: dict[str, int] = field(default_factory=lambda: {})  # producer id -> times its function ran
    reused: dict[str, int] = field(default_factory=lambda: {})  # producer id -> steps staged from published bytes
    rows: dict[str, int] = field(default_factory=lambda: {})  # output name -> rows written by calls of this run
    error: Exception | None = None  # the engine itself failed: nothing of the stage is published
    failed: dict[tuple[str, str, int | str], Exception] = field(default_factory=lambda: {})  # `Step.key` -> why

    @property
    def total_calls(self) -> int:
        return sum(self.calls.values())


@dataclass
class _Services:
    counts: Counts
    published: Published
    log: Callable[[str], None]


_SERVICES = coco.ContextKey[_Services]("minetl_engine_services")
_FILES = coco.ContextKey[Path]("minetl_engine_files")


def _file(table: pa.Table, step: Step, output: Output, content: str) -> bytes:
    meta = {
        **step.metadata,
        META_PRODUCER: step.producer.id,
        META_VERSION: str(step.producer.version),
        META_INPUT: step.input_hash,
        META_CONTENT: content,
        META_KIND: output.kind,
    }
    kept = {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items() if not k.startswith(b"ARROW")}
    return parquet_bytes(table, {**kept, **meta}, row_group_size=ROW_GROUP)


def _produce(step: Step, inputs: Any) -> tuple[dict[str, bytes], int]:
    """The staging files a step writes, and their rows."""
    out: dict[str, bytes] = {}
    rows = 0
    tables = step.compute(inputs)
    for output in step.writes or tuple(Output(name, kind=OutputKind.TABLE) for name in tables):
        table = tables[output.name]
        rows += table.num_rows
        if output.kind == OutputKind.TABLE:
            table, content = hashed(table)
        else:
            table, content = stamp(
                table,
                output,
                producer=step.producer.id,
                producer_version=step.producer.version,
                input_hash=step.input_hash,
                source=step.source,
                licence=step.licence,
                unit_id=step.unit_id,
            )
        out[step.staged(output)] = _file(table, step, output, content)
    return out, rows


@coco.fn(memo=True)
async def _step(step: Step, target: localfs.DirTarget) -> None:  # pyright: ignore[reportMissingTypeArgument]
    services = coco.use_context(_SERVICES)
    counts = services.counts
    try:
        files: dict[str, bytes] = {}
        if step.producer.cost != Cost.FREE:
            found = {o.name: await services.published.lookup(step, o) for o in step.writes}
            if found and all(v is not None for v in found.values()):
                files = {step.staged(o): found[o.name] or b"" for o in step.writes}
                counts.reused[step.producer.id] = counts.reused.get(step.producer.id, 0) + 1
        if not files:
            inputs = await step.load()
            files, rows = await asyncio.to_thread(_produce, step, inputs)
            services.log(f"{step.producer.id} {step.partition}: files={len(files)} rows={rows}")
            counts.calls[step.producer.id] = counts.calls.get(step.producer.id, 0) + 1
        for name, data in files.items():
            target.declare_file(filename=Path(name), content=data, create_parent_dirs=True)
    except Exception as exc:  # one step's failure is its own: the other steps of the stage go on and are published
        counts.failed[step.key] = exc
        raise


@coco.fn
async def _main(steps: Sequence[Step], one_at_a_time: bool) -> None:
    target = await localfs.mount_dir_target(_FILES)
    for step in steps:
        # the part is always in the path: a path cannot be both a component and the parent of one
        piece = (step.piece,) if step.piece else ()
        handle = await coco.mount(
            coco.component_subpath(step.producer.id, step.partition, step.part, *piece), _step, step, target
        )
        if one_at_a_time:  # the gate: ready once the step's files are written, or it has failed or been cancelled
            await handle.ready()


async def _failed(error: BaseException, context: coco.ExceptionContext) -> None:
    """In place of CocoIndex's own log, which gives the error and its traceback: a publisher's values, and paths."""
    if not isinstance(error, Exception):
        raise error
    _LOG.error("%s failed: %s", context.stable_path, type(error).__name__)


class UnreadableStateError(RuntimeError):
    """CocoIndex's state in a folder cannot be used. The caller discards it and starts again without it."""


def is_unreadable(error: BaseException) -> bool:
    """Whether LMDB says so, on opening or at a page met later."""
    return isinstance(error, RuntimeError) and any(word in str(error) for word in _UNREADABLE)


def _ended_before(mark: Path, at: int) -> int:
    """How many processes in a row ended without getting further than `at`, with the one that left this mark."""
    try:
        ended, before = (int(word) for word in mark.read_text().split())
    except ValueError:  # it was ended as it wrote the mark
        return 0
    return 0 if at > before else ended + 1


@contextmanager
def opened(
    state: Path,
    app: str,
    context: coco.ContextProvider,
    progress: Callable[[], int],
    told: Callable[..., Awaitable[None]] | None = None,
) -> Generator[coco.Environment]:
    """CocoIndex over the state in a folder, for as long as it is used. `told` hears of a component that failed on its
    own. Raises `UnreadableStateError` when what is there cannot be used.

    A file marks the folder while it is open. One that is found says that the process before was killed, by us or by a
    spoiled page, so the state is tried in a process of its own before this one touches it. That does not see every
    spoiled page, so the file also counts the processes in a row that ended here without getting further: `progress` is
    a number that grows with what is finished. After `ENDED` of them the state is not used, whatever the trial says."""
    state.mkdir(parents=True, exist_ok=True)
    mark = state / OPEN
    at, ended = progress(), 0
    if mark.exists():
        ended = _ended_before(mark, at)
        if ended >= ENDED:
            raise UnreadableStateError(f"{state}: {ended} processes in a row ended while they used it")
        if not is_readable(state, app):
            raise UnreadableStateError(f"{state}: a process that read it did not end in order")
    mark.write_text(f"{ended} {at}")
    try:
        env = coco.Environment(
            coco.Settings(db_path=state), name=str(state), context_provider=context, exception_handler=told
        )
        try:
            yield env
        finally:
            env.close()
    except RuntimeError as exc:
        if not is_unreadable(exc):
            raise
        raise UnreadableStateError(f"{state}: {exc}") from exc
    finally:
        mark.unlink(missing_ok=True)


class Engine:
    """One stage of a run: a set of steps whose inputs are already published. `work` holds the stage's staging files
    (`files/`) and CocoIndex's state (`state/`); both can be deleted at any time at the cost of recomputing."""

    def __init__(self, work: Path, name: str) -> None:
        self.work = work
        self.name = name
        self.files = work / "files"

    def update(
        self,
        steps: Sequence[Step],
        published: Published | None = None,
        log: Callable[[str], None] = lambda _: None,
        *,
        one_at_a_time: bool = False,
    ) -> Counts:
        """`log` is told of each step as it is done, with its counts. With `one_at_a_time` a step is loaded only when
        the one before it has written its files, so the stage holds one step's inputs and rows."""
        keys = [s.key for s in steps]
        if len(set(keys)) != len(keys):
            raise ValueError(f"stage {self.name}: a producer is asked for the same partition twice")
        for _ in range(2):
            try:
                return self._update(steps, published or NothingPublished(), log, one_at_a_time)
            except UnreadableStateError:
                shutil.rmtree(self.work)  # what is published is reused by its hash
        raise RuntimeError(f"stage {self.name}: a new state folder cannot be read")

    def _update(
        self, steps: Sequence[Step], published: Published, log: Callable[[str], None], one_at_a_time: bool
    ) -> Counts:
        counts, name = Counts(), f"minetl_{self.name}"
        context = coco.ContextProvider()
        context.provide(_SERVICES, _Services(counts, published, log))
        context.provide(_FILES, self.files)

        def finished() -> int:
            return max((p.stat().st_mtime_ns for p in self.files.rglob("*") if p.is_file()), default=0)

        with opened(self.work / "state", name, context, finished, _failed) as env:
            app = coco.App(coco.AppConfig(name=name, environment=env), _main, tuple(steps), one_at_a_time)
            try:
                app.update_blocking()
            except Exception as exc:
                if found := next((e for e in (exc, *counts.failed.values()) if is_unreadable(e)), None):
                    raise found from None
                if not counts.failed:
                    counts.error = exc
        return counts
