"""One run of `ask`: measure, take answers in, work out what is open, hand it to the provider."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from minetl.contracts import tables_prefix
from minetl.contracts.paths import table_resource
from minetl.engine.app import Engine, Step
from minetl.runner.catalogue import Catalogue
from minetl.store.files import Files
from minetl.unify.calls import Call, CallBook
from minetl.unify.columns import Column, read_columns
from minetl.unify.gaps import Gap
from minetl.unify.names import CallState, Enforced, Look, ProviderName, QuestionKind
from minetl.unify.opening import About, Opening
from minetl.unify.parts import Question
from minetl.unify.profile import PROFILE, profile_step
from minetl.unify.providers.port import Provider, RefusedQuestionError, StopAskingError
from minetl.unify.relations import RELATIONS, listed_keys, relations_step
from minetl.unify.settings import Cap, Settings
from minetl.unify.spending import CapError, Spending
from minetl.unify.vocabulary import Vocabulary

Log = Callable[[str], None]
ASKING = "asking"  # the folder in the store's root that holds the lock of `ask`
SPEND_LIMIT = (
    "the caps count what this machine asked, from any store, and no other machine or use of the key: set a spend limit"
    " in the Anthropic Console before the first paid run"
)


async def _stored(files: Files, source: str) -> dict[str, list[Path]]:
    """The files of each stored table of a source."""
    tables: dict[str, list[Path]] = {}
    for path in sorted(await files.list(tables_prefix(source))):
        local = files.local_path(path)
        if local is None:
            raise ValueError("a profile is made of a store on this machine")
        tables.setdefault(table_resource(path), []).append(Path(local))
    return tables


async def listed(files: Files, catalogue: Catalogue, sources: Sequence[str], columns: Sequence[Column]) -> list[Column]:
    """The columns, each with the listed key spaces that hold its values, among those of the `sources`."""
    spaces = {k.name: k.source for k in catalogue.key_spaces}
    found = listed_keys({source: await _stored(files, source) for source in sources}, spaces)
    return [replace(c, listed=tuple(found.get((c.source, c.table, c.name), ()))) for c in columns]


async def _steps(files: Files, catalogue: Catalogue, source: str, settings: Settings) -> list[Step]:
    tables = await _stored(files, source)
    if not tables:
        return []
    licence = catalogue.source(source).licence
    return [
        relations_step(source, tables, licence),
        *(
            profile_step(source, table, part, paths, settings, licence)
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
    disputed: int = 0  # properties and columns that the looks at a `change` question place differently
    differing: int = 0  # tables whose looks differ on their facts
    claiming: int = 0  # texts of ours that a look found a claim in
    understood: int = 0  # columns whose settled meaning has a property
    columns: int = 0  # that are asked about
    stopped: str | None = None
    spent: Decimal = Decimal(0)  # by this machine, from any store: at most
    spent_this_month: Decimal = Decimal(0)


def _call(question: Question, provider: Provider, settings: Settings, book: CallBook, now: datetime) -> Call:
    route = settings.route_for(question.kind, question.look)
    endpoint = settings.endpoints[route.endpoint]
    enforced = None
    if endpoint.provider != ProviderName.SESSION:
        enforced = endpoint.provider == ProviderName.ANTHROPIC or endpoint.answers == Enforced.SCHEMA
    before = [c for c in book.calls if c.key == question.key]
    room = route.max_tokens
    if room is not None and any(c.state == CallState.CUT_SHORT for c in before):
        room = min(room * 2, 64_000)
    return Call(
        # unlike any other store's: the ledger of the machine knows a call by its id alone
        id=f"{question.kind}-{question.key[:16]}-{uuid4().hex[:16]}",
        key=question.key,
        kind=question.kind,
        version=question.version,
        look=question.look,
        covers=question.covers,
        shown=question.shown,
        provider=provider.name,
        endpoint=route.endpoint,
        host=endpoint.host,
        extra=endpoint.extra or None,
        enforced=enforced,
        model=route.model,
        effort=route.effort,
        max_tokens=room,
        revision=route.revision,
        sha256=route.sha256,
        asked_at=now,
    )


class _Keeper:
    """Writes down what calls come to: a paid one in the ledger of the machine too, before it is sent."""

    def __init__(self, book: CallBook, spending: Spending | None, done: Asked) -> None:
        self.book, self._spending, self._done = book, spending, done
        self._refused: list[Call] = []
        # the endpoints from which anything but a refusal has come back, or is being waited for
        self._heard: set[str | None] = set()

    def ask(self, call: Call, cap: Cap) -> None:
        """Write a call down, or raise when it could pass a cap. One that can cost nothing takes none."""
        if self._spending is not None and call.cost_usd:
            self._spending.promise(self.book, call, cap)
        self.book.write([call])
        self._done.sent[(call.kind, call.look)] += 1

    def room(self, cap: Cap) -> None:
        if self._spending is not None:
            self._spending.room(cap)

    def take(self, call: Call) -> None:
        """Write what came of a call. The book is first: a run killed between the two counts too much, not less."""
        before = self.book.cost(call)
        self.book.write([call])
        if self._spending is not None:
            self._spending.settle(self.book, call, before)
        self._done.taken += call.state == CallState.ANSWERED
        self._done.refused += call.state not in (CallState.ANSWERED, CallState.ASKED)
        if call.state == CallState.REFUSED:
            self._refused.append(call)
        else:
            self._heard.add(call.endpoint)

    def _was_answered_as(self, call: Call) -> bool:
        """Whether a question of its kind and look was ever answered with its model and effort: then those are not at
        fault, and the refusal is of the question."""
        return any(
            c.state == CallState.ANSWERED
            and c.endpoint in (call.endpoint, None)  # none: a line from before endpoints had names
            and (c.kind, c.look, c.effort) == (call.kind, call.look, call.effort)
            and (c.model or "").startswith(call.model or "")
            for c in self.book.calls
        )

    def excuse(self) -> None:
        """When an endpoint refused every question since the last time, the fault is taken to be in what all of them
        share, such as a setting: the run stops, and no call of theirs is a try."""
        shared = [c for c in self._refused if c.endpoint not in self._heard and not self._was_answered_as(c)]
        if shared:
            self.book.write([c.model_copy(update={"state": CallState.BROKEN}) for c in shared])  # free: no try
            self._done.stopped = self._done.stopped or (
                f"every question was refused: {shared[0].reason}. No try is counted; put right what refuses them"
            )
        self._refused, self._heard = [], set()


def _waiting(book: CallBook, settings: Settings, providers: Mapping[str, Provider]) -> dict[str, list[Call]]:
    found: dict[str, list[Call]] = {}
    for call in book.calls:
        if call.state == CallState.ASKED and (at := settings.endpoint_of(call)) is not None and at in providers:
            found.setdefault(at, []).append(call)
    return found


def _collect(settings: Settings, providers: Mapping[str, Provider], keeper: _Keeper, log: Log) -> None:
    for name, waiting in _waiting(keeper.book, settings, providers).items():
        for call in providers[name].collect(waiting, log):
            keeper.take(call)


def _send(
    questions: Sequence[Question],
    providers: Mapping[str, Provider],
    settings: Settings,
    keeper: _Keeper,
    done: Asked,
) -> None:
    """Price, check against the caps, write down, send: in this order for every call, each by its route's provider."""
    together: dict[str, list[Call]] = {}

    def go(name: str, calls: Sequence[Call]) -> None:
        for call in providers[name].send(calls):
            keeper.take(call)

    try:
        for question in questions:
            name = settings.route_for(question.kind, question.look).endpoint
            provider = providers[name]
            call = _call(question, provider, settings, keeper.book, datetime.now(UTC))
            if provider.is_paid:
                keeper.room(settings.cap)
            try:
                call = call.model_copy(update={"cost_usd": provider.most(call)})
            except ValueError as exc:
                done.stopped = f"{question.kind}: a question is too large: {exc}"
                continue
            except RefusedQuestionError as exc:
                keeper.take(call.ended(CallState.REFUSED, reason=str(exc)))
                continue
            keeper.ask(call, settings.cap)
            if provider.goes_together(call):
                together.setdefault(name, []).append(call)
            else:
                go(name, [call])
    except (CapError, StopAskingError) as exc:
        done.stopped = str(exc)
    for name, calls in together.items():  # on record already: each is handed over
        try:
            go(name, calls)
        except StopAskingError as exc:
            done.stopped = str(exc)


def ask(
    columns: Sequence[Column],
    described: Mapping[str, About],
    lists: Vocabulary,
    settings: Settings,
    providers: Mapping[str, Provider],
    book: CallBook,
    log: Log,
    *,
    is_dry: bool = False,
    gaps: Sequence[Gap] = (),
) -> Asked:
    """Take in what is answered, then ask what is open. With `is_dry` nothing is asked, taken in or written.

    `providers` has one for each endpoint of the settings, by its name. `gaps` are those of the built layer."""
    done = Asked()

    def opening() -> Opening:
        return Opening(columns, described, lists, settings, book.calls, gaps)

    needed = settings.needed(book.calls)
    used = {name: provider for name, provider in providers.items() if name in needed}
    is_paid = any(provider.is_paid for provider in used.values())
    if not is_dry:
        if book.mend():
            log(f"{book.path}: the last line was cut short: it is dropped")
        try:
            for provider in used.values():
                provider.ready()
            with Spending.held(settings.cap, book) if is_paid else nullcontext() as spending:
                if spending is not None and spending.was_cut:
                    log(f"{spending.path}: the last line was cut short: it is dropped")
                keeper = _Keeper(book, spending, done)
                _collect(settings, used, keeper, log)
                keeper.excuse()
                _send(opening().questions(), used, settings, keeper, done)
                keeper.excuse()
        except (CapError, StopAskingError) as exc:
            done.stopped = str(exc)
    left = opening()
    done.open.update((q.kind, q.look) for q in left.questions())
    done.waiting = sum(map(len, _waiting(book, settings, used).values()))
    done.resting, done.disputed = len(left.record.resting), left.disputed
    done.differing, done.claiming = left.differing, left.claiming
    done.columns, done.understood = len(left.columns), sum(bool(left.meant(c)) for c in left.columns)
    if is_paid:
        spending = Spending(settings.cap)
        done.spent, done.spent_this_month = spending.spent(), spending.spent(datetime.now(UTC))
    return done


def lines(done: Asked, settings: Settings) -> list[str]:
    """What a run says of itself: counts, never a row."""

    def said(counts: Counter[tuple[QuestionKind, Look]]) -> str:
        shown = [f"{kind}/{look}={counts[kind, look]}" for kind in QuestionKind for look in Look if counts[kind, look]]
        return " ".join(shown) or "none"

    routes = [
        " ".join(filter(None, (f"route {kind}/{look}:", route.endpoint, route.model)))
        for kind, look, route in settings.routes()
    ]
    out = [
        *routes,
        f"taken={done.taken} refused={done.refused}",
        f"asked: {said(done.sent)}",
        f"open: {sum(done.open.values())} not asked ({said(done.open)}), {done.waiting} waiting for an answer",
        f"columns: {done.columns} to ask about, {done.understood} with a property",
    ]
    if any(settings.endpoints[r.endpoint].provider == ProviderName.ANTHROPIC for _, _, r in settings.routes()):
        out.append(SPEND_LIMIT)
    if done.resting:
        out.append(f"resting after {settings.tries} tries: {done.resting} columns or properties")
    if done.disputed:
        out.append(f"disputed: {done.disputed} properties or columns that the looks place differently; none is used")
    if done.differing:
        out.append(
            f"{done.differing} tables whose looks differ on their facts; none is used until its evidence changes"
        )
    if done.claiming:
        out.append(f"{done.claiming} texts of ours found to claim access or safety; what rests on one is not used")
    if done.spent:
        month = done.spent_this_month
        out.append(f"spent at most: {done.spent:.4f} USD of {settings.cap.once_usd}, {month:.4f} this month")
    return [*out, f"stopped: {done.stopped}"] if done.stopped else out
