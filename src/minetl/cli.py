"""The `minetl` command line."""

from __future__ import annotations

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
