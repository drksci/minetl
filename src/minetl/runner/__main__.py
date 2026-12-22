"""The rebuild's commands, beside the frozen `minetl` CLI until the cutover: `python -m minetl.runner <command>`.

    check <source>             one cheap pass that says whether the source still works
    fill [source...]           fetch every due source in a fair order and decode its tables; safe to run at any time
    status [source...]         one line a source from the run history
    land <source> [--units N]  fetch into the store (N pages or files only: a pin, never data that is published)
    run <source>...            bring tables, statements and sites up to date from what is landed

Every command prints counts, never rows.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from minetl.landing.check import check as check_source
from minetl.landing.connector import adapter_of
from minetl.landing.land import land as land_source
from minetl.landing.raw import StoreRaw
from minetl.landing.transport import Backoff
from minetl.publish.stores import LocalObjectStore
from minetl.runner.catalogue import Catalogue
from minetl.runner.fill import TABLE_KINDS, fill, status
from minetl.runner.run import run as run_sources
from minetl.services.http import Client
from minetl.store.files import FsFiles

app = typer.Typer(no_args_is_help=True, add_completion=False)
Store = Annotated[str, typer.Option(help="the store's root URL", envvar="MINETL_STORE")]
Catalog = Annotated[Path, typer.Option(help="the catalogue folder", envvar="MINETL_CATALOG")]
DEFAULT_STORE = f"file://{Path.cwd() / 'out' / 'store'}"


def _staging() -> LocalObjectStore:
    return LocalObjectStore(Path(os.environ.get("MINETL_STAGING", "out/staged")))


def _adapter(catalog: Path, store: str, source: str, limit: int | None):
    plan = Catalogue(catalog).source(source)
    backoff = Backoff.of(plan.entry.options.get("backoff"))
    http = Client(**backoff.client_arguments())
    return plan, adapter_of(plan.entry.spec, http, _staging(), limit=limit)


@app.command()
def check(source: str, store: Store = DEFAULT_STORE, catalog: Catalog = Path("catalog")) -> None:
    plan, adapter = _adapter(catalog, store, source, limit=1)
    expect = (plan.entry.native_id,) if plan.entry.native_id else ()
    result = asyncio.run(check_source(adapter, expect_columns=expect))
    typer.echo(f"{source}: {'ok' if result.is_ok else result.error_class} rows={result.row_count} {result.reason}")
    raise typer.Exit(0 if result.is_ok else 1)


@app.command()
def land(
    source: str,
    units: Annotated[int | None, typer.Option(help="read only this many pages or files")] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
) -> None:
    plan, _ = _adapter(catalog, store, source, None)
    per_page = int(plan.entry.options.get("page_size") or 1)
    _, adapter = _adapter(catalog, store, source, units * per_page if units else None)
    snapshot = asyncio.run(land_source(adapter, StoreRaw(FsFiles(store)), is_complete=units is None))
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


def _table_sources(catalog: Path) -> list[str]:
    """Every catalogue entry whose kind fills as whole tables."""
    import yaml

    out: list[str] = []
    for path in sorted((catalog / "sources").glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text()) or {}
        except yaml.YAMLError:  # one country's file being wrong does not stop the others
            typer.echo(f"{path.name}: not valid YAML; its sources are left out", err=True)
            continue
        out += [str(k) for k, v in data.items() if isinstance(v, dict) and v.get("kind") in TABLE_KINDS]
    return out


@app.command(name="fill")
def fill_command(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    store: Store = DEFAULT_STORE,
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path, typer.Option(help="scratch: staging files, resume pages, run history")] = Path("out/work"),
    accept_drop: Annotated[list[str] | None, typer.Option(help="a source whose large drop in size is real")] = None,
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
            http=lambda backoff: Client(**backoff.client_arguments()),
            staging=_staging(),
            run_id=run_id,
            accept_drop=accept_drop or (),
            log=typer.echo,
        )
    )
    if rows is None:
        return
    failed, held = (sum(1 for r in rows if r.status == s) for s in ("failed", "held"))
    typer.echo(f"attempted={len(rows)} failed={failed} held={held}")


@app.command(name="status")
def status_command(
    sources: Annotated[list[str] | None, typer.Argument()] = None,
    catalog: Catalog = Path("catalog"),
    work: Annotated[Path, typer.Option()] = Path("out/work"),
) -> None:
    for line in status(work, sources or _table_sources(catalog)):
        typer.echo(line)


if __name__ == "__main__":
    app()
