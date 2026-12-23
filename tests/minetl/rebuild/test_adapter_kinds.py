"""Whether a kind of source works is said by the tests (task 3.8).

Every kind the registry holds is in `CASES`, which the contract test below runs, or in `NOT_RUN` with its reason.
A case names its kind only in the spec its connector is built from, so what counts as covered is what really runs.
The table by kind in `docs/minetl/rebuild/README.md` is `table()`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest
from test_minetl_documents import BASE
from test_minetl_documents import options as ckan_options
from test_minetl_wfs import CSV, URL, FakeWfs

import minetl.runner.run  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers the kinds the runner adds
from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.core.http import HttpClient
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing import pins
from minetl.landing.collection import collection_of
from minetl.landing.connector import ConnectorAdapter
from minetl.landing.ports import Adapter
from minetl.publish.stores import LocalObjectStore
from rebuild.serving import Down, docx, stored_listing
from rebuild.test_adapter_ckan import portal
from rebuild.test_adapter_file import Served
from rebuild.test_adapter_ogc_api import ROOT, ROWS, FakeApi
from rebuild.test_adapter_raster import CELLS, GRID, TILE

README = Path(__file__).resolve().parents[3] / "docs" / "minetl" / "rebuild" / "README.md"
PINS = Path(__file__).resolve().parents[2] / "pins"
START, END = "<!-- kinds: from test_adapter_kinds.py -->\n", "<!-- /kinds -->"


@dataclass(frozen=True)
class Case:
    spec: ConnectorSpec
    serve: Callable[[], object]  # the publisher, as recorded
    column: str  # one the tables must have
    body: str  # what is served, for the table


def _spec(kind: str, url: str, crs: str | None = None, **options: Any) -> ConnectorSpec:
    return ConnectorSpec(source_id=f"xx_test_{kind}", kind=kind, url=url, crs=crs, options=options)


CASES = (
    Case(
        _spec("ckan", BASE, **ckan_options(page_size=2).model_dump(mode="json", by_alias=True)),
        portal,
        "urn",
        "a fake portal of five packages",
    ),
    Case(
        _spec("file", URL, "EPSG:4283", format="csv"), lambda: Served(CSV.encode()), "ID", "a CSV written by the test"
    ),
    Case(
        _spec("ckan_files", BASE, **{"from": "xx_test_source"}),
        lambda: Served(docx("page one")),
        "text",
        "a Word file named by a stored listing the test writes",
    ),
    Case(
        _spec("cog_grid", GRID, tile=TILE, tile_list="cells.txt"),
        lambda: Served(CELLS),
        "url",
        "a list of cells written by the test",
    ),
    Case(_spec("ogc_api", ROOT, collections=list(ROWS), page_size=2), FakeApi, "name", "a fake API of two collections"),
    Case(
        _spec("wfs", URL, "EPSG:4283", type_name="mines:all", page_size=2, min_page_size=1, sort_by="no"),
        FakeWfs,
        "name",
        "a fake GeoServer",
    ),
)

# A kind the contract suite cannot run, and why. Not for a connector that fails it.
NOT_RUN: dict[str, str] = {}

# A kind the suite runs on a written body for want of a pin, and why.
NO_PIN = {
    "ckan": "a search of the portals tried takes over the 1 MB of a pin, or was not answered with JSON (2026-12-24)",
    "ckan_files": "its listing is another source's stored tables, which a pin does not hold",
}


def _adapter(spec: ConnectorSpec, http: object, tmp: Path) -> Adapter:
    staging: Any = None  # none of these entries reads a pinned copy
    client = cast("HttpClient", http)
    if registry.is_collection(spec.kind):
        return cast("Adapter", collection_of(spec, client, staging, stored_listing(tmp)))

    def build(client: HttpClient) -> Any:
        return registry.build(spec, ConnectorContext(http=client, staging=None))  # type: ignore[arg-type]

    return ConnectorAdapter(spec.source_id, build, client)


PINNED = {folder.name: pins.load(folder) for folder in sorted(PINS.glob("*")) if (folder / pins.MANIFEST).is_file()}
WRITTEN = [c for c in CASES if c.spec.kind not in PINNED]  # the kinds with no pin yet


@pytest.mark.parametrize("case", WRITTEN, ids=[c.spec.kind for c in WRITTEN])
def test_the_kind_passes_the_adapter_contract(case: Case, tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(
            lambda: _adapter(case.spec, case.serve(), tmp_path),
            lambda: _adapter(case.spec, Down(), tmp_path),
            tmp_path,
            expect_columns=(case.column,),
        )
    )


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


def test_every_registered_kind_is_run_by_the_suite_or_has_a_reason() -> None:
    kinds, run = registry.kinds(), {c.spec.kind for c in CASES} | PINNED.keys()
    missing = sorted(kinds - run - NOT_RUN.keys())
    assert not missing, f"no contract test and no reason for: {', '.join(missing)}"
    stale = sorted(NOT_RUN.keys() & run)
    assert not stale, f"run by the suite, so take out of NOT_RUN: {', '.join(stale)}"
    gone = sorted((run | NOT_RUN.keys()) - kinds)
    assert not gone, f"not a registered kind: {', '.join(gone)}"


def test_every_kind_run_without_a_pin_says_why() -> None:
    written = {c.spec.kind for c in WRITTEN}
    assert written == NO_PIN.keys(), f"NO_PIN is to name the kinds with no pin: {sorted(written)}"


def table() -> str:
    rows = {c.spec.kind: f"yes, on {c.body}; no pin: {NO_PIN.get(c.spec.kind)}" for c in WRITTEN} | {
        k: f"no: {why}" for k, why in NOT_RUN.items()
    }
    rows |= {kind: f"yes, on a pin of `{pin.spec.source_id}`" for kind, pin in PINNED.items()}
    lines = ["| Kind | Run by the adapter contract suite |", "|---|---|"]
    return "\n".join(lines + [f"| `{kind}` | {rows[kind]} |" for kind in sorted(rows)]) + "\n"


def test_the_readme_table_is_this_data() -> None:
    written = README.read_text().partition(START)[2].partition(END)[0]
    assert written == table(), f"put this between the `kinds` marks of {README.name}:\n{table()}"
