"""The command `ask` on a small store: what it keeps, and what it holds while it waits for answers."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest
from typer.testing import CliRunner

from minetl.runner import __main__ as command
from minetl.runner.fill import is_working
from minetl.unify.calls import Call
from rebuild.unify.fixtures import CATALOG, Answering, pits, shafts, write

pytestmark = pytest.mark.fast
ONE, OTHER = "au_qld_minocc", "cz_cgs_dulni_dila"  # two entries of the catalogue, here with invented tables


@pytest.fixture
def store(tmp_path: Path) -> Path:
    for source, table in ((ONE, shafts()), (OTHER, pits())):
        write(table, tmp_path / "store" / "tables" / source / "data" / "part-00000.parquet")
    return tmp_path / "store"


def _ask(store: Path, *sources: str) -> str:
    where = ["--store", store.as_uri(), "--catalog", str(CATALOG), "--work", str(store.parent / "work")]
    found = CliRunner().invoke(command.app, ["ask", *sources, *where, "--pack", str(store.parent / "pack")])
    assert found.exit_code == 0, found.output
    return found.output


def test_asking_about_one_source_keeps_the_profiles_of_the_others(store: Path) -> None:
    assert "profiles made=4 " in _ask(store, ONE, OTHER)
    assert "profiles made=0 " in _ask(store, ONE)
    assert "profiles made=0 " in _ask(store, ONE, OTHER)


def test_the_store_is_free_while_the_provider_answers(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    held: list[bool] = []

    class Slow(Answering):
        def most(self, call: Call) -> Decimal:
            held.append(is_working(store))
            return super().most(call)

        def send(self, calls: Sequence[Call]) -> list[Call]:
            held.append(is_working(store))
            return super().send(calls)

    def slow(*_: object) -> dict[str, Slow]:
        return {"session": Slow()}

    monkeypatch.setattr(command, "providers_of", slow)
    _ask(store, OTHER)
    assert held and not any(held)
