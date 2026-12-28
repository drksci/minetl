"""`run`: the whole cycle. Fetch what is due, decode, build the facets, publish both datasets, say what needs a person.

It composes the stages (`fill`, `run`, `publish`, `publish_facets`) and keeps no state of its own: what is left to do
is worked out from the catalogue, the store, the datasets and the run history (a file in the store's root), so the
next run repairs one that was killed. It starts by bringing what is already stored up to date (decode, publish,
facets), then fetches in passes until nothing more is due that it can fetch. A source that fails or is held is left for
a later run.

Sources that are ready wait and are sent together (`publish`): when they fill a commit, when the first has waited
`SEND_AFTER`, and at the end of a pass; at the start everything stored goes in as few commits as the limits allow. So
the source dataset gets at most 6 commits an hour from the clock, one for every half commit or more of files or bytes
gathered, one at the end of each pass, and the card. A 429 pauses publishing for the time the Hub gives, and a Hub that
is away for a minute at a time, while fetching goes on; what waits is sent afterwards, or is left in the store for the
next run. A refused credential ends publishing and nothing else.

Every run ends, and with its summary: a source has at most `MAX_TURNS` turns that end at the time cap, no fetch starts
without room on the disk, and an error that is no source's is noted (`RUN_ROW`) and said by its place in our code.
"""

from __future__ import annotations

import asyncio
import shutil
import traceback
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cached_property, partial
from pathlib import Path
from typing import Any, cast

import yaml

from minetl.connectors.ports import Backoff, Limits
from minetl.contracts import ErrorClass, facet_prefix, snapshot_prefix, tables_prefix
from minetl.contracts.records import RunRow
from minetl.contracts.states import AttemptStage, BuildStage, RowKind, RunStatus, SourceState, Unclassed
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.core.sourceinfo import SourceInfo
from minetl.landing.check import REASONS, classify
from minetl.landing.collection import collection_of
from minetl.landing.land import land_collection
from minetl.landing.ports import PLAIN
from minetl.landing.raw import DAMAGED, FETCH, SOURCE_REPO, StoreRaw
from minetl.producers.statement import STATEMENT
from minetl.runner.catalogue import Catalogue, SourcePlan, document, is_on_demand, waits_for
from minetl.runner.fill import (
    CAPPED,
    DECODE,
    PARALLEL,
    SOURCE_CAP,
    UNFILLED,
    fill,
    is_filled,
    last_fetch,
    listed,
    waiting_on,
)
from minetl.runner.holds import column_held, column_hold, columns
from minetl.runner.publish import (
    MAX_BYTES,
    MAX_FILES,
    Buffer,
    RateLimited,
    ReadOnce,
    answered,
    card_and_clear,
    is_hub_away,
    publish,
    verify,
    weigh,
)
from minetl.runner.publish_facets import FACETS_REPO, GoneError, RefusedError, publish_facets, verify_facets
from minetl.runner.rehearse import Rehearsal
from minetl.runner.run import NoNetwork, SiteMemoryError, run
from minetl.runner.runlog import history, record, store_root
from minetl.runner.selection import selection
from minetl.runner.status import (
    DAMAGED_FILES,
    PUBLISH_ROW,
    RUN_ROW,
    SITE_ROW,
    State,
    catalogue_lines,
    counted_of,
    errata_lines,
    history_lines,
    resting_lines,
    states,
    summary,
)
from minetl.runner.withdraw import facet_files
from minetl.sources.catalogue import load_source_infos
from minetl.store.files import FsFiles
from minetl.store.ports import Publisher

# free on the disks of the store and of the work folder before each fetch starts: what the fetches side by side may
# hold, as each may fill its scratch before it is stored. The run history is written from it when a disk fills up
RESERVE_BYTES = PARALLEL * Limits().max_scratch_bytes
FLOOR_BYTES = 2 * RESERVE_BYTES  # on the disk of the work folder before a run starts, so that it gets somewhere
MAX_TURNS = 4  # of one source in a run that ended at the time cap: three hours, and then the next run goes on
TRANSIENT = (
    FETCH,
    DECODE,
    BuildStage.BASE,
    BuildStage.DERIVED,
)  # in the work folder; all can be made again
SEND_AFTER = timedelta(minutes=10)  # the longest a source waits for company in a commit
TICK_S = 30.0  # how often that is looked at while nothing finishes
PAUSE = timedelta(minutes=10)  # after a 429 that names no time
MIN_PAUSE = timedelta(minutes=1)  # never a tight retry, whatever a 429 names
NAMED = 3  # how many are named: of the files a collection lost, of the sources that wait
MAX_WAIT = timedelta(hours=1)  # the longest a finished run waits out a pause before leaving it to the next
REFUSED_CREDENTIAL = "the Hub refused the credential"
UNPUBLISHED = "nothing was published and no facet was built: the next `run` does both with what is stored"
Log = Callable[[str], None]


@dataclass(frozen=True)
class Options:
    sources: tuple[str, ...] = ()  # empty: every source in the catalogue
    is_offline: bool = False  # no fetch and no publish: replay what is landed
    is_unpublished: bool = False  # fetch, store and decode; build no facet, and neither ask nor tell a dataset anything
    accept: frozenset[str] = frozenset()  # sources (or `site`) whose hold a person has released
    floor_bytes: int = FLOOR_BYTES  # to start with; half of it, the reserve, before each fetch
    cap: timedelta = SOURCE_CAP
    parallel: int = PARALLEL


def catalogue_sources(catalog: Path) -> list[str]:
    """Every catalogue entry a run fetches."""
    out: list[str] = []
    catalogue = Catalogue(catalog)
    for source, entry in _entries(catalogue):
        if (
            not entry.get("not_filled")
            and not is_on_demand(entry)
            and not waits_for(entry)
            and is_filled(catalogue, source, str(entry.get("kind")))
        ):
            out.append(source)
    return out


def _entries(catalogue: Catalogue) -> list[tuple[str, dict[str, Any]]]:
    """Every entry as written; one that is not a mapping has none of its keys."""
    out: list[tuple[str, dict[str, Any]]] = []
    for path in sorted((catalogue.root / "sources").glob("*.yaml")):
        if path.stem in catalogue.unreadable:  # one country's file being wrong does not stop the others
            continue
        data: Any = document(path) or {}
        for source, entry in cast("dict[str, Any]", data).items():
            out.append((source, cast("dict[str, Any]", entry) if isinstance(entry, dict) else {}))
    return out


def all_sources(catalog: Path) -> list[str]:
    """Every catalogue entry, filled or not: what `status` gives a state."""
    return [source for source, _ in _entries(Catalogue(catalog))]


def _free(folder: Path) -> int:
    return shutil.disk_usage(folder).free


def trim(work: Path, floor_bytes: int, free: Callable[[Path], int] = _free) -> bool:
    """While the disk has less than the floor free, delete what a run can make again, oldest first. Whether the floor
    is met."""
    if free(work) >= floor_bytes:
        return True
    found = [p for name in TRANSIENT if (work / name).is_dir() for p in (work / name).iterdir()]
    for path in sorted(found, key=lambda p: p.stat().st_mtime):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
        if free(work) >= floor_bytes:
            return True
    return False


def published_paths(repo: Publisher) -> set[str]:
    return set(repo.tree()) if repo.head() else set()


def public_paths(source_repo: Publisher, facets_repo: Publisher, catalog: Path) -> set[str]:
    """What `status` reads: the paths of the source dataset and, while a source is marked to be withdrawn, the facet
    files too, which may still have some of it."""
    paths = published_paths(source_repo)
    return paths | facet_files(published_paths(facets_repo)) if Catalogue(catalog).withdrawn else paths


def _build_failure(catalogue: Catalogue, partition: str, exc: Exception) -> str:
    """Why a facet's step failed, in words a person can act on: the key or column, and the file to edit. The text of
    an error other than a missing name may quote the data, so only its kind is said."""
    is_said = isinstance(exc, (KeyError, SiteMemoryError)) and exc.args  # a name, or our own counts
    why = str(exc.args[0]) if is_said else type(exc).__name__
    if isinstance(exc, yaml.MarkedYAMLError) and exc.problem_mark is not None:
        why = f"not valid YAML at line {exc.problem_mark.line + 1}"
    try:
        file = catalogue.source(partition).mapping_file
    except Exception:  # `all`, or an entry that cannot be read
        file = None
    return f"{partition}: {why.removeprefix(f'{partition}: ')}" + (
        f" (edit catalog/mappings/{file.name})" if file is not None else ""
    )


def _lost(source: str, files: Sequence[str]) -> str:
    """What is said of the stored files of a collection that are damaged and were not decoded."""
    named = ", ".join(files[:NAMED]) + (f" and {len(files) - NAMED} more" if len(files) > NAMED else "")
    return (
        f"{AttemptStage.DECODE}: {counted_of(len(files), 'stored file')} {'is' if len(files) == 1 else 'are'} "
        f"{DAMAGED_FILES}: {named}. A fetch brings back what is still listed. For the rest, remove what "
        f"{FETCH}/{source}/{DAMAGED} in the work folder names, and the published copy is read"
    )


def _refused_credential(exc: Exception) -> bool:
    return getattr(getattr(exc, "response", None), "status_code", None) in (401, 403)


def place(exc: BaseException) -> str:
    """The class of an error and where in our code it came from. Never its text, which may quote data."""
    while isinstance(exc, BaseExceptionGroup):
        exc = cast("BaseExceptionGroup[BaseException]", exc).exceptions[0]
    package = Path(__file__).resolve().parents[1]
    ours = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).is_relative_to(package)]
    at = f" at {Path(ours[-1].filename).relative_to(package).as_posix()}:{ours[-1].lineno}" if ours else ""
    return f"{type(exc).__name__}{at}"


class _Cycle:
    def __init__(
        self,
        url: str,
        work: Path,
        catalog: Path,
        source_repo: Publisher,
        facets_repo: Publisher,
        options: Options,
        *,
        http: Callable[[Backoff], HttpClient],
        staging: ObjectStore,
        now: Callable[[], datetime],
        sleep: Callable[[float], Awaitable[None]],
        log: Log,
    ) -> None:
        self.url, self.work, self.catalog, self.options = url, work, catalog, options
        self.source_repo, self.facets_repo = ReadOnce(source_repo), facets_repo
        self.http, self.staging, self.now, self.sleep, self.log = http, staging, now, sleep, log
        self.store = FsFiles(url)
        self.root = store_root(self.store)
        self.raw = StoreRaw(self.store, work / FETCH)
        self.catalogue = Catalogue(catalog)
        self.run_id = f"urn:minetl:run:run/{now().astimezone(UTC).strftime('%Y-%m-%dt%H%M%Sz')}"
        self.decoding = asyncio.Lock()  # the one user of the store's open pack and of the engine
        self.sending = asyncio.Lock()  # one commit at a time
        self.broken: str | None = None  # why nothing more is sent: fetching goes on
        self.stopped: str | None = None  # why the run ended before its work was done
        self.lost: dict[str, str] = {}  # by source, what is said of its stored files that are damaged
        self.waiting: dict[str, tuple[int, int]] = {}  # ready to be sent: source -> files and bytes
        self.since: datetime | None = None  # when the first of them began to wait
        self.paused_until: datetime | None = None  # after a 429, or when the Hub is away
        self.is_limited = False  # whether a 429 is why
        self.why_paused = ""
        self.owes_facets = False  # facets that a pause kept back
        self.shown = {  # what the holds said, before this run, that a person now accepts
            s: last.message
            for s in options.accept
            if (last := self._last_check(s)) is not None and last.status == RunStatus.HELD
        }

    @cached_property
    def infos(self) -> dict[str, SourceInfo]:
        """The catalogue as publishing reads it, loaded once a run, without the country files that cannot be read."""

        def passed_over(path: Path, why: Exception) -> None:
            """`catalogue_lines` says which file it is."""

        return load_source_infos(self.catalog, passed_over)

    @property
    def is_sending(self) -> bool:
        """Whether this run publishes."""
        return not self.options.is_offline and not self.options.is_unpublished

    def _in_scope(self, source: str) -> bool:
        return not self.options.sources or source in self.options.sources

    def _last_check(self, source: str) -> RunRow | None:
        return next((r for r in reversed(history(self.root)) if r.kind == RowKind.CHECK and r.source == source), None)

    async def _column_hold(self, plan: SourcePlan) -> str | None:
        """The column hold of a source, unless a person has seen just this one and accepts it."""
        hold = await column_hold(self.store, plan)
        return None if hold is not None and hold == self.shown.get(plan.entry.source_id) else hold

    def _is_unsent(self, source: str) -> bool:
        """Whether the last thing found of a source is that publishing it failed."""
        last = self._last_check(source)
        return last is not None and (last.message or "").startswith(f"{AttemptStage.PUBLISH}:")

    def note(self, source: str, status: RunStatus, message: str | None = None, error_class: str | None = None) -> None:
        """What a stage after the fetch found, as a `check` row, written when it differs from the last one."""
        last = self._last_check(source)
        if (last is None and status == RunStatus.OK) or (last and (last.status, last.message) == (status, message)):
            return
        at = self.now().isoformat()
        record(self.root, RunRow(source, self.run_id, RowKind.CHECK, at, at, status, error_class, message))
        self.log(f"{source}: {status}" + (f": {message}" if message else ""))

    def _failed(self, source: str, stage: AttemptStage, exc: Exception) -> None:
        kind, why = classify(exc), None
        if stage != AttemptStage.DECODE and (status := answered(exc)) is not None:
            why = f"the Hub answered {status}"
            if status >= 500:
                kind = ErrorClass.TRANSIENT
        elif stage == AttemptStage.PUBLISH and is_hub_away(exc):
            why = "the Hub did not answer"
        self.note(source, RunStatus.FAILED, f"{stage}: {why or REASONS[kind]} ({type(exc).__name__})", kind.value)

    def _note_good(self, source: str) -> None:
        """Nothing is wrong with a source, but for the stored files it lost."""
        if source in self.lost:
            self.note(source, RunStatus.FAILED, self.lost[source], ErrorClass.RESOURCE.value)
        else:
            self.note(source, RunStatus.OK)

    # -- one source after its fetch

    async def finish(self, source: str) -> bool:
        """Decode what is stored of a source. Whether it is now to be published: not when it failed, is held, or this
        run publishes nothing. Nothing is done twice."""
        if self.catalogue.is_unreadable(source):  # its country's file: nothing is known of it, and nothing changes
            return False
        is_out = source in self.catalogue.withdrawn or is_on_demand(self.catalogue.raw_entry(source))
        if is_out:  # what was stored before stays, and goes nowhere
            return False
        try:
            # one that has left the catalogue is left as it is; an entry that cannot be read is the source's failure
            plan = self.catalogue.source(source) if self.catalogue.raw_entry(source) else None
            async with self.decoding:
                if await self.raw.snapshot(source, complete=False) is None:
                    return False
                hold = None
                if plan is not None:
                    work = self.work / DECODE / source
                    report = await run(
                        self.store,
                        self.raw,
                        work,
                        self.catalog,
                        [source],
                        stages=(BuildStage.TABLES,),
                        log=self._stage_log(source),
                    )
                    await self.raw.discard(source)
                    if report.failure is not None:
                        raise report.failure
                    self.lost.pop(source, None)
                    if report.lost:
                        self.lost[source] = _lost(source, report.lost)
                    # a missing column is accepted by building the facets without it, so not by a run that builds none
                    is_seen = not self.options.is_unpublished
                    hold = await (self._column_hold(plan) if is_seen else column_hold(self.store, plan))
            if hold:
                self.note(source, RunStatus.HELD, hold)
            elif self.is_sending and self.broken is None:
                return True
            elif source in self.lost or not self._is_unsent(source):  # that it could not be sent is still so
                self._note_good(source)
        except Exception as exc:  # one source's failure is its own
            self._failed(source, AttemptStage.DECODE, exc)
        return False

    # -- publishing

    def _is_paused(self) -> bool:
        return self.paused_until is not None and self.now() < self.paused_until

    def _pause(self, exc: Exception) -> None:
        """Send nothing for a while: the Hub answered 429, or it is away."""
        wait = MIN_PAUSE
        if isinstance(exc, RateLimited):
            wait = PAUSE if exc.retry_after is None else max(MIN_PAUSE, timedelta(seconds=exc.retry_after))
        self.paused_until = self.now() + wait
        status = answered(exc)
        self.is_limited = status == 429
        self.why_paused = "the Hub cannot be reached" if status is None else f"the Hub answered {status}"
        self.log(f"{self.why_paused}: publishing pauses for {wait.total_seconds() / 60:.0f} minutes")

    async def queue(self, source: str) -> None:
        """Have a source wait to be sent with others."""
        async with self.sending:
            weight = (0, 0)  # unknown: it goes at the latest when the clock or the pass says so
            if not self._is_paused():
                try:
                    weight = await asyncio.to_thread(
                        weigh, self.url, self.catalog, self.source_repo, source, self.infos
                    )
                except Exception as exc:  # of any other, sending it says what is wrong
                    if is_hub_away(exc):
                        self._pause(exc)
            self.waiting[source] = weight
            self.since = self.since or self.now()
        await self.flush()

    async def flush(self, *, is_forced: bool = False) -> None:
        """Send what waits, when it fills a commit, has waited long enough or `is_forced`; not during a pause."""
        async with self.sending:
            if not self.waiting or self.broken is not None or self._is_paused():
                return
            is_full = sum(f for f, _ in self.waiting.values()) >= MAX_FILES
            is_full = is_full or sum(b for _, b in self.waiting.values()) >= MAX_BYTES
            is_old = self.since is not None and self.now() - self.since >= SEND_AFTER
            if not (is_forced or is_full or is_old):
                return
            sources = list(self.waiting)
            left = await self._send(sources)
            for source in sources:
                if source not in left:
                    del self.waiting[source]
            self.since = self.since if left else None

    async def _send(self, sources: Sequence[str]) -> Collection[str]:
        """Publish these sources in one call, which reads the dataset once however many there are. Those that a 429 or
        a Hub that is away kept back are returned: they go on waiting, and none of them has failed."""
        errors: dict[str, Exception] = {}

        def on_error(source: str, exc: Exception) -> None:
            errors[source] = exc
            if _refused_credential(exc):  # nothing else can be sent either
                raise exc

        try:
            sent = await asyncio.to_thread(
                publish,
                self.url,
                self.catalog,
                self.source_repo,
                sources,
                infos=self.infos,
                on_error=on_error,
                buffer_bytes=None,
                is_carded=False,
                log=self.log,
            )
        except Exception as exc:
            if is_hub_away(exc):
                self._pause(exc)
                return sources
            if _refused_credential(exc):  # no source's fault
                self.broken = REFUSED_CREDENTIAL
                return sources
            for source in errors or sources:
                self._failed(source, AttemptStage.PUBLISH, errors.get(source, exc))
            return ()
        if sent.waiting:
            self._pause(next(iter(sent.waiting.values())))
        for source in sources:
            if source in sent.waiting:
                continue
            if source in errors:
                self._failed(source, AttemptStage.PUBLISH, errors[source])
            elif why := sent.failed.get(source):
                self.note(source, RunStatus.FAILED, f"{AttemptStage.PUBLISH}: {why}", Unclassed.ERROR)
            else:
                self._note_good(source)
        return sent.waiting

    async def drain(self) -> None:
        """At the end of the run: wait out a pause, try once more, and say what is left for the next run."""
        is_owed = bool(self.waiting) or self.owes_facets
        left = self.paused_until - self.now() if self.paused_until is not None else timedelta(0)
        if is_owed and timedelta(0) < left <= MAX_WAIT:
            await self.sleep(left.total_seconds())
        await self.flush(is_forced=True)
        if not self.is_limited:  # a source that the Hub never takes keeps neither the facets nor the card back
            self.paused_until = None
        if self.owes_facets and not self._is_paused():
            await self.facets()
        is_carded = (
            self.broken is None
            and not self._is_paused()
            and await self._ask_the_hub(
                partial(card_and_clear, self.url, self.catalog, self.source_repo, infos=self.infos)
            )
        )
        if self.broken is not None:
            said = f"{AttemptStage.PUBLISH}: {self.broken}: what is stored stays here until a run has a good one"
            self.note(PUBLISH_ROW, RunStatus.FAILED, said, ErrorClass.REFUSED.value)
            return
        names = f"{len(self.waiting)} sources" if len(self.waiting) > NAMED else ", ".join(sorted(self.waiting))
        kept = [names] * bool(self.waiting) + ["the facets"] * self.owes_facets
        if kept or not is_carded:
            stay = "stays" if len(self.waiting) == 1 and not self.owes_facets else "stay"
            left_over = f"{' and '.join(kept)} {stay} in the store" if kept else "the card is left"
            said = f"{AttemptStage.PUBLISH}: {self.why_paused}: {left_over} for the next run"
            self.note(PUBLISH_ROW, RunStatus.FAILED, said, ErrorClass.TRANSIENT.value)
        else:
            self.note(PUBLISH_ROW, RunStatus.OK)

    def _stage_log(self, source: str | None = None) -> Log:
        """Says what a stage did, of a source when one is named; nothing when it had nothing to do."""

        def say(line: str) -> None:
            if "steps=0 " not in line:
                self.log(f"{source}: {line}" if source else line)

        return say

    async def _after_fetch(self, row: RunRow) -> None:
        is_said = (row.message or "").startswith(f"{AttemptStage.DECODE}:")  # the row already says it failed
        if not is_said and await self.finish(row.source):
            await self.queue(row.source)

    # -- the facets

    async def _held_sources(self, stored: Sequence[str], problems: list[str]) -> tuple[list[str], set[str]]:
        """The mapped sources whose statements may be built, and those that keep the ones they have: held, or with a
        mapping that cannot be read, which is added to `problems`."""
        mapped: list[str] = []
        held: set[str] = set()
        for source in stored:
            if source in self.catalogue.withdrawn:
                continue
            if not self.catalogue.raw_entry(source) or not await self.store.list(tables_prefix(source)):
                continue
            try:
                plan = self.catalogue.source(source)
                if plan.mapping_file is None:
                    continue
                await columns(self.store, plan)  # what the statement step reads of the mapping before it runs
                is_held = await self._column_hold(plan) is not None
            except Exception as exc:
                problems.append(_build_failure(self.catalogue, source, exc))
                is_held = True
            if is_held:
                held.add(source)
            elif self._in_scope(source):
                mapped.append(source)
        return mapped, held

    async def facets(self) -> None:
        """Build the statements and sites that are out of date (the engine skips the rest) and publish them. A source
        whose statements fail keeps the ones it had, and the others go on. While a country file cannot be read they
        stay as they are: they would lose its sources."""
        if self.options.is_unpublished or self.catalogue.unreadable:
            return
        problems: list[str] = []
        error_class: str = Unclassed.ERROR
        try:
            mapped, held = await self._held_sources(Buffer(self.url).sources(), problems)
            for stages, sources in (((BuildStage.BASE,), mapped), ((BuildStage.DERIVED,), list[str]())):
                if stages == (BuildStage.BASE,) and not sources:
                    continue
                report = await run(
                    self.store,
                    self.raw,
                    self.work,
                    self.catalog,
                    sources,
                    stages=stages,
                    log=self._stage_log(),
                )
                problems += [_build_failure(self.catalogue, p, why) for p, why in sorted(report.failed.items())]
                if any(isinstance(why, SiteMemoryError) for why in report.failed.values()):
                    error_class = ErrorClass.RESOURCE.value
                if report.failure is not None and not report.failed:
                    problems.append(type(report.failure).__name__)
            statements = await self.store.list(facet_prefix(STATEMENT.output("statement").name))
            if statements and not self.options.is_offline and self.broken is None:
                await self._publish_facets(frozenset(held))
            if problems:
                self.note(SITE_ROW, RunStatus.FAILED, f"{AttemptStage.BUILD}: {'; '.join(problems)}", error_class)
            else:
                self.note(SITE_ROW, RunStatus.OK)
        except GoneError as exc:
            self.note(SITE_ROW, RunStatus.HELD, str(exc))
        except RefusedError as exc:
            if problems:  # the cause: what was not built cannot be published
                self.note(SITE_ROW, RunStatus.FAILED, f"{AttemptStage.BUILD}: {'; '.join(problems)}", error_class)
            else:
                self.note(SITE_ROW, RunStatus.FAILED, f"{AttemptStage.PUBLISH}: {exc}", Unclassed.ERROR)
        except Exception as exc:
            is_refused = _refused_credential(exc)
            if is_refused:
                self.broken = REFUSED_CREDENTIAL
            if problems:  # the cause: the sites are not built without every mapping, and the last good ones stay
                self.note(SITE_ROW, RunStatus.FAILED, f"{AttemptStage.BUILD}: {'; '.join(problems)}", error_class)
            elif not is_refused:
                self._failed(SITE_ROW, AttemptStage.FACETS, exc)

    async def _publish_facets(self, held: frozenset[str]) -> None:
        self.owes_facets = self._is_paused()
        if self.owes_facets:
            return
        try:
            async with self.sending:
                # the sources' cards first: the facets' cards link to them
                await asyncio.to_thread(
                    card_and_clear, self.url, self.catalog, self.source_repo, None, infos=self.infos
                )
                published = await asyncio.to_thread(published_paths, self.source_repo)
                await asyncio.to_thread(
                    publish_facets,
                    Path(cast("str", self.store.local_path(""))),
                    self.catalog,
                    self.facets_repo,
                    infos=self.infos,
                    accept_gone=SITE_ROW in self.options.accept,
                    held=held,
                    log=self.log,
                    published=published,
                )
        except Exception as exc:
            if not is_hub_away(exc):
                raise
            self._pause(exc)
            self.owes_facets = True

    # -- the passes

    async def _tick(self, stop: asyncio.Event) -> None:
        """Send what has waited long enough while nothing else finishes."""
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), TICK_S)
            except TimeoutError:
                await self.flush()

    async def passes(self, sources: Sequence[str]) -> None:
        """Fetch in passes until one records nothing. A source that failed, was held or got nowhere is left, and so is
        one that has had its turns."""
        left: set[str] = set()
        turns = Counter[str]()
        force = set(self.options.accept)
        while self.stopped is None:
            due = [s for s in sources if s not in left]
            stop = asyncio.Event()
            ticker = asyncio.create_task(self._tick(stop))
            try:
                rows = await fill(
                    self.store,
                    self.raw,
                    self.work,
                    self.catalog,
                    due,
                    http=self.http,
                    staging=self.staging,
                    run_id=self.run_id,
                    accept=self.options.accept,
                    force=force,
                    now=self.now,
                    log=self.log,
                    parallel=self.options.parallel,
                    cap=self.options.cap,
                    decoding=self.decoding,
                    then=self._after_fetch,
                    has_room=self._has_room,
                )
            finally:  # never cancelled: a commit under way is finished
                stop.set()
                await ticker
            await self.flush(is_forced=True)
            if not rows:
                return
            for row in rows:
                force.discard(row.source)  # once only
                is_stuck = row.status in UNFILLED
                if listed(self.catalogue, row.source) is not None:
                    is_stuck = is_stuck or not row.changed_unit_count  # a slice that got no file, capped or not
                elif row.message == CAPPED:
                    is_stuck = False  # the time cap cut a listing that is still coming in
                turns[row.source] += row.message == CAPPED
                if is_stuck or turns[row.source] >= MAX_TURNS:
                    left.add(row.source)
            await self.facets()

    def _has_room(self) -> bool:
        """Whether another fetch may start. Once there was no room none does, though some may come back."""
        needed = self.options.floor_bytes // 2
        if self.stopped is None and min(_free(self.work), _free(self.root)) < needed:
            self.stopped = f"stopped fetching: less than {needed} bytes free on the disk"
            self.log(self.stopped)
            self.note(RUN_ROW, RunStatus.FAILED, self.stopped, ErrorClass.RESOURCE.value)
        return self.stopped is None

    async def _ask_the_hub(self, ask: Callable[[], object]) -> bool:
        """One request of the run's own, not of a source. Neither a Hub that is away nor a refused credential stops a
        fetch. Whether it was answered."""
        try:
            await asyncio.to_thread(ask)
        except Exception as exc:
            if _refused_credential(exc):
                self.broken = REFUSED_CREDENTIAL
                return False
            if not is_hub_away(exc):
                raise
            self._pause(exc)
            return False
        return True

    async def go(self) -> int:
        """The run and its summary, which comes whatever went wrong in the run."""
        if not trim(self.work, self.options.floor_bytes):
            self.stopped = f"stopped: less than {self.options.floor_bytes} bytes free on the disk, and nothing to trim"
            self.log(self.stopped)
            self.note(RUN_ROW, RunStatus.FAILED, self.stopped, ErrorClass.RESOURCE.value)
            return 2
        try:
            await self._work()
            if self.stopped is None:
                self.note(RUN_ROW, RunStatus.OK)
        except Exception as exc:  # no source's: each of those was recorded where it was found
            self.stopped = f"stopped: {place(exc)}"
            self.note(RUN_ROW, RunStatus.FAILED, self.stopped, Unclassed.ERROR)
        return await self._say()

    async def _work(self) -> None:
        if self.is_sending:
            await self._ask_the_hub(self.source_repo.ensure)
        stored = [s for s in Buffer(self.url).sources() if self._in_scope(s)]
        # what an earlier run stored and did not finish: all of it together
        self.waiting = {s: (0, 0) for s in stored if await self.finish(s)}
        await self.flush(is_forced=True)
        await self.facets()
        if not self.options.is_offline:
            sources = list(self.options.sources) or catalogue_sources(self.catalog)
            await self.passes([s for s in sources if not self.catalogue.raw_entry(s).get("not_filled")])
        if self.is_sending:
            await self.drain()

    async def _say(self) -> int:
        """The summary, and the exit code."""
        found = await self.states()
        errata, is_wanted = await errata_lines(self.store)
        broken = catalogue_lines(self.catalogue)
        hosts = resting_lines(self.catalogue, self.work, found, self.now())
        for line in (*summary(found), *broken, *history_lines(self.store), *errata, *hosts):
            self.log(line)
        if self.options.is_unpublished:
            self.log(UNPUBLISHED)
        if why := self.stopped or self.broken:
            self.log(f"the run could not work: {why}")
            return 2
        return 1 if broken or is_wanted or any(s.needs_person for s in found) else 0

    async def states(self) -> list[State]:
        published = None
        if self.is_sending and self.broken is None:
            try:
                published = await asyncio.to_thread(public_paths, self.source_repo, self.facets_repo, self.catalog)
            except Exception as exc:  # the rest is still true without it
                self.log(f"the published datasets could not be read ({type(exc).__name__})")
        sources = list(self.options.sources) or all_sources(self.catalog)
        return await states(self.store, self.raw, self.catalog, sources, published, self.now())


async def cycle(
    url: str,
    work: Path,
    catalog: Path,
    source_repo: Publisher,
    facets_repo: Publisher,
    options: Options,
    *,
    http: Callable[[Backoff], HttpClient],
    staging: ObjectStore,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    log: Log = lambda _: None,
) -> int:
    """One run over the local store at `url`; the caller holds the store (`fill.only_run`). Returns the exit
    code: 0 when nothing needs a person, 1 when something does, 2 when the run itself could not work."""
    work.mkdir(parents=True, exist_ok=True)
    one = _Cycle(
        url,
        work,
        catalog,
        source_repo,
        facets_repo,
        options,
        http=http,
        staging=staging,
        now=now,
        sleep=sleep,
        log=log,
    )
    one.root.mkdir(parents=True, exist_ok=True)  # its disk is asked how much is free
    return await one.go()


async def plan(
    url: str, work: Path, catalog: Path, sources: Sequence[str], *, now: datetime | None = None
) -> list[str]:
    """What a run would do, one line a source. It reads the run history and the store; no request, no write."""
    store = FsFiles(url)
    raw = StoreRaw(store, work / FETCH)
    catalogue = Catalogue(catalog)
    rows = history(store_root(store))
    at = now or datetime.now(UTC)
    wanted = list(sources) or all_sources(catalog)
    found_states = await states(store, raw, catalog, wanted, None, at)
    out: list[str] = []

    async def ahead(state: State) -> str:
        """What a fetch of the source would begin with, or how much it has left to get."""
        if state.state not in (SourceState.DUE, SourceState.STORED) or not catalogue.raw_entry(state.source):
            return ""
        none: Any = NoNetwork()
        collection = listed(catalogue, state.source)
        if collection is not None and await waiting_on(store, raw, collection) is None:
            reader = collection_of(catalogue.source(state.source).entry.spec, none, none, store)
            if reader is None:
                return ""
            pick = await selection(store, reader, {})
            found = await land_collection(reader, raw, PLAIN, select=pick, dry_run=True)
            return f"  files left={found.todo} declared_bytes={found.todo_bytes}"
        if state.state != SourceState.DUE:
            return ""
        return "  watermark first" if last_fetch(rows, state.source) else "  whole fetch"

    for state in found_states:
        try:
            more = await ahead(state)
        except Exception as exc:  # its own: the other sources are still said
            more = f"  what it would fetch cannot be read ({type(exc).__name__})"
        out.append(state.line + more)
    return [summary(found_states)[0], *out]


def rehearse(
    url: str,
    catalog: Path,
    trial: Rehearsal,
    sources: Sequence[str] = (),
    *,
    accept: frozenset[str] = frozenset(),
    log: Log = lambda _: None,
) -> bool:
    """Publish what is in the store into the rehearsal's folders and read it back. Nothing is fetched, decoded or
    built, and nothing in the store changes. Whether all of it was as it should be."""
    store = FsFiles(url)
    catalogue = Catalogue(catalog)
    buffer = Buffer(url)

    held = asyncio.run(column_held(store, catalogue, [s for s in buffer.sources() if s not in accept]))
    wanted = [s for s in sources or buffer.sources() if s not in held]
    infos = load_source_infos(catalog)
    repo = trial.publisher(SOURCE_REPO)
    is_ok = True
    if wanted:
        sent = publish(url, catalog, repo, wanted, infos=infos, buffer_bytes=None, log=log)
        for source, why in sorted(sent.failed.items()):
            log(f"failed: {source}: {why}")
        is_ok = not sent.failed
        published = published_paths(repo)
        checked = bad = 0
        for source in wanted:
            if not any(p.startswith(snapshot_prefix(source)) for p in published):
                continue  # a sample, or a source that failed and said so
            checked += 1
            if not verify(url, catalog, repo, source).is_ok:
                bad += 1
                log(f"failed to read back: {source}")
        log(f"read back: sources={checked} bad={bad} held={len(held)}")
        is_ok = is_ok and not bad
    root = Path(cast("str", store.local_path("")))
    if (root / facet_prefix(STATEMENT.output("statement").name)).is_dir():
        facets = trial.publisher(FACETS_REPO)
        try:
            publish_facets(
                root,
                catalog,
                facets,
                infos=infos,
                accept_gone=SITE_ROW in accept,
                held=held,
                log=log,
                published=published_paths(repo),
            )
            _, counts = verify_facets(facets)
            log(f"read back facets: every file is as listed; rows={counts}")
        except RefusedError as exc:
            log(f"refused: {exc}")
            is_ok = False
    return is_ok
