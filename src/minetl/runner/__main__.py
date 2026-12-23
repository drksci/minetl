"""The rebuild's commands, beside the frozen `minetl` CLI until the cutover: `python -m minetl.runner <command>`.

    check <source>             one cheap pass that says whether the source still works
    fill [source...]           fetch every due source in a fair order and decode its tables; safe to run at any time
    status [source...]         one line a source from the run history
    land <source> [--units N]  fetch into the store (N pages or files only: a pin, never data that is published)
    run <source>...            bring tables, statements and sites up to date from what is landed
    publish [source...]        copy what is new in the local store to the public source dataset
    verify <source>            read a published source back anonymously and check its bytes
    publish-facets             publish the statements and sites in the local store to the facets dataset, in one commit
    publish[-facets] --rehearse [--keep]  the same into a temporary folder, read back and removed; no token, no Hub
    verify-facets              read the facets dataset back anonymously and check every file its manifest lists
    probe <url>                one request to an address by hand; a host that keeps failing is left alone for a day
    probe --compare <source|url>...  is it blocked, or down, or our client? one request from ours and one from Chrome
    reports [--limit N]        land a collection of report files as served and decode them

Every command prints counts, never rows.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer
import yaml

from minetl.connectors.registry import table_kinds
from minetl.contracts import snapshot_prefix
from minetl.core.errors import MinetlError
from minetl.core.http import FetchConfig
from minetl.landing.check import check as check_source
from minetl.landing.connector import adapter_of
from minetl.landing.land import land as land_source
from minetl.landing.raw import SOURCE_REPO, StoreRaw
from minetl.landing.transport import Backoff
from minetl.publish.stores import LocalObjectStore
from minetl.runner.catalogue import Catalogue
from minetl.runner.fill import PARALLEL, fill, status
from minetl.runner.hub import HubPublisher
from minetl.runner.probe import CONTROL, TIMEOUT_S, HostRestingError, chrome
from minetl.runner.probe import compare as compare_urls
from minetl.runner.probe import probe as probe_url
from minetl.runner.publish import BUFFER_BYTES, Buffer, Check, publish, verify
from minetl.runner.publish_facets import FACETS_REPO, RefusedError, publish_facets, verify_facets
from minetl.runner.rehearse import RehearsalFullError, rehearsal
from minetl.runner.reports import extract_reports
from minetl.runner.run import run as run_sources
from minetl.services.hf import client
from minetl.services.http import Client
from minetl.store.files import FsFiles
from minetl.store.ports import Publisher

# A traceback that printed local variables could print the Hub token.
app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_show_locals=False)
Store = Annotated[str, typer.Option(help="the store's root URL", envvar="MINETL_STORE")]
Catalog = Annotated[Path, typer.Option(help="the catalogue folder", envvar="MINETL_CATALOG")]
DEFAULT_STORE = f"file://{Path.cwd() / 'out' / 'store'}"
Rehearse = Annotated[bool, typer.Option("--rehearse", help="publish into a temporary folder, read it back, remove it")]
Keep = Annotated[bool, typer.Option("--keep", help="leave the folder of a rehearsal")]


def _client(catalog: Path, backoff: Backoff) -> Client:
    """The one client, under `fetch.yaml`'s rules: each host's headers, pause and runtime (`MINETL_RUNTIME`)."""
    config = FetchConfig.model_validate(yaml.safe_load((catalog / "minetl" / "fetch.yaml").read_text()))
    return Client(config=config, runtime=os.environ.get("MINETL_RUNTIME"), **backoff.client_arguments())


def _staging() -> LocalObjectStore:
    return LocalObjectStore(Path(os.environ.get("MINETL_STAGING", "out/staged")))


def _adapter(catalog: Path, store: str, source: str, limit: int | None, resume: Path | None = None):
    plan = Catalogue(catalog).source(source)
    http = _client(catalog, Backoff.of(plan.entry.options.get("backoff")))
    return plan, adapter_of(plan.entry.spec, http, _staging(), limit=limit, resume=resume)


@app.command()
def check(source: str, store: Store = DEFAULT_STORE, catalog: Catalog = Path("catalog")) -> None:
    plan, adapter = _adapter(catalog, store, source, limit=1)
    expect = (plan.entry.native_id,) if plan.entry.native_id else ()
    result = asyncio.run(check_source(adapter, expect_columns=expect))
    verdict = "ok" if result.is_ok else result.error_class
    detail = f" [{result.detail}]" if result.detail else ""
    typer.echo(f"{source}: {verdict} rows={result.row_count} {result.reason}{detail}")
    raise typer.Exit(0 if result.is_ok else 1)


@app.command()
def land(
    source: str,
    units: Annotated[int | None, typer.Option(help="read only this many pages or files")] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path | None, typer.Option(help="scratch: keeps received pages, so a stop resumes")] = None,
) -> None:
    plan, _ = _adapter(catalog, store, source, None)
    per_page = int(plan.entry.options.get("page_size") or 1)
    resume = work / "resume" / source if work else None
    _, adapter = _adapter(catalog, store, source, units * per_page if units else None, resume)
    raw = StoreRaw(FsFiles(store), work / "scratch" if work else None)
    snapshot = asyncio.run(land_source(adapter, raw, is_complete=units is None))
    size = sum(u.byte_count for u in snapshot.units)
    typer.echo(f"{source}: snapshot={snapshot.snapshot_id} units={len(snapshot.units)} bytes={size}")


@app.command()
def run(
    sources: list[str],
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path, typer.Option(help="scratch: staging files and engine state")] = Path("out/work"),
    pin: Annotated[bool, typer.Option(help="decode a sample landed with --units")] = False,
) -> None:
    files = FsFiles(store)
    report = asyncio.run(
        run_sources(files, StoreRaw(files), work, catalog, sources, pins=pin, staging=_staging(), log=typer.echo)
    )
    if report.error:
        typer.echo(report.error, err=True)
        raise typer.Exit(1)


@app.command()
def reports(
    source: str = "au_qld_gsq_report_files",
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path, typer.Option(help="scratch: downloads and the run history")] = Path("out/work"),
    near: Annotated[list[Path] | None, typer.Option(help="Parquet of known underground workings")] = None,
    within_km: Annotated[float | None, typer.Option(help="only reports this near to the `--near` sites")] = None,
    limit: Annotated[int | None, typer.Option(help="at most this many files")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="count the work and fetch nothing")] = False,
) -> None:
    plan = Catalogue(catalog).source(source)
    http = _client(catalog, Backoff.of(plan.entry.options.get("backoff")))
    result = asyncio.run(
        extract_reports(
            FsFiles(store),
            work,
            catalog,
            source,
            http,
            staging=_staging(),
            near=near or (),
            within_km=within_km,
            limit=limit,
            dry_run=dry_run,
            log=typer.echo,
        )
    )
    for line in result.lines():
        typer.echo(line)
    if not result.is_ok:
        raise typer.Exit(1)


def _table_sources(catalog: Path) -> list[str]:
    """Every catalogue entry whose kind fills as whole tables."""
    out: list[str] = []
    kinds = table_kinds()
    for path in sorted((catalog / "sources").glob("*.yaml")):
        try:
            data: Any = yaml.safe_load(path.read_text()) or {}
        except yaml.YAMLError:  # one country's file being wrong does not stop the others
            typer.echo(f"{path.name}: not valid YAML; its sources are left out", err=True)
            continue
        out += [str(k) for k, v in data.items() if isinstance(v, dict) and v.get("kind") in kinds]
    return out


@app.command(name="fill")
def fill_command(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path, typer.Option(help="scratch: staging files, resume pages, run history")] = Path("out/work"),
    accept_drop: Annotated[list[str] | None, typer.Option(help="a source whose large drop in size is real")] = None,
    parallel: Annotated[int, typer.Option(min=1, help="publishers asked at once")] = PARALLEL,
) -> None:
    files = FsFiles(store)
    raw = StoreRaw(files, work / "scratch")
    run_id = f"urn:minetl:run:fill/{datetime.now(UTC).strftime('%Y-%m-%dt%H%M%Sz')}"
    rows = asyncio.run(
        fill(
            files,
            raw,
            work,
            catalog,
            sources or _table_sources(catalog),
            http=lambda backoff: _client(catalog, backoff),
            staging=_staging(),
            run_id=run_id,
            accept_drop=accept_drop or (),
            log=typer.echo,
            parallel=parallel,
        )
    )
    if rows is None:
        return
    failed, held = (sum(1 for r in rows if r.status == s) for s in ("failed", "held"))
    typer.echo(f"attempted={len(rows)} failed={failed} held={held}")


@app.command()
def probe(
    targets: Annotated[list[str], typer.Argument(help="an address; with --compare, addresses or source ids")],
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path, typer.Option()] = Path("out/work"),
    show: Annotated[int, typer.Option(help="how many bytes of the answer to print")] = 400,
    compare: Annotated[bool, typer.Option("--compare", help="ask with our client and with Chrome")] = False,
    control: Annotated[str, typer.Option(help="the address that must answer both")] = CONTROL,
) -> None:
    try:
        if compare:
            entries = Catalogue(catalog)
            urls = [t if "://" in t else entries.source(t).entry.url for t in targets]
            http = _client(catalog, Backoff(timeout_s=TIMEOUT_S))
            for c in compare_urls(urls, http, chrome(Path("scripts/browser_look.mjs")), work, control=control):
                typer.echo(f"{c.verdict}: {c.url}")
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


@app.command(name="status")
def status_command(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path, typer.Option()] = Path("out/work"),
) -> None:
    for line in status(work, sources or _table_sources(catalog)):
        typer.echo(line)


def _hub(repo_id: str, token: str | None) -> HubPublisher:
    return HubPublisher(client(token), repo_id)


def _check_options(*, dry_run: bool, rehearse: bool, keep: bool) -> None:
    if dry_run and rehearse:
        raise typer.BadParameter("--dry-run writes nothing, so there is nothing to rehearse")
    if keep and not rehearse:
        raise typer.BadParameter("--keep is for --rehearse")
    if not os.environ.get("HF_TOKEN") and not dry_run and not rehearse:
        typer.echo("HF_TOKEN is not set", err=True)
        raise typer.Exit(2)


def _publish_sources(
    store: str,
    catalog: Path,
    repo: Publisher,
    sources: list[str] | None,
    *,
    dry_run: bool = False,
    buffer_bytes: int | None,
) -> bool:
    """Publish and print the outcome; False when a source failed."""
    report = publish(store, catalog, repo, sources or (), dry_run=dry_run, buffer_bytes=buffer_bytes, log=typer.echo)
    for source, why in sorted(report.held.items()):
        typer.echo(f"held for licence: {source}: {why}")
    for source, why in sorted(report.failed.items()):
        typer.echo(f"failed: {source}: {why}", err=True)
    typer.echo(
        f"{'would upload' if dry_run else 'uploaded'}={report.uploaded} bytes={report.byte_count} "
        f"removed={report.removed} commits={report.commits} cleared={report.cleared}"
    )
    return not report.failed


def _read_back(store: str, catalog: Path, repo: Publisher, sources: list[str] | None) -> bool:
    """Verify every source the rehearsal published."""
    buffer = Buffer(store)
    published = list(repo.tree()) if repo.head() else list[str]()
    checked = bad = 0
    for source in sources or buffer.sources():
        if not any(p.startswith(snapshot_prefix(source)) for p in published):
            continue  # a sample, or a source that failed and said so
        found = verify(store, catalog, repo, source)
        checked += 1
        if not found.is_ok:
            bad += 1
            typer.echo(f"failed to read back: {source}: {_found(found)}", err=True)
    typer.echo(f"read back: sources={checked} bad={bad}")
    return not bad


def _found(found: Check) -> str:
    return (
        f"snapshot={'ok' if found.snapshot_ok else 'bad'} bodies ok={found.bodies_ok} "
        f"bad={found.bodies_bad} missing={found.bodies_missing} tables ok={found.tables_ok} "
        f"differ={found.tables_differ} missing={found.tables_missing}"
        + (f" held for licence: {found.held}" if found.held else "")
    )


@app.command(name="publish")
def publish_command(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    dry_run: Annotated[bool, typer.Option(help="say what would be sent; needs no token")] = False,
    buffer_gb: Annotated[float, typer.Option(help="clear published raw files above this size")] = BUFFER_BYTES / 1e9,
    rehearse: Rehearse = False,
    keep: Keep = False,
) -> None:
    _check_options(dry_run=dry_run, rehearse=rehearse, keep=keep)
    if not rehearse:
        repo = _hub(SOURCE_REPO, os.environ.get("HF_TOKEN"))
        is_ok = _publish_sources(store, catalog, repo, sources, dry_run=dry_run, buffer_bytes=int(buffer_gb * 1e9))
    else:
        try:
            with rehearsal(is_kept=keep) as trial:
                repo = trial.publisher(SOURCE_REPO)
                # never cleared: what the rehearsal holds is about to be removed
                is_sent = _publish_sources(store, catalog, repo, sources, buffer_bytes=None)
                is_ok = _read_back(store, catalog, repo, sources) and is_sent
                typer.echo(f"rehearsal {'passed' if is_ok else 'failed'}" + (f": kept {trial.folder}" if keep else ""))
        except RehearsalFullError as exc:
            typer.echo(f"refused: {exc}", err=True)
            raise typer.Exit(1) from None
    if not is_ok:
        raise typer.Exit(1)


@app.command(name="verify")
def verify_command(source: str, store: Store = DEFAULT_STORE, catalog: Catalog = Path("catalog")) -> None:
    found = verify(store, catalog, _hub(SOURCE_REPO, None), source)
    typer.echo(f"{source}: {_found(found)}")
    raise typer.Exit(0 if found.is_ok else 1)


def _publish_the_facets(root: Path, catalog: Path, repo: Publisher, *, dry_run: bool, accept_gone: bool) -> None:
    report = publish_facets(root, catalog, repo, dry_run=dry_run, accept_gone=accept_gone, log=typer.echo)
    typer.echo(
        f"commit={report.commit or 'none'} {'would upload' if dry_run else 'uploaded'}={report.uploaded} "
        f"bytes={report.byte_count}"
    )


@app.command(name="publish-facets")
def publish_facets_command(
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    dry_run: Annotated[bool, typer.Option(help="say what would be sent; needs no token")] = False,
    accept_gone: Annotated[bool, typer.Option(help="publish though many site ids go with no alias")] = False,
    rehearse: Rehearse = False,
    keep: Keep = False,
) -> None:
    _check_options(dry_run=dry_run, rehearse=rehearse, keep=keep)
    root = Path(store.removeprefix("file://"))
    try:
        if not rehearse:
            repo = _hub(FACETS_REPO, os.environ.get("HF_TOKEN"))
            _publish_the_facets(root, catalog, repo, dry_run=dry_run, accept_gone=accept_gone)
            return
        with rehearsal(is_kept=keep) as trial:
            repo = trial.publisher(FACETS_REPO)
            _publish_the_facets(root, catalog, repo, dry_run=False, accept_gone=accept_gone)
            commit, rows = verify_facets(repo)
            typer.echo(f"read back commit {commit}: every file is as listed; rows={rows}")
            typer.echo("rehearsal passed" + (f": kept {trial.folder}" if keep else ""))
    except (RefusedError, RehearsalFullError) as exc:
        typer.echo(f"refused: {exc}", err=True)
        raise typer.Exit(1) from None


@app.command(name="verify-facets")
def verify_facets_command() -> None:
    commit, rows = verify_facets(_hub(FACETS_REPO, None))
    typer.echo(f"commit {commit}: every file is as listed; rows={rows}")


if __name__ == "__main__":
    app()
