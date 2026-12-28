"""One run of `ask`: measure, take answers in, work out what is open, hand it to the provider."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from minetl.connectors.drive import AUX
from minetl.contracts import tables_prefix
from minetl.contracts.paths import table_resource
from minetl.engine.app import Engine, Step
from minetl.landing.raw import StoreRaw
from minetl.runner.catalogue import Catalogue
from minetl.store.files import Files
from minetl.unify.calls import Call, CallBook, CapError
from minetl.unify.columns import Column, read_columns
from minetl.unify.names import CallState, Look, ProviderName, QuestionKind
from minetl.unify.opening import About, Opening
from minetl.unify.parts import Question
from minetl.unify.profile import PROFILE, Stated, profile_step, stated_columns
from minetl.unify.providers.port import Provider, StopAskingError
from minetl.unify.relations import RELATIONS, relations_step
from minetl.unify.settings import Settings
from minetl.unify.vocabulary import Vocabulary

Log = Callable[[str], None]
ASKING = "asking"  # the folder in the store's root that holds the lock of `ask`
SPEND_LIMIT = (
    "the caps count what this store's calls.jsonl holds, and no other store or use of the key: set a spend limit in the"
    " Anthropic Console before the first paid run"
)


async def _descriptions(files: Files, source: str) -> list[Mapping[str, Stated]]:
    """What the source's stored answers say of its columns."""
    raw = StoreRaw(files)
    units = (await raw.units(source, complete=False)).values()
    found = [stated_columns(await raw.open(source, u)) for u in units if u.part == AUX]
    return [f for f in found if f]


async def _steps(files: Files, catalogue: Catalogue, source: str, settings: Settings) -> list[Step]:
    tables: dict[str, list[Path]] = {}
    for path in sorted(await files.list(tables_prefix(source))):
        local = files.local_path(path)
        if local is None:
            raise ValueError("a profile is made of a store on this machine")
        tables.setdefault(table_resource(path), []).append(Path(local))
    if not tables:
        return []
    said = await _descriptions(files, source)
    licence = catalogue.source(source).licence
    return [
        relations_step(source, tables, licence),
        *(
            profile_step(source, table, part, paths, said, settings, licence)
            for part, (table, paths) in enumerate(sorted(tables.items()))
        ),
    ]


@dataclass
class Measured:
    columns: list[Column]
    made: int
    failed: dict[str, str]  # a table, or a source's relations -> why


async def measure(
    files: Files, catalogue: Catalogue, sources: Sequence[str], settings: Settings, work: Path, log: Log
) -> dict[str, tuple[list[Step], Engine]]:
    """By source, the steps that profile its stored tables and compare their columns, and the engine that remembers
    them. Each source has its own: an engine forgets what it is not asked for."""
    out: dict[str, tuple[list[Step], Engine]] = {}
    for source in sources:
        if steps := await _steps(files, catalogue, source, settings):
            out[source] = steps, Engine(work / "unify" / source, PROFILE.id)
    tables = sum(s.producer.id == PROFILE.id for steps, _ in out.values() for s in steps)
    log(f"tables={tables} sources={len(out)}")
    return out


def profiles(measured: Mapping[str, tuple[Sequence[Step], Engine]], log: Log) -> Measured:
    """Run the steps, one table in memory at a time. Not to be called from inside an event loop. A source whose columns
    could not be compared gives none: its repeats would be asked about."""
    out = Measured([], 0, {})
    for steps, engine in measured.values():
        counts = engine.update(steps, log=log, one_at_a_time=True)
        if counts.error is not None:
            raise counts.error
        out.made += counts.total_calls
        out.failed |= {f"{p} {source}#{part}": type(e).__name__ for (p, source, part), e in counts.failed.items()}
        done = [s for s in steps if (s.producer.id, s.partition, s.part) not in counts.failed]
        written = {
            producer: [p for s in done if s.producer.id == producer for _, p in s.staged_files(engine.files)]
            for producer in (PROFILE.id, RELATIONS.id)
        }
        if written[RELATIONS.id]:
            out.columns += read_columns(written[PROFILE.id], written[RELATIONS.id])
    return out


def about(catalogue: Catalogue, sources: Sequence[str]) -> dict[str, About]:
    out: dict[str, About] = {}
    for source in sources:
        entry = catalogue.raw_entry(source)
        said = [entry.get(k) for k in ("title", "publisher", "country", "language")]
        title, publisher, country, language = (None if s is None else str(s) for s in said)
        out[source] = About(title or source, publisher, country or "", language)
    return out


@dataclass
class Asked:
    """What a run did and what is left, in counts."""

    taken: int = 0
    refused: int = 0  # replies that were paid for and could not be used
    sent: Counter[tuple[QuestionKind, Look]] = field(default_factory=lambda: Counter[tuple[QuestionKind, Look]]())
    open: Counter[tuple[QuestionKind, Look]] = field(default_factory=lambda: Counter[tuple[QuestionKind, Look]]())
    waiting: int = 0
    resting: int = 0
    understood: int = 0  # columns whose settled meaning has a property
    columns: int = 0  # that are asked about
    stopped: str | None = None


def _call(question: Question, provider: Provider, settings: Settings, book: CallBook, now: datetime) -> Call:
    model = settings.model_for(question.kind, question.look)
    before = [c for c in book.calls if c.key == question.key]
    room = model.max_tokens
    if any(c.state == CallState.CUT_SHORT for c in before):
        room = min(room * 2, 64_000)
    return Call(
        id=f"{question.kind}-{question.key[:16]}-{len(before) + 1}",
        key=question.key,
        kind=question.kind,
        version=question.version,
        look=question.look,
        covers=question.covers,
        shown=question.shown,
        provider=provider.name,
        model=model.model if provider.is_paid else None,
        effort=model.effort if provider.is_paid else None,
        max_tokens=room if provider.is_paid else None,
        asked_at=now,
    )


def _collect(provider: Provider, book: CallBook, done: Asked, log: Log) -> None:
    waiting = [c for c in book.calls if c.state == CallState.ASKED and c.provider == provider.name]
    for call in provider.collect(waiting, log) if waiting else ():
        book.write([call])
        done.taken += call.state == CallState.ANSWERED
        done.refused += call.state != CallState.ANSWERED


def _send(questions: Sequence[Question], provider: Provider, settings: Settings, book: CallBook, done: Asked) -> None:
    """Price, check against the caps, write down, send: in this order for every call."""
    together: list[Call] = []

    def go(calls: Sequence[Call]) -> None:
        for call in provider.send(calls):
            book.write([call])
            done.taken += call.state == CallState.ANSWERED
            done.refused += call.state not in (CallState.ANSWERED, CallState.ASKED)

    try:
        for question in questions:
            now = datetime.now(UTC)
            call = _call(question, provider, settings, book, now)
            try:
                most = provider.most(call)
            except ValueError as exc:
                done.stopped = f"{question.kind}: a question is too large: {exc}"
                continue
            book.refuse_beyond(settings.cap, most, now)
            call = call.model_copy(update={"cost_usd": most})
            book.write([call])
            done.sent[(call.kind, call.look)] += 1
            if provider.goes_together(call):
                together.append(call)
            else:
                go([call])
    except (CapError, StopAskingError) as exc:
        done.stopped = str(exc)
    try:
        if together:
            go(together)
    except StopAskingError as exc:
        done.stopped = str(exc)


def ask(
    columns: Sequence[Column],
    described: Mapping[str, About],
    lists: Vocabulary,
    settings: Settings,
    provider: Provider,
    book: CallBook,
    log: Log,
    *,
    is_dry: bool = False,
) -> Asked:
    """Take in what is answered, then ask what is open. With `is_dry` nothing is asked, taken in or written."""
    done = Asked()

    def opening() -> Opening:
        return Opening(columns, described, lists, settings, book.calls)

    if not is_dry:
        try:
            provider.ready()
            _collect(provider, book, done, log)
            _send(opening().questions(), provider, settings, book, done)
        except StopAskingError as exc:
            done.stopped = str(exc)
    left = opening()
    done.open.update((q.kind, q.look) for q in left.questions())
    done.waiting = sum(c.state == CallState.ASKED and c.provider == provider.name for c in book.calls)
    done.resting = len(left.record.resting)
    done.columns, done.understood = len(left.columns), sum(bool(left.meant(c)) for c in left.columns)
    return done


def lines(done: Asked, settings: Settings, book: CallBook) -> list[str]:
    """What a run says of itself: counts, never a row."""

    def said(counts: Counter[tuple[QuestionKind, Look]]) -> str:
        shown = [f"{kind}/{look}={counts[kind, look]}" for kind in QuestionKind for look in Look if counts[kind, look]]
        return " ".join(shown) or "none"

    out = [
        f"provider={settings.provider} taken={done.taken} refused={done.refused}",
        f"asked: {said(done.sent)}",
        f"open: {sum(done.open.values())} not asked ({said(done.open)}), {done.waiting} waiting for an answer",
        f"columns: {done.columns} to ask about, {done.understood} with a property",
    ]
    if settings.provider == ProviderName.ANTHROPIC:
        out.append(SPEND_LIMIT)
    if done.resting:
        out.append(f"resting after {settings.tries} tries: {done.resting} columns or properties")
    if total := book.spent():
        month = book.spent(datetime.now(UTC))
        out.append(f"spent at most: {total:.4f} USD of {settings.cap.once_usd}, {month:.4f} this month")
    return [*out, f"stopped: {done.stopped}"] if done.stopped else out
