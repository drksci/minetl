"""The rebuild's commands, beside the frozen `minetl` CLI until the cutover: `python -m minetl.runner <command>`.

    run [source...]            fetch what is due, decode, build the facets, publish both datasets, say what needs a
                               person; exits when nothing is left that it can do; safe to run at any time
    run --dry-run              what a run would do; no request, no write
    run --offline              no fetch and no publish: decode and build from what is landed
    run --no-publish           fetch, store and decode, no more; no token; the next `run` builds and publishes
    run --accept <source>      release the hold on a source (`site`: publish though many site ids are gone)
    run --rehearse [--keep]    publish the store into a temporary folder, read it back, remove it; no token, no Hub
    status [source...]         counts by state and a line for what needs a person (--all: every source)
    check <source>             one cheap pass that says whether the source still works (--record: keep it as a pin)
    discover <url>             list a server's layers, draft entries for the mining ones and check each
    add <url> --licence <id>   draft one source's entry and mapping under the work folder and check it
    land <source> --units N    fetch N pages into the store as a sample, never published; or N files of a collection,
                               which the next run publishes with the rest
    errata [--file <csv>]      what would become of each erratum of the list in use, or of a local copy; writes nothing
    errata draft <source> <table> <key column> <key> <column>   a row for that cell, its guard filled in
    verify [source]            read a published source, or without one the facets, back anonymously and check it
    unify [--only <source>...] map the stored tables of the sources that have a mapping, as `statement`, after trying
                               what the answers on record propose (`change` rows);
                               decodes a table again first where an older version decoded it; publishes nothing
    ask [source...]            what the columns mean: takes in the answers there are, asks what is open, says what is
                               left (--dry-run: counts only); who answers is set in `catalog/unify.yaml`
    withdraw <source> --reason "..."   what taking the source down would remove; with --confirm, delete it from both
                               datasets, after its entry says that no run is to publish it again
    probe <url>                one request to an address by hand; a host that keeps failing is left alone for a day
    probe --compare <source|url>...  is it blocked, or down, or our client? one request from ours and one from Chrome

The run history and the lock are in the store's root, so `status` and `run` need `--store` (or `MINETL_STORE`) and
nothing else: the work folder holds only what a run can make again.

Every command prints counts, never rows. `run` exits 0 when nothing needs a person, 1 when something does and 2 when
it could not work.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import pyarrow.parquet as pq
import typer
import yaml

from minetl.connectors import registry
from minetl.connectors.ports import Backoff, ConnectorSpec, HttpClient
from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.errors import ContractError
from minetl.contracts.states import BuildStage
from minetl.contracts.types import ErrorClass
from minetl.core.errors import ChangedShapeError, MinetlError
from minetl.core.http import FetchConfig
from minetl.engine.fetch import driver
from minetl.landing import pins
from minetl.landing.check import check as check_source
from minetl.landing.check import classify, unbuilt
from minetl.landing.collection import collection_of
from minetl.landing.connector import adapter_of
from minetl.landing.land import land as land_source
from minetl.landing.land import land_collection
from minetl.landing.raw import FETCH, SOURCE_REPO, StoreRaw
from minetl.landing.transport import Recording
from minetl.publish.stores import LocalObjectStore
from minetl.runner.add import add as add_url
from minetl.runner.catalogue import Catalogue, is_on_demand
from minetl.runner.cycle import Options, all_sources, cycle, plan, public_paths, rehearse
from minetl.runner.discover import StoppingClient, check_draft
from minetl.runner.discover import discover as discover_url
from minetl.runner.errata import ErrataError, count_line, draft, read_list, stored_list
from minetl.runner.errata import check as check_errata
from minetl.runner.fill import counted, is_working, only_run
from minetl.runner.hub import HubPublisher
from minetl.runner.probe import CONTROL, TIMEOUT_S, HostRestingError, chrome, note_check, refuse_resting
from minetl.runner.probe import compare as compare_urls
from minetl.runner.probe import probe as probe_url
from minetl.runner.publish import Check, verify
from minetl.runner.publish_facets import FACETS_REPO, verify_facets
from minetl.runner.rehearse import RehearsalFullError, rehearsal
from minetl.runner.run import run as build
from minetl.runner.runlog import store_root
from minetl.runner.status import SITE_ROW, errata_lines, history_lines, states, summary
from minetl.runner.withdraw import NotMarkedError, marked, withdraw
from minetl.services.browser import SessionBrowser
from minetl.services.hf import client
from minetl.services.http import BrowserSession, Client, Pace
from minetl.store.files import FsFiles
from minetl.unify import ask as unify_ask
from minetl.unify import loop as unify_loop
from minetl.unify import steps as unify_steps
from minetl.unify import things as unify_things
from minetl.unify.answers import share_lines, shares
from minetl.unify.calls import CallBook
from minetl.unify.opening import Opening
from minetl.unify.providers import providers_of
from minetl.unify.score import Judge
from minetl.unify.settings import Settings
from minetl.unify.vocabulary import present

# A traceback that printed local variables could print the Hub token.
app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_show_locals=False)
Store = Annotated[str, typer.Option(help="the store's root URL", envvar="MINETL_STORE")]
Catalog = Annotated[Path, typer.Option(help="the catalogue folder", envvar="MINETL_CATALOG")]
DEFAULT_STORE = f"file://{Path.cwd() / 'out' / 'store'}"
DEFAULT_WORK = Path("out/work")
Work = Annotated[Path, typer.Option(help="scratch: staging files, received pages, engine state")]


def _session() -> SessionBrowser:
    """The browser step of one command: nothing starts until a plain request is refused, and all of it ends with the
    command."""
    return SessionBrowser(Path(__file__).resolve().parents[3] / "scripts" / "browser_session.mjs")


def _client(catalog: Path, backoff: Backoff, session: BrowserSession | None = None, pace: Pace | None = None) -> Client:
    """The one client, under `fetch.yaml`'s rules: each host's headers, pause and runtime (`MINETL_RUNTIME`).

    `probe` gives it no `session`: its first arm is the plain request alone."""
    config = FetchConfig.model_validate(yaml.safe_load((catalog / "minetl" / "fetch.yaml").read_text()))
    pinned = {host: str(catalog / "certs" / name) for host, name in config.host_ca.items()}
    config = config.model_copy(update={"host_ca": pinned})
    return Client(
        config=config,
        session=session,
        pace=pace,
        runtime=os.environ.get("MINETL_RUNTIME"),
        **backoff.client_arguments(),
    )


def _root(store: str) -> Path:
    try:
        return store_root(FsFiles(store))
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None


def _staging() -> LocalObjectStore:
    return LocalObjectStore(Path(os.environ.get("MINETL_STAGING", "out/staged")))


def _leave_alone(source: str, url: str, work: Path) -> None:
    """Exit without a request while `url`'s host is being left alone."""
    try:
        refuse_resting(url, work, datetime.now(UTC))
    except HostRestingError as exc:
        typer.echo(f"{source}: {exc}", err=True)
        raise typer.Exit(1) from None


def _heard(url: str, work: Path, error_class: str | None, http: HttpClient) -> None:
    """Record how asking `url`'s host went. A verdict of `invalid` that sent no request says nothing of the host."""
    if error_class != ErrorClass.INVALID or counted(http)[0]:
        note_check(url, work, error_class)


@app.command()
def check(
    source: str,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    record: Annotated[Path | None, typer.Option(help="write the answers of a check that is ok as a pin here")] = None,
    work: Work = DEFAULT_WORK,
) -> None:
    """Read one record of a source, to say whether the source still works.

    A paged source is asked for one page more, so a short one is read to its end."""
    http: Recording | None = None
    spec: ConnectorSpec | None = None
    try:
        plan = Catalogue(catalog).source(source)
        _leave_alone(source, plan.entry.url, work)
        spec = plan.entry.spec if record is None else pins.pin_spec(plan.entry.spec)
        with _session() as session:
            http = Recording(_client(catalog, plan.entry.backoff, session), keep=record is not None)
            adapter = collection_of(spec, http, _staging(), FsFiles(store), limit=pins.LIMIT)
            adapter = adapter or adapter_of(
                spec, http, _staging(), limit=pins.LIMIT, to_end=True, row_schema=plan.entry.row_schema
            )
            expect = (plan.entry.native_id,) if plan.entry.native_id else ()
            result = asyncio.run(check_source(adapter, expect_columns=expect))
        _heard(plan.entry.url, work, result.error_class, http)
    except ChangedShapeError as exc:  # raised only for the entry's own text: `check_source` raises nothing
        result = unbuilt(exc)
    verdict = "ok" if result.is_ok else result.error_class
    detail = f" [{result.detail}]" if result.detail else ""
    typer.echo(f"{source}: {verdict} rows={result.row_count} {result.reason}{detail}")
    if record is not None and result.is_ok and spec and http and http.answers is not None:
        try:
            size = asyncio.run(pins.write(record, spec, http.answers, _staging()))
        except pins.PinError as exc:
            typer.echo(f"{source}: no pin, {exc}")
            raise typer.Exit(1) from None
        typer.echo(f"{source}: pin answers={len(http.answers)} bytes={size}")
    raise typer.Exit(0 if result.is_ok else 1)


@app.command()
def land(
    source: str,
    units: Annotated[int, typer.Option(help="read this many pages or files; a whole fetch is `run <source>`")],
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path | None, typer.Option(help="scratch: keeps received pages, so a stop resumes")] = None,
) -> None:
    """Fetch a given number of pages of a source into the store, as a sample that is never published.

    Files of a collection are landed as `run` lands them, those it holds left out, and the next run publishes them."""
    if is_on_demand(Catalogue(catalog).raw_entry(source)):
        typer.echo(f"{source}: storage is never: nothing of it is stored", err=True)
        raise typer.Exit(1)
    entry = Catalogue(catalog).source(source).entry
    _leave_alone(source, entry.url, work or DEFAULT_WORK)
    with only_run(_root(store)) as is_ours:
        if not is_ours:
            typer.echo("another run is working; nothing done")
            return
        default = registry.options_model(entry.kind).model_fields.get("page_size")
        per_page = int(entry.options.get("page_size") or getattr(default, "default", None) or 1)
        files = FsFiles(store)
        raw = StoreRaw(files, work / FETCH if work else None)
        error_class: str | None = None
        with _session() as session:
            http = _client(catalog, entry.backoff, session)
            try:
                if collection := collection_of(entry.spec, http, _staging(), files, limit=units):
                    done = asyncio.run(land_collection(collection, raw, driver(raw)))
                    error_class = next(iter(done.errors), None)
                    said = f"listed={done.listed} held={done.held} fetched={done.fetched} errors={done.errors}"
                    said += f" bytes={done.byte_count}"
                else:
                    adapter = adapter_of(entry.spec, http, _staging(), limit=units * per_page)
                    snapshot = asyncio.run(land_source(adapter, raw, driver(raw), is_complete=False))
                    size = sum(u.byte_count for u in snapshot.units)
                    said = f"snapshot={snapshot.snapshot_id} units={len(snapshot.units)} bytes={size}"
            except Exception as exc:
                _heard(entry.url, work or DEFAULT_WORK, classify(exc), http)
                raise
            _heard(entry.url, work or DEFAULT_WORK, error_class, http)
    typer.echo(f"{source}: {said}")
    raise typer.Exit(1 if error_class else 0)


@app.command()
def run(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Work = DEFAULT_WORK,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="say what would be done; no request, no write")] = False,
    offline: Annotated[bool, typer.Option("--offline", help="no fetch and no publish")] = False,
    no_publish: Annotated[
        bool, typer.Option("--no-publish", help="fetch, store and decode; the next run builds and publishes")
    ] = False,
    accept: Annotated[list[str] | None, typer.Option(help="a source, or `site`, whose hold is released")] = None,
    rehearsed: Annotated[
        bool, typer.Option("--rehearse", help="publish into a temporary folder and remove it")
    ] = False,
    keep: Annotated[bool, typer.Option("--keep", help="leave the folder of a rehearsal")] = False,
) -> None:
    """Fetch what is due, build the facets, publish both datasets and say what needs a person."""
    if keep and not rehearsed:
        raise typer.BadParameter("--keep is for --rehearse")
    if no_publish and (offline or rehearsed or dry_run):
        raise typer.BadParameter("--no-publish is for a run that fetches")
    if unknown := {*(sources or ()), *(accept or ())} - {SITE_ROW, *all_sources(catalog)}:
        raise typer.BadParameter(f"not in the catalogue: {', '.join(sorted(unknown))}")
    root = _root(store)
    if dry_run:
        if rehearsed:
            raise typer.BadParameter("--dry-run writes nothing, so there is nothing to rehearse")
        for line in asyncio.run(plan(store, work, catalog, sources or ())):
            typer.echo(line)
        return
    token = os.environ.get("HF_TOKEN")
    if not token and not offline and not rehearsed and not no_publish:
        typer.echo("HF_TOKEN is not set", err=True)
        raise typer.Exit(2)
    with only_run(root) as is_ours:
        if not is_ours:
            typer.echo("another run is working; nothing done")
            return
        if rehearsed:
            _rehearse(store, catalog, sources or [], frozenset(accept or ()), keep=keep)
            return
        options = Options(
            tuple(sources or ()), is_offline=offline, is_unpublished=no_publish, accept=frozenset(accept or ())
        )
        try:
            pace = Pace()  # one for every client of this run, so a host's pause holds from one source to the next
            with _session() as session:
                code = asyncio.run(
                    cycle(
                        store,
                        work,
                        catalog,
                        _hub(SOURCE_REPO, token),
                        _hub(FACETS_REPO, token),
                        options,
                        http=lambda backoff: _client(catalog, backoff, session, pace),
                        staging=_staging(),
                        log=typer.echo,
                    )
                )
        except Exception as exc:  # not one source's failure: the run itself
            typer.echo(f"the run could not work: {type(exc).__name__}", err=True)
            raise typer.Exit(2) from None
    raise typer.Exit(code)


def _rehearse(store: str, catalog: Path, sources: list[str], accept: frozenset[str], *, keep: bool) -> None:
    try:
        with rehearsal(is_kept=keep) as trial:
            is_ok = rehearse(store, catalog, trial, sources, accept=accept, log=typer.echo)
            typer.echo(f"rehearsal {'passed' if is_ok else 'failed'}" + (f": kept {trial.folder}" if keep else ""))
    except RehearsalFullError as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(1) from None
    if not is_ok:
        raise typer.Exit(1)


@app.command()
def ask(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Work = DEFAULT_WORK,
    pack: Annotated[Path, typer.Option(help="the folder of questions and answers of a `session` endpoint")] = Path(
        "out/pack"
    ),
    dry_run: Annotated[bool, typer.Option("--dry-run", help="count what is open; ask and take in nothing")] = False,
) -> None:
    """Ask what the stored columns mean, and take in the answers that have come.

    Without a source it asks about every stored one. Answers are kept in the store's root and are not asked again. Who
    answers each kind of question is a route in `catalog/unify.yaml`."""
    known = all_sources(catalog)
    if unknown := set(sources or ()) - set(known):
        raise typer.BadParameter(f"not in the catalogue: {', '.join(sorted(unknown))}")
    settings, entries, root = Settings.load(catalog), Catalogue(catalog), _root(store)
    # two locks: the store is held while it is read, and not while a provider takes its time to answer
    with nullcontext(True) if dry_run else only_run(root / unify_ask.ASKING) as is_alone:
        with nullcontext(is_alone) if dry_run or not is_alone else only_run(root) as is_ours:
            if not is_ours:
                typer.echo("another run is working; nothing done")
                return
            files, wanted = FsFiles(store), sources or list(known)
            steps = asyncio.run(unify_ask.measure(files, entries, wanted, settings, work, typer.echo))
            measured = unify_ask.profiles(steps, typer.echo)
            measured.columns = asyncio.run(unify_ask.listed(files, entries, sorted(steps), measured.columns))
        typer.echo(f"profiles made={measured.made} columns={len(measured.columns)} failed={len(measured.failed)}")
        for table, why in measured.failed.items():
            typer.echo(f"  {table}: {why}", err=True)
        book = CallBook(root)
        about = unify_ask.about(entries, sorted(steps))
        lists = replace(present(catalog), key_spaces=tuple(s.name for s in entries.key_spaces))
        done = unify_ask.ask(
            measured.columns,
            about,
            lists,
            settings,
            providers_of(settings, catalog, pack, CallBook(root).calls),
            book,
            typer.echo,
            is_dry=dry_run,
            gaps=unify_loop.asked_gaps(root),
        )
    for line in unify_ask.lines(done, settings):
        typer.echo(line)
    opening = Opening(measured.columns, about, lists, settings, CallBook(root).calls)
    if lists.ontology is not None:  # nothing is printed but where a person has mapped one of the sources
        tables = asyncio.run(unify_loop.stored_tables(files, entries, sorted(steps)))
        if all(SOURCE_ROW_HASH in pq.read_schema(path).names for t in tables for path in t.files):
            for line in share_lines(shares(opening, Judge(catalog, tables, lists.ontology))):
                typer.echo(line)
        else:  # an older decode: `unify` decodes such a table again
            typer.echo("drafts not scored: a stored table has no row hashes")
    raise typer.Exit(1 if done.stopped or measured.failed else 0)


SPILL = "spill-unify"  # DuckDB's folder of `unify`, on the store's disk


def _reason(error: Exception) -> str:
    """What may be said of a failure: our own words and the name of a missing program or file; else its class alone,
    as another message may quote a publisher's values."""
    name = type(error).__name__
    if isinstance(error, MinetlError | ContractError):
        return f"{name}: {error}"
    if isinstance(error, OSError) and error.filename:
        return f"{name}: {error.strerror} `{error.filename}`"
    return name


async def _decode(files: FsFiles, catalog: Path, sources: list[str], work: Path) -> dict[str, str]:
    """Decode again what an older version decoded, from the stored originals: by source, why one could not be."""
    raw, undecoded = StoreRaw(files, work / FETCH), dict[str, str]()

    def say(line: str) -> None:
        if "steps=0 " not in line:
            typer.echo(line)

    for source in sources:  # one at a time: one that cannot be decoded does not stop the others
        try:
            report = await build(files, raw, work, catalog, [source], stages=(BuildStage.TABLES,), log=say)
        except Exception as exc:
            undecoded[source] = f"not decoded: {_reason(exc)}"
            continue
        if report.failure is not None:
            undecoded[source] = f"not decoded: {_reason(report.failure)}"
    return undecoded


async def _layer(
    files: FsFiles, catalog: Path, sources: list[str], work: Path, spill: Path, undecoded: dict[str, str]
) -> tuple[unify_steps.Mapped, unify_things.LayerRun]:
    """Map, resolve into things and write the run's row."""
    started = datetime.now(UTC)
    done = await unify_steps.map_sources(files, catalog, sources, work, spill, typer.echo)
    of = {name: undecoded.get(name.partition("/")[0]) for name in done.failed}
    done.failed = undecoded | {name: f"{why}; {of[name]}" if of[name] else why for name, why in done.failed.items()}
    things = await unify_things.resolve_things(files, catalog, work, spill, typer.echo)
    ended = datetime.now(UTC)
    run = f"urn:minetl:run:run/{started:%Y-%m-%dt%H%M%Sz}"
    row = unify_things.run_row(work, run, started.isoformat(), ended.isoformat(), done, things)
    return done, row


@app.command()
def unify(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    only: Annotated[list[str] | None, typer.Option("--only", help="these sources; a comma parts them")] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Work = DEFAULT_WORK,
) -> None:
    """Map the stored tables of the sources that have a mapping, and resolve all of them into things.

    Before it maps, it tries the applied changes again, and those that the answers on record propose, and keeps them as
    `change` rows in `catalog/unify/changes.parquet`. It asks nobody anything.

    It writes `statement`, `link`, `member`, `cell`, the kinds' tables and `check`. Nothing is published.

    Without a source it maps all of them. A table is mapped again only when something that its rows depend on has
    changed. Exits 1 when a source or a table could not be done."""
    named = [name for given in (*(only or ()), *(sources or ())) for name in given.split(",") if name]
    root = _root(store)
    if unknown := set(named) - set(unify_loop.loop_sources(catalog, root)):
        raise typer.BadParameter(f"no mapping folder, and no answer on record: {', '.join(sorted(unknown))}")
    with only_run(root) as is_ours:
        if not is_ours:
            typer.echo("another run is working; nothing done")
            return
        spill = root / SPILL
        shutil.rmtree(spill, ignore_errors=True)  # what a killed run left
        files, wanted = FsFiles(store), list(dict.fromkeys(named)) or unify_loop.loop_sources(catalog, root)
        try:
            undecoded = asyncio.run(_decode(files, catalog, wanted, work))
            try:
                looped = unify_loop.apart(store, catalog, wanted, root, work, spill, typer.echo)
            except ContractError:
                raise
            except Exception as exc:  # the run's own fault: no memory, no time, no disk
                typer.echo(f"the loop stopped, and no row is changed: {_reason(exc)}", err=True)
                raise typer.Exit(1) from None
            layer = set(unify_steps.layer_sources(catalog, unify_steps.changes_of(catalog)))
            mapped = [s for s in wanted if s in layer]
            done, row = asyncio.run(_layer(files, catalog, mapped, work, spill, undecoded))
        except ContractError as exc:  # another run's rows, or a column that cannot be profiled
            typer.echo(str(exc), err=True)
            raise typer.Exit(1) from None
        finally:
            shutil.rmtree(spill, ignore_errors=True)
    for source, rows in done.written.items():
        said = f"rows={rows}" if rows else "removed, it says nothing"
        typer.echo(f"{unify_steps.statement_path(source)}: {said}")
    typer.echo(f"{done.tables} tables mapped, {row.areas_chosen} areas chosen")
    for line in unify_loop.lines(looped) if looped else []:
        typer.echo(line)
    for name, why in row.failed.items():
        typer.echo(f"  {name}: {why}" + ("; last rows kept" if name in done.kept else ""), err=True)
    raise typer.Exit(1 if row.failed else 0)


@app.command()
def probe(
    targets: Annotated[list[str], typer.Argument(help="an address; with --compare, addresses or source ids")],
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path, typer.Option(help="scratch: remembers which hosts are being left alone")] = DEFAULT_WORK,
    show: Annotated[int, typer.Option(help="how many bytes of the answer to print")] = 400,
    compare: Annotated[bool, typer.Option("--compare", help="ask with our client and with Chrome")] = False,
    control: Annotated[str, typer.Option(help="the address that must answer both")] = CONTROL,
) -> None:
    """Ask one address for its answer, or compare our client with a browser to see what blocks a source."""
    try:
        if compare:
            entries = Catalogue(catalog)
            urls = [t if "://" in t else entries.source(t).entry.url for t in targets]
            http = _client(catalog, Backoff(timeout_s=TIMEOUT_S))
            for c in compare_urls(urls, http, chrome(Path("scripts/browser_look.mjs")), work, control=control):
                typer.echo(f"{c.verdict}: {c.url} (the control site passed)")  # or `compare` would have raised
                for arm, look in (("client", c.client), ("chrome", c.browser)):
                    seen = " ".join(str(v) for v in (look.status, look.content_type, look.server, look.detail) if v)
                    typer.echo(f"  {arm}: {look.kind} {seen}"[:300])
            return
        if len(targets) != 1:
            raise typer.BadParameter("one address at a time, or --compare")
        reply = probe_url(targets[0], _client(catalog, Backoff()), work)
    except (HostRestingError, MinetlError, ValueError) as exc:
        typer.echo(f"{type(exc).__name__}: {exc}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"{reply.status} {reply.headers.get('content-type', '-')} {len(reply.body)} bytes")
    typer.echo(reply.body[:show].decode("utf-8", "replace"))


@app.command(name="discover")
def discover_command(
    url: Annotated[str, typer.Argument(help="an ArcGIS REST root, folder or service, a WFS, or an OGC API")],
    catalog: Catalog = Path("catalog"),
    work: Work = DEFAULT_WORK,
    prefix: Annotated[str | None, typer.Option(help="drafted ids start with this, e.g. us_co_drms")] = None,
    out: Annotated[Path | None, typer.Option(help="where the draft entries go")] = None,
    every: Annotated[bool, typer.Option("--all", help="draft every layer, whatever it is called")] = False,
) -> None:
    """List a server's layers and draft a checked catalogue entry for each mining one."""
    with _session() as session:
        # one client for the walk and the checks: a host that refuses or fails once is not asked again by either
        http = StoppingClient(_client(catalog, Backoff(timeout_s=TIMEOUT_S), session))

        def check_one(trial: Path, source: str) -> tuple[bool, str]:
            checked = check_draft(trial, source, http, _staging(), work)
            return checked.result.is_ok, checked.line

        for line in discover_url(url, http, work, catalog, check_one, prefix=prefix, out=out, every=every):
            typer.echo(line)


@app.command(name="add")
def add_command(
    url: Annotated[str, typer.Argument(help="a layer, server, CKAN dataset page or data file")],
    licence: Annotated[str, typer.Option(help="the licence as you know it; `not stated` if none")],
    layer: Annotated[str | None, typer.Option(help="which layer of a server: its name or number")] = None,
    prefix: Annotated[str | None, typer.Option(help="the drafted id starts with this, e.g. us_co_drms")] = None,
    catalog: Catalog = Path("catalog"),
    work: Work = DEFAULT_WORK,
) -> None:
    """Draft and check the catalogue entry and mapping of one new source from its address."""
    with _session() as session:
        http = _client(catalog, Backoff(timeout_s=TIMEOUT_S), session)
        lines, code = add_url(url, licence, http, work, catalog, _staging(), layer=layer, prefix=prefix)
    for line in lines:
        typer.echo(line)
    raise typer.Exit(code)


@app.command(name="status")
def status_command(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    every: Annotated[bool, typer.Option("--all", help="a line for every source")] = False,
    offline: Annotated[bool, typer.Option("--offline", help="do not ask the dataset what it holds")] = False,
) -> None:
    """Count the sources by state and list the ones that need a person."""
    root = _root(store)
    if is_working(root):
        typer.echo("a run is working")
    files = FsFiles(store)
    published = None
    if not offline:
        try:
            published = public_paths(_hub(SOURCE_REPO, None), _hub(FACETS_REPO, None), catalog)
        except Exception as exc:  # the rest is still true without it
            typer.echo(f"the published datasets could not be read ({type(exc).__name__})", err=True)
    found = asyncio.run(
        states(
            files,
            StoreRaw(files, root),  # it reads snapshots, and a body that no reader takes; nothing is written
            catalog,
            sources or all_sources(catalog),
            published,
            datetime.now(UTC),
        )
    )
    lines, is_wanted = asyncio.run(errata_lines(files))
    for line in (*summary(found, is_all=every or bool(sources)), *history_lines(files), *lines):
        typer.echo(line)
    raise typer.Exit(1 if is_wanted or any(s.needs_person for s in found) else 0)


errata_app = typer.Typer(invoke_without_command=True, no_args_is_help=False)
app.add_typer(errata_app, name="errata")


@errata_app.callback()
def errata_command(
    context: typer.Context,
    file: Annotated[Path | None, typer.Option(help="a local copy of the list", exists=True, dir_okay=False)] = None,
    store: Store = DEFAULT_STORE,
) -> None:
    """Say what would become of each erratum, and how many records its key finds. Writes nothing.

    Exits 1 when one is neither applied nor recorded."""
    if context.invoked_subcommand:
        return
    files = FsFiles(store)
    try:
        errata = asyncio.run(stored_list(files)) if file is None else read_list(file.read_bytes())
    except ErrataError as exc:
        typer.echo(f"the list is refused:\n{exc}", err=True)
        raise typer.Exit(1) from None
    if errata is None:
        typer.echo("no list of errata is stored", err=True)
        raise typer.Exit(1)
    outcomes = asyncio.run(check_errata(errata, files))
    for outcome in outcomes:
        typer.echo(outcome.line)
    typer.echo(count_line(outcomes))
    raise typer.Exit(1 if any(o.needs_person for o in outcomes) else 0)


@errata_app.command(name="draft")
def draft_command(
    source: str,
    table: str,
    key_column: str,
    key: str,
    column: str,
    reason: Annotated[str, typer.Option(help="what is wrong, in your own words: it is published")],
    author: Annotated[str, typer.Option(help="who says so: it is published")],
    value: Annotated[str | None, typer.Option(help="the right value, where the evidence gives one")] = None,
    store: Store = DEFAULT_STORE,
) -> None:
    """Print a list of one erratum on one cell, with the publisher's value of today as its guard: a `replace` with
    `--value`, else a `note`. For a list that has rows, leave out the header, the first line."""
    today = datetime.now(UTC).date()
    try:
        row = asyncio.run(draft(FsFiles(store), source, table, key_column, key, column, reason, author, today, value))
    except ErrataError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    typer.echo(row, nl=False)


def _hub(repo_id: str, token: str | None) -> HubPublisher:
    return HubPublisher(client(token), repo_id)


def _found(found: Check) -> str:
    return (
        f"snapshot={'ok' if found.snapshot_ok else 'bad'} bodies ok={found.bodies_ok} "
        f"bad={found.bodies_bad} missing={found.bodies_missing} tables ok={found.tables_ok} "
        f"differ={found.tables_differ} missing={found.tables_missing}"
        + (f" held for licence: {found.held}" if found.held else "")
    )


@app.command(name="verify")
def verify_command(
    source: Annotated[str | None, typer.Argument()] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
) -> None:
    """Read a published source, or without one the facets, back with no token and check it."""
    if source is None:
        commit, rows = verify_facets(_hub(FACETS_REPO, None))
        typer.echo(f"commit {commit}: every file is as listed; rows={rows}")
        return
    if source in Catalogue(catalog).withdrawn:
        typer.echo(f"{source}: withdrawn")
        return
    found = verify(store, catalog, _hub(SOURCE_REPO, None), source)
    typer.echo(f"{source}: {_found(found)}")
    raise typer.Exit(0 if found.is_ok else 1)


@app.command(name="withdraw")
def withdraw_command(
    source: str,
    reason: Annotated[str, typer.Option(help="why, in your own words: it is published, as the commit message")],
    confirm: Annotated[bool, typer.Option("--confirm", help="remove it; without this nothing is done")] = False,
    catalog: Catalog = Path("catalog"),
) -> None:
    """Delete the files of one source from both public datasets. Without `--confirm`, only say what would go.

    Its catalogue entry has to say first that no run is to publish it again. No store is read or changed. The next
    `run` makes the tables of several sources without it. Earlier commits still hold what was public."""
    if not reason.strip():
        raise typer.BadParameter("a reason is needed: it is the commit message")
    token = os.environ.get("HF_TOKEN") if confirm else None
    if confirm and not token:
        typer.echo("HF_TOKEN is not set", err=True)
        raise typer.Exit(2)
    try:
        repos = _hub(SOURCE_REPO, token), _hub(FACETS_REPO, token)
        is_done = withdraw(*repos, marked(catalog, source), reason, is_confirmed=confirm, log=typer.echo)
    except NotMarkedError as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(1) from None
    except Exception as exc:  # a commit that got through stays: running it again does what is left
        typer.echo(f"it stopped before the end ({type(exc).__name__}): run it again", err=True)
        raise typer.Exit(2) from None
    if not confirm:
        typer.echo("nothing was done: --confirm removes it")
    elif not is_done:
        typer.echo("something of it is public again: run it again", err=True)
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
