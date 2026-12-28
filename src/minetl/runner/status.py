"""`status`: every source in exactly one state, with its reason and, where a person is needed, the command.

Nothing here is written down to make it true: the state is read from the run history (in the store's root), the store
and the catalogue. The
first state that matches is the source's: `not filled`, `no reader`, `held`, `failing`, `waiting`, `due`, `live`,
`stored`. The facets stage has one line of its own, `site`, shown only when it is held or failing; so has a Hub that
was away or refused the credential, `publish`, while sources wait for it, and a run that ended before its work, `run`.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from minetl.connectors import registry
from minetl.connectors.arcgis_table import GEOMETRY_ERROR, GEOMETRY_WKB
from minetl.connectors.ports import period_of
from minetl.contracts import snapshot_path, table_resource, tables_prefix
from minetl.contracts.records import RunRow
from minetl.contracts.states import AttemptStage, RowKind, RunStatus, SourceState, Unclassed
from minetl.contracts.types import ErrorClass
from minetl.landing.connector import adapter_of
from minetl.landing.licence import restricts
from minetl.landing.ports import Raw
from minetl.landing.quarantine import quarantined_count, why_unreadable
from minetl.runner.catalogue import Catalogue, is_on_demand, is_withdrawn, waits_for
from minetl.runner.derived.history import HELD
from minetl.runner.errata import ErrataError, check, count_line, stored_list, why_undecoded
from minetl.runner.fill import (
    CAPPED,
    OVER_SCRATCH,
    UNFILLED,
    UNREAD,
    Asking,
    is_filled,
    last_licences,
    listed,
    next_try,
    pace,
    waiting_on,
)
from minetl.runner.probe import host_of, resting
from minetl.runner.run import NoNetwork
from minetl.runner.runlog import history, read_history, store_root
from minetl.runner.withdraw import files_of
from minetl.store.files import Files
from minetl.store.tables import open_parts

SITE_ROW = "site"  # the facets stage in the run history, and what `--accept` names to take lost site ids
PUBLISH_ROW = "publish"  # what a run could not send because of the Hub or the credential, in one row
RUN_ROW = "run"  # a run that ended before its work was done, and where
OUR_ROWS = (SITE_ROW, PUBLISH_ROW, RUN_ROW)  # in the run history, and no source
STATES = tuple(SourceState)
LONG = timedelta(days=1)  # a publisher that has failed this long needs a person
FIRST_SAID = timedelta(days=30)  # how long a first licence text that may forbid something is worth a line
MANY = 3  # failed attempts in a row that are worth a line
CUT_FOR = timedelta(days=7)  # a table that the time cap has cut for this long does not come by itself
DAMAGED_FILES = "damaged and not decoded"  # in the row of a collection some of whose stored files are


@dataclass(frozen=True)
class State:
    source: str
    state: SourceState
    reason: str = ""
    command: str = ""
    needs_person: bool = False
    is_listed: bool = False  # worth a line of its own in the summary
    # what is published in place of `reason`, where that names tries, times to come or what a run wrote down
    public: str | None = None

    @property
    def public_reason(self) -> str | None:
        """The reason as `catalog_source` carries it: our own words, the same from one attempt to the next."""
        return (self.reason if self.public is None else self.public) or None

    @property
    def line(self) -> str:
        return "  ".join(p for p in (f"{self.state:<10}", self.source, self.reason, self.command) if p)


def counted_of(count: int, what: str) -> str:
    return f"{count} {what}{'' if count == 1 else 's'}"


def trailing(rows: Sequence[RunRow]) -> list[RunRow]:
    """The unbroken run of failed rows at the end, oldest first."""
    n = len(rows)
    while n and rows[n - 1].status in UNFILLED:
        n -= 1
    return list(rows[n:])


def _trouble(
    source: str, runs: Sequence[RunRow], checks: Sequence[RunRow], asking: Asking, now: datetime
) -> State | None:
    """Held or failing, from the latest fetch row and the latest row of a later stage (`kind="check"`)."""
    latest = [rows[-1] for rows in (runs, checks) if rows]
    if any(r.status == RunStatus.HELD for r in latest):
        why = "; ".join(r.message or "" for r in latest if r.status == RunStatus.HELD)  # all that accepting releases
        return State(
            source, SourceState.HELD, why, f"run --accept {source}", needs_person=True, is_listed=True, public=HELD
        )
    for rows, is_check in ((runs, False), (checks, True)):
        if not rows or rows[-1].status != RunStatus.FAILED or rows[-1].message == CAPPED:
            continue
        failed = trailing(rows)
        since = datetime.fromisoformat(failed[0].started_at)
        when = None if is_check else next_try(rows, asking)
        is_long = now - since >= LONG
        message = rows[-1].message or ""
        is_over = OVER_SCRATCH in message  # no later run gets further
        said = rows[-1].error_class
        public = f"{said if said in set(ErrorClass) else Unclassed.ERROR} since {since:%Y-%m-%d}"
        reason = f"{rows[-1].error_class or Unclassed.ERROR} since {since:%Y-%m-%d} ({len(failed)} tries)"
        if is_check or is_over:
            reason += f": {message}"
        reason += f"  next try {when:%Y-%m-%dT%H:%MZ}" if when and when > now else "  next try: the next run"
        # a later stage failing for any other reason than the network is ours to fix, so it is said at once
        needs = is_long or is_over or (is_check and rows[-1].error_class != ErrorClass.TRANSIENT)
        # `check` asks the publisher, so it helps only with what could not be read
        command = f"check {source}" if message.startswith(f"{AttemptStage.DECODE}:") and source != SITE_ROW else ""
        command = f"run --accept {source}" if DAMAGED_FILES in message else command  # asked again at once
        is_listed = needs or len(failed) >= MANY
        return State(
            source, SourceState.FAILING, reason, command, needs_person=needs, is_listed=is_listed, public=public
        )
    return None


async def _undecoded(catalogue: Catalogue, raw: Raw, source: str, runs: Sequence[RunRow]) -> str:
    """Why the newest body of a source whose rows are ours (`row_schema`) cannot be decoded: no later run mends that.
    Found by reading the stored body again, since a run row keeps no more than the class of the failure."""
    failed = bool(runs) and runs[-1].status == RunStatus.FAILED
    if not failed or not (runs[-1].message or "").startswith(f"{AttemptStage.DECODE}:"):
        return ""
    entry = catalogue.source(source).entry
    snapshot = await raw.snapshot(source)
    if snapshot is None or not quarantined_count(snapshot):
        return ""
    none: Any = NoNetwork()
    why = await why_unreadable(adapter_of(entry.spec, none, none, row_schema=entry.row_schema), raw, snapshot)
    return why_undecoded(why) if why else ""


async def _state(
    catalogue: Catalogue,
    store: Files,
    raw: Raw,
    source: str,
    runs: Sequence[RunRow],
    checks: Sequence[RunRow],
    published: Collection[str] | None,
    now: datetime,
) -> State:
    entry: dict[str, Any] = catalogue.raw_entry(source)
    if word := entry.get("not_filled"):
        left = files_of(source, published or ()) if is_withdrawn(entry) else ()
        if not left:
            return State(source, SourceState.NOT_FILLED, str(word))
        reason = f"withdrawal not finished: {counted_of(len(left), 'public file')} left"
        command = f"withdraw {source} --reason … --confirm"
        return State(source, SourceState.NOT_FILLED, reason, command, True, True, public=str(word))
    if is_on_demand(entry):
        return State(source, SourceState.ON_DEMAND, "read when asked for: not stored or published")
    if why := waits_for(entry):
        return State(source, SourceState.WAITING, f"waiting: {why}")
    if not is_filled(catalogue, source, str(entry.get("kind"))):
        return State(source, SourceState.NO_READER, f"kind {entry.get('kind')}")
    asking = pace(catalogue, source, runs)
    if trouble := _trouble(source, runs, checks, asking, now):
        is_ours = trouble.state == SourceState.FAILING and bool(entry.get("row_schema"))
        if is_ours and (why := await _undecoded(catalogue, raw, source, runs)):
            return replace(trouble, reason=f"{why}; {trouble.reason}", needs_person=True, is_listed=True)
        return trouble
    collection = listed(catalogue, source)
    if collection and (on := await waiting_on(store, raw, collection)):
        return State(source, SourceState.WAITING, f"waiting on {on}")
    when = next_try(runs, asking)
    snapshot = await raw.snapshot(source)
    if not runs and snapshot is not None:  # a lost or unmoved history: said, so it is not fetched again unawares
        then = "goes on with it" if collection else "fetches what its work folder does not hold"
        reason = f"stored {snapshot.fetched_at[:10]}, no fetch recorded: the next run {then}"
        return State(source, SourceState.DUE, reason, is_listed=True)
    if not runs or when is None or when <= now:
        return State(source, SourceState.DUE, "never fetched" if not runs else "")
    if snapshot is None:
        return State(source, SourceState.STORED, "nothing to fetch yet")
    if entry.get("redistribute") is False:
        return State(source, SourceState.STORED, "the publisher's terms keep it here")
    if published is None:
        return State(source, SourceState.STORED, "publication not checked")
    if snapshot_path(source, snapshot.snapshot_id) in published:
        return State(source, SourceState.LIVE)
    return State(source, SourceState.DUE, "not published yet")


def _with_failed_files(found: State, runs: Sequence[RunRow]) -> State:
    """The state of a collection whose last slice got some of its files and not others says so too."""
    last = runs[-1] if runs else None
    if last is None or last.status in UNFILLED or not last.error_class or not last.failed_units:
        return found
    said = f"{len(set(last.failed_units))} of the files asked for failed ({last.error_class})"
    reason = f"{found.reason}; {said}" if found.reason else said
    return replace(found, reason=reason, is_listed=True, public=found.public_reason or "")


def _with_cuts(found: State, catalogue: Catalogue, runs: Sequence[RunRow], now: datetime) -> State:
    """The state of a source of tables that ends at the time cap again and again says so: what is asked of it changes
    while it is read, or it is too slow, and no later run gets further."""
    if not runs or runs[-1].message != CAPPED or listed(catalogue, found.source) is not None:
        return found
    turns = [r for r in trailing(runs) if r.message == CAPPED]
    since = datetime.fromisoformat(turns[0].started_at)
    if now - since < CUT_FOR:
        return found
    said = f"stopped at the time cap {counted_of(len(turns), 'time')} since {since:%Y-%m-%d} with no whole fetch"
    reason = f"{found.reason}; {said}" if found.reason else said
    return replace(found, reason=reason, needs_person=True, is_listed=True, public=found.public_reason or "")


def _with_first_licence(found: State, runs: Sequence[RunRow], now: datetime) -> State:
    """The state of a source whose publisher began to state a licence that seems to forbid something says so for a
    month: nothing was there to compare it with, so it holds nothing."""
    first = next((r for r in runs if (r.watermark or {}).get("licences")), None)
    if first is None or now - datetime.fromisoformat(first.started_at) > FIRST_SAID:
        return found
    texts = last_licences([first], found.source)
    if texts != last_licences(runs, found.source) or not (text := restricts(texts)):
        return found
    said = f"the publisher's first licence text may forbid something: {text}"
    reason = f"{found.reason}; {said}" if found.reason else said
    return replace(found, reason=reason, is_listed=True, public=found.public_reason or "")


async def _with_gaps(found: State, catalogue: Catalogue, store: Files) -> State:
    """The state of a source whose server gives some rows without a geometry says how many, by the stored tables."""
    entry = catalogue.raw_entry(found.source)
    option = registry.traits(str(entry.get("kind"))).gaps_option
    if not option or not (entry.get("options") or {}).get(option):
        return found
    tables = {table_resource(p) for p in await store.list(tables_prefix(found.source)) if p.endswith(".parquet")}
    rows = without = 0
    for table in tables:
        for part in await open_parts(store, found.source, table):
            if GEOMETRY_WKB in (names := part.schema_arrow.names):
                rows += part.metadata.num_rows
                without += part.read(columns=[GEOMETRY_WKB])[GEOMETRY_WKB].null_count
                if GEOMETRY_ERROR in names:  # a geometry came, and has no WKB
                    without -= part.metadata.num_rows - part.read(columns=[GEOMETRY_ERROR])[GEOMETRY_ERROR].null_count
    if not without:
        return found
    said = f"the publisher gives no geometry for {without} of the {rows} rows stored"

    def also(reason: str | None) -> str:
        return f"{reason}; {said}" if reason else said

    return replace(found, reason=also(found.reason), is_listed=True, public=also(found.public_reason))


async def states(
    store: Files,
    raw: Raw,
    catalog_dir: Path,
    sources: Sequence[str],
    published: Collection[str] | None,
    now: datetime,
) -> list[State]:
    """`published` is the paths the source dataset holds, with the facet files while a source is withdrawn, or None
    when it was not asked."""
    catalogue = Catalogue(catalog_dir)
    runs: dict[str, list[RunRow]] = {}
    checks: dict[str, list[RunRow]] = {}
    for row in history(store_root(store)):
        (runs if row.kind == RowKind.RUN else checks).setdefault(row.source, []).append(row)

    async def one(source: str) -> State:
        mine = runs.get(source, [])
        try:
            found = await _state(catalogue, store, raw, source, mine, checks.get(source, []), published, now)
            found = _with_cuts(await _with_gaps(found, catalogue, store), catalogue, mine, now)
        except Exception as exc:  # its own: every other source still has its state
            reason = f"{UNREAD} ({type(exc).__name__})"
            return State(source, SourceState.FAILING, reason, needs_person=True, is_listed=True, public=UNREAD)
        return _with_first_licence(_with_failed_files(found, mine), mine, now)

    out = [await one(source) for source in sources]
    if site := _trouble(SITE_ROW, [], checks.get(SITE_ROW, []), Asking(period_of("weekly")), now):
        out.append(site)
    if waiting := trailing(checks.get(PUBLISH_ROW, [])):
        is_long = now - datetime.fromisoformat(waiting[0].started_at) >= LONG
        is_long = is_long or waiting[-1].error_class == ErrorClass.REFUSED  # no later run mends the credential
        message = f"{waiting[-1].message}"
        command = "run" if is_long else ""
        out.append(State(PUBLISH_ROW, SourceState.WAITING, message, command, needs_person=is_long, is_listed=True))
    if stopped := trailing(checks.get(RUN_ROW, [])):
        when = datetime.fromisoformat(stopped[-1].started_at)
        reason = f"the run of {when:%Y-%m-%dT%H:%MZ} {stopped[-1].message}"
        out.append(State(RUN_ROW, SourceState.FAILING, reason, "run", needs_person=True, is_listed=True))
    return out


def summary(found: Sequence[State], *, is_all: bool = False) -> list[str]:
    """Counts by state, then a line for each source that is worth one (all of them with `is_all`)."""
    counts = Counter(s.state for s in found if s.source not in OUR_ROWS)
    head = "   ".join(f"{name} {counts[name]}" for name in STATES if counts[name])
    return [head or "no sources", *(s.line for s in found if is_all or s.is_listed)]


def history_lines(store: Files) -> list[str]:
    """How many lines of the run history were left out, when any were."""
    bad = read_history(store_root(store))[1]
    return [f"run history: left out {counted_of(bad, 'line')} that cannot be read"] if bad else []


def catalogue_lines(catalogue: Catalogue) -> list[str]:
    """A line for each country file that cannot be read."""
    left = "its sources, their cards and the shared tables stay as they are until it is mended"
    return [f"{why}: {left}" for why in catalogue.unreadable.values()]


def resting_lines(catalogue: Catalogue, work: Path, found: Sequence[State], now: datetime) -> list[str]:
    """A line for each host that is being left alone and that sources wait for."""
    waiting = Counter[str]()
    for state in found:
        is_asked = state.state in (SourceState.DUE, SourceState.FAILING) and state.source not in OUR_ROWS
        if is_asked and not catalogue.is_unreadable(state.source):
            waiting[host_of(str(catalogue.raw_entry(state.source).get("url") or ""))] += 1
    return [
        f"{host} is left alone until {until:%Y-%m-%dT%H:%MZ}: {counted_of(waiting[host], 'source')} "
        f"{'waits' if waiting[host] == 1 else 'wait'} for it"
        for host, until in resting(work, now).items()
        if waiting[host]
    ]


async def errata_lines(store: Files) -> tuple[list[str], bool]:
    """The stored errata counted by state, a line for each that a person has to look at, and whether there is one.
    Nothing is said while no list is stored."""
    try:
        errata = await stored_list(store)
    except ErrataError as exc:
        return [f"errata: the list is refused: {line}" for line in str(exc).splitlines()], True
    if errata is None:
        return [], False
    found = await check(errata, store)
    wanted = [o.line for o in found if o.needs_person]
    return [f"errata: {count_line(found)}", *wanted], bool(wanted)
