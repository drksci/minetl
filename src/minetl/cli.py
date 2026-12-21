"""The `minetl` command line."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from minetl import __version__

app = typer.Typer(help="minetl: open government mine-site data.", no_args_is_help=True)


def _show_version(value: bool) -> None:
    if value:
        typer.echo(f"minetl {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(False, "--version", callback=_show_version, is_eager=True, help="Show the version."),
) -> None:
    """minetl: open government mine-site data."""


@app.command()
def status() -> None:
    """Show what is published. Nothing is yet; this is the frame later slices fill."""
    typer.echo("minetl: no editions published yet")


@app.command()
def extract(
    sources: Annotated[list[str], typer.Argument(help="Source ids to extract, e.g. au_qld_minocc.")],
    out: Annotated[Path, typer.Option(help="Local root: source/, runs/, quarantine/ and state/ go under it.")] = Path(
        ".minetl"
    ),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    refresh: Annotated[bool, typer.Option(help="Fetch even when the probe says nothing changed.")] = False,
) -> None:
    """Extract sources into the local `source/` layer and write a run record. Publishes nothing."""
    from minetl.services.http import Client
    from minetl.sources.extract import run_extract

    record = run_extract(out_dir=out, catalog_dir=catalog, source_ids=sources, http=Client(), full_reprocess=refresh)
    for s in record.statuses:
        typer.echo(
            f"{s.source_id}: {s.state.value}"
            + (f" ({s.reason_code}: {s.detail})" if s.reason_code else "")
            + f", rows={s.rows} fields={s.fields} bytes={s.bytes} requests={s.requests} seconds={s.seconds}"
            + f" sha256={s.content_sha256}"
        )
    typer.echo(f"run {record.outcome.value}")
    if record.outcome.value == "failed":
        raise typer.Exit(1)


@app.command()
def harmonise(
    out: Annotated[
        Path, typer.Option(help="Local root holding source/ and runs/; harmonised/, registry/, ids/ go under it.")
    ] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
    refresh: Annotated[bool, typer.Option(help="Rebuild even when nothing changed.")] = False,
) -> None:
    """Harmonise the two Queensland MINOCC distributions into statements and the registry. Publishes nothing."""
    from minetl.core.status import Level
    from minetl.jobs.harmonise import run_harmonise

    result = run_harmonise(out_dir=out, catalog_dir=catalog, full_reprocess=refresh)
    for f in result.findings:
        if f.level is not Level.PASS:
            typer.echo(f"{f.level.value}: {f.check.id}: {f.message}")
    typer.echo(f"statements: {result.report.get('statements')}")
    typer.echo(f"registry: {result.report.get('registry')}")
    typer.echo(
        f"harmonise {result.outcome.value} in {result.seconds}s" + (f" ({result.error})" if result.error else "")
    )
    if result.outcome.value == "failed":
        raise typer.Exit(1)
