"""Whether a kind of source works is said by the tests (task 3.8).

Every kind the registry holds is in `CASES`, which the contract test below runs, or in `NOT_RUN` with its reason.
A case names its kind only in the spec its connector is built from, so what counts as covered is what really runs.
The table by kind in `docs/minetl/rebuild/README.md` is `table()`.
"""

from __future__ import annotations

import asyncio
import inspect
import socket
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast

import pyarrow as pa
import pytest

import minetl.runner.run  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers the kinds the runner adds
from minetl.connectors import registry
from minetl.connectors.kind import Paged
from minetl.contracts.states import Part
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing import pins
from minetl.landing.land import land
from minetl.landing.ports import PLAIN
from minetl.landing.raw import StoreRaw
from minetl.publish.stores import LocalObjectStore
from minetl.services.http import Client
from minetl.store.files import FsFiles
from rebuild.serving import (
    API_ROOT,
    ROWS,
    Case,
    Down,
    FakeApi,
    adapter,
    connector,
    no_network,
    parsed_from_store,
    source_spec,
)
from rebuild.serving import CASES as SOURCES
from rebuild.test_pins import recorded

README = Path(__file__).resolve().parents[3] / "docs" / "minetl" / "rebuild" / "README.md"
PINS = Path(__file__).resolve().parents[2] / "pins"
START, END = "<!-- kinds: from test_adapter_kinds.py -->\n", "<!-- /kinds -->"


# A kind the contract suite cannot run, and why. Not for a connector that fails it.
NOT_RUN: dict[str, str] = {}

# A kind the suite runs on a written body for want of a pin, and why.
NO_PIN = {
    "ckan_files": "its listing is another source's stored tables, which a pin does not hold",
    "cog_grid_files": "its listing is another source's stored tables, which a pin does not hold",
    "arcgis_image_windows": "its listing is another source's stored tables, which a pin does not hold",
    "kml_link_files": "its listing is another source's stored tables, which a pin does not hold",
    "kml_links": "the documents of the one source of this kind make a pin of about 1 MB",
    "cog_grid": "the list of the one grid catalogued makes a pin over 1 MB, and its entry waits for `tile_list`",
}
CASES = tuple(SOURCES[kind] for kind in NO_PIN)


PINNED = {folder.name: pins.load(folder) for folder in sorted(PINS.glob("*")) if (folder / pins.MANIFEST).is_file()}


@pytest.mark.parametrize("case", CASES, ids=[c.spec.kind for c in CASES])
def test_the_kind_passes_the_adapter_contract(case: Case, tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(case.spec, case.serve(), tmp_path),
            lambda: adapter(case.spec, Down(), tmp_path),
            tmp_path,
            expect_columns=(case.column,),
        )
    )


def _socket(method: str) -> object:
    with socket.socket() as s:
        return getattr(s, method)(("127.0.0.1", 9))


@pytest.mark.parametrize(
    "reach",
    [
        lambda: _socket("connect"),
        lambda: _socket("connect_ex"),
        lambda: urllib.request.urlopen("http://pins.test/"),
        lambda: Client(retries=0).get("https://pins.test/"),
    ],
    ids=["connect", "connect_ex", "urllib", "client"],
)
def test_the_fixture_that_forbids_the_network_stops_a_connection(reach: Callable[[], object]) -> None:
    with pytest.MonkeyPatch.context() as patch:
        forbidding = inspect.unwrap(no_network)(patch)  # driven by hand, so that its failure can be expected
        next(forbidding)
        with pytest.raises((OSError, TransientError), match="a test reached for the network"):
            reach()
        with pytest.raises(AssertionError, match="reached for the network"):  # also when the error was caught
            next(forbidding)


@pytest.mark.usefixtures(no_network.__name__)
@pytest.mark.parametrize("kind", PINNED)
def test_the_kind_passes_the_adapter_contract_on_its_pin(kind: str, tmp_path: Path) -> None:
    pin, staging = PINNED[kind], LocalObjectStore(tmp_path / "staging")
    assert pin.spec.kind == kind, "a pin is in the folder of its kind"
    assert sum(f.stat().st_size for f in (PINS / kind).iterdir()) <= pins.MAX_BYTES
    asyncio.run(
        assert_adapter_contract(
            lambda: pin.adapter(staging), lambda: pin.adapter(staging, cast("HttpClient", Down())), tmp_path
        )
    )
    tables = asyncio.run(pins.decoded(pin, tmp_path / "pinned", staging))
    assert not pins.differences(pin.tables, tables)


def test_a_pins_tables_hold_every_row_of_its_answers(tmp_path: Path) -> None:
    recorded(source_spec("ogc_api", API_ROOT, collections=list(ROWS)), FakeApi(), tmp_path / "pin")
    stated = pins.load(tmp_path / "pin").tables
    assert {name: table["rows"] for name, table in stated.items()} == {name: len(rows) for name, rows in ROWS.items()}
    assert any(len(rows) > pins.LIMIT for rows in ROWS.values())


DECODED = [name for name, case in SOURCES.items() if not registry.is_collection(case.spec.kind)]


@pytest.mark.parametrize("name", DECODED)
def test_stored_bodies_decode_to_what_the_connector_decodes(name: str, tmp_path: Path) -> None:
    case = SOURCES[name]
    reading = connector(case.spec, case.serve())
    expected = reading.decode(list(reading.pages()))
    landing = adapter(case.spec, case.serve())

    async def go() -> tuple[list[tuple[str, str]], Mapping[str, pa.Table]]:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(landing, raw, PLAIN)
        stored = [(u, await raw.open(landing.source, u)) for u in snapshot.stored]
        return [(u.part, u.ext) for u in snapshot.units], adapter(case.spec, Down()).parse(stored)

    units, tables = asyncio.run(go())
    if case.pages:
        assert units == [(Part.ROWS.value, ext) for ext in case.pages]
    assert set(tables) == set(expected) and all(tables[n].equals(expected[n]) for n in expected)


PAGED = {kind for kind, cls in registry.registered().items() if issubclass(cls, Paged)}
NOT_GROWN = {  # a paged kind that growth cannot leave alone, and why
    "ckan": "every answer of CKAN's `package_search` states the `count` it matched, so growth changes every page",
}
GROWN = {name: case for name, case in SOURCES.items() if case.growth is not None}


def test_every_paged_kind_is_grown_or_says_why() -> None:
    grown = {case.spec.kind for case in GROWN.values()}
    assert grown.isdisjoint(NOT_GROWN) and grown | NOT_GROWN.keys() == PAGED


@pytest.mark.parametrize("name", GROWN)
def test_growth_shifts_no_unit_of_a_paged_kind(name: str, tmp_path: Path) -> None:
    case = GROWN[name]
    assert case.growth is not None
    serve, grown = case.growth

    def rows(served: object, folder: Path) -> int:
        tables = parsed_from_store(adapter(case.spec, served), adapter(case.spec, Down()), folder)
        return sum(t.num_rows for t in tables.values())

    assert rows(grown(), tmp_path / "grown") > rows(serve(), tmp_path / "before"), "the publisher did not grow"
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(case.spec, serve()),
            lambda: adapter(case.spec, Down()),
            tmp_path,
            make_grown=lambda: adapter(case.spec, grown()),
        )
    )


def test_every_registered_kind_has_a_fake_publisher() -> None:
    assert {case.spec.kind for case in SOURCES.values()} == registry.kinds()


def test_every_registered_kind_is_run_by_the_suite_or_has_a_reason() -> None:
    kinds, run = registry.kinds(), {c.spec.kind for c in CASES} | PINNED.keys()
    missing = sorted(kinds - run - NOT_RUN.keys())
    assert not missing, f"no contract test and no reason for: {', '.join(missing)}"
    stale = sorted(NOT_RUN.keys() & run)
    assert not stale, f"run by the suite, so take out of NOT_RUN: {', '.join(stale)}"
    gone = sorted((run | NOT_RUN.keys()) - kinds)
    assert not gone, f"not a registered kind: {', '.join(gone)}"


def test_a_kind_with_a_pin_is_not_run_on_a_written_body() -> None:
    assert not NO_PIN.keys() & PINNED.keys()


def table() -> str:
    rows = {c.spec.kind: f"yes, on {c.body}; no pin: {NO_PIN.get(c.spec.kind)}" for c in CASES} | {
        k: f"no: {why}" for k, why in NOT_RUN.items()
    }
    rows |= {kind: f"yes, on a pin of `{pin.spec.source_id}`" for kind, pin in PINNED.items()}
    lines = ["| Kind | Run by the adapter contract suite |", "|---|---|"]
    return "\n".join(lines + [f"| `{kind}` | {rows[kind]} |" for kind in sorted(rows)]) + "\n"


def test_the_readme_table_is_this_data() -> None:
    written = README.read_text().partition(START)[2].partition(END)[0]
    assert written == table(), f"put this between the `kinds` marks of {README.name}:\n{table()}"
