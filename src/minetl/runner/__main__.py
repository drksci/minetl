"""The rebuild's commands, beside the frozen `minetl` CLI until the cutover: `python -m minetl.runner <command>`.

    check <source>             one cheap pass that says whether the source still works
    land <source> [--units N]  fetch into the store (N pages or files only: a pin, never data that is published)
    run <source>...            bring tables, statements and sites up to date from what is landed

Every command prints counts, never rows.
"""

from __future__ import annotations

import asyncio
import os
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
from minetl.runner.run import run as run_sources
from minetl.services.http import Client
from minetl.store.files import FsFiles

app = typer.Typer(no_args_is_help=True, add_completion=False)
Store = Annotated[str, typer.Option(help="the store's root URL", envvar="MINETL_STORE")]
Catalog = Annotated[Path, typer.Option(help="the catalogue folder", envvar="MINETL_CATALOG")]
DEFAULT_STORE = f"file://{Path.cwd() / 'out' / 'store'}"


def _adapter(catalog: Path, store: str, source: str, limit: int | None):  # noqa: ANN202
    plan = Catalogue(catalog).source(source)
    backoff = Backoff.of(plan.entry.options.get("backoff"))
    http = Client(**backoff.client_arguments())
    staging = LocalObjectStore(Path(os.environ.get("MINETL_STAGING", "out/staged")))
    return plan, adapter_of(plan.entry.spec, http, staging, limit=limit)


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
) -> None:
    files = FsFiles(store)
    report = asyncio.run(run_sources(files, StoreRaw(files), work, catalog, sources, log=typer.echo))
    if report.error:
        typer.echo(report.error, err=True)
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
