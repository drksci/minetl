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


@app.command("stage-evidence")
def stage_evidence(
    sources: Annotated[list[str], typer.Argument(help="Sources with `options.staged`, e.g. au_qld_am.")],
    out: Annotated[Path, typer.Option(help="Local root: staged/ goes under it.")] = Path(".minetl"),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
) -> None:
    """Stage the pinned files of sources from the evidence bucket (`catalog/minetl/fetch.yaml`), checked by hash."""
    from huggingface_hub import HfApi

    from minetl.connectors.arcgis import ArcgisOptions
    from minetl.connectors.arcgis_staged import acquire
    from minetl.core.errors import ChangedShapeError
    from minetl.publish.stores import LocalObjectStore
    from minetl.services.hf import HfBucket
    from minetl.sources.catalogue import load_entry, load_fetch_config

    origin = HfBucket(HfApi(), load_fetch_config(catalog).evidence_bucket)
    staging = LocalObjectStore(out)
    for source_id in sources:
        entry = load_entry(catalog, source_id)
        staged = ArcgisOptions.model_validate(entry.options).staged if entry.kind == "arcgis" else None
        if staged is None:
            raise ChangedShapeError(f"{source_id} has no `options.staged` pins")
        fetched = acquire(staged.product, staged.pins, origin, staging)
        typer.echo(f"{source_id}: {len(staged.pins)} layers pinned, {fetched} files staged")


@app.command("harmonise-features")
def harmonise_features_command(
    sources: Annotated[list[str], typer.Argument(help="Feature source ids, e.g. au_qld_am.")],
    out: Annotated[Path, typer.Option(help="Local root holding source/ (and registry/ for site links).")] = Path(
        ".minetl"
    ),
    catalog: Annotated[Path, typer.Option(help="The catalogue folder.")] = Path("catalog"),
) -> None:
    """Express feature sources through their mappings and link them. Publishes nothing."""
    from minetl.jobs.features import run_features

    for r in run_features(out, catalog, sources):
        links = ", ".join(f"{k}={n}" for k, n in sorted(r.links.items())) or "none"
        typer.echo(f"{r.source_id}: rows={r.rows} links[{links}] drift={sum(r.drift.values())} wrote={r.written}")
