"""What the connector kinds share: what a sample costs, a unit that can be hashed, one answer to a cut-short body and to
another host, and what is kept only for the frozen pipeline (held until the cutover, OPERATING.md)."""

from __future__ import annotations

import ast
import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from test_minetl_documents import BASE, Web, client, package
from test_minetl_documents import options as ckan_options

from minetl.connectors import registry
from minetl.connectors.drive import Ask, Getter, Unit, walk
from minetl.connectors.kind import LISTED, Kind, LayerList
from minetl.connectors.ports import ConnectorSpec
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.landing.check import check
from minetl.landing.connector import adapter_of
from minetl.runner import discover
from rebuild.serving import Served, listed_tables
from rebuild.test_adapter_stac import CHILDREN, Releases
from rebuild.test_adapter_stac import ROOT as CATALOGUE
from rebuild.test_connector_contract import CASES, make, spec

pytestmark = pytest.mark.fast

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "src" / "minetl"
NONE: Any = None


class Asked:
    """A client that keeps the parameters of every request it passes on."""

    def __init__(self, inner: HttpClient) -> None:
        self.inner, self.params = inner, list[dict[str, Any]]()

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kwargs: Any) -> HttpResponse:
        self.params.append(dict(params or {}))
        return self.inner.get(url, params, **kwargs)


# -- a sample ----------------------------------------------------------------------------------------------------------


def test_a_sample_of_a_catalogue_reads_its_marker_and_its_own_pages_alone() -> None:
    portal = Asked(client(Web([package(f"cr{i:02d}", f"Report {i}") for i in range(30)])))
    entry = ConnectorSpec(
        source_id="au_qld_gsq_reports",
        kind="ckan",
        url=BASE,
        options=ckan_options(page_size=2).model_dump(mode="json", by_alias=True),
    )
    assert asyncio.run(check(adapter_of(entry, cast("HttpClient", portal), NONE, limit=5, to_end=True))).is_ok
    pages = [p for p in portal.params if p.get("sort") == "id asc"]
    assert len(pages) == 4, "three pages hold five packages, and a check reads one more"
    assert len(portal.params) == len(pages) + 2, "beside them, the change marker's two requests"


# -- units -------------------------------------------------------------------------------------------------------------


def _units(kind: Kind, get: Getter) -> list[Unit]:
    found: list[Unit] = []
    for first in kind.units(get):
        unit: Unit | None = first
        while unit is not None:
            found.append(unit)
            unit = kind.fetch(unit, get).next
    return found


def test_every_unit_of_every_kind_can_be_hashed() -> None:
    seen: set[str] = set()
    for case in CASES:
        units = _units(make(case.spec), Getter(cast("HttpClient", case.serve())))
        assert len({hash(u) for u in units}) == len(units) == len(set(units)) > 0, case.name
        seen.add(case.spec.kind)
    files = make(spec("ckan_files", BASE, **{"from": "xx_test_source"}), known={LISTED: listed_tables()})
    assert {hash(u) for u in files.units(NONE)}
    assert seen | {"ckan_files"} == registry.kinds()


def test_an_ask_keeps_the_order_its_parameters_are_sent_in_and_does_not_change_with_them() -> None:
    given: dict[str, str | int] = {"z": 1, "a": "2"}
    ask = Ask("https://x.test/q", given)
    given["z"] = 9
    assert ask.params is not None and list(ask.params.items()) == [("z", 1), ("a", "2")]
    assert ask == Ask("https://x.test/q", {"z": 1, "a": "2"}) and hash(ask) == hash(Ask(ask.url, ask.params))


# -- answers -----------------------------------------------------------------------------------------------------------

CUT = ("arcgis", "ckan", "ogc_api", "stac", "wfs")  # the kinds whose answers are JSON


@pytest.mark.parametrize("name", CUT)
def test_a_json_answer_cut_short_is_worth_another_try(name: str) -> None:
    (case,) = [c for c in CASES if c.name == name]
    with pytest.raises(TransientError):
        list(walk(make(case.spec), Getter(cast("HttpClient", Served(b'{"type": "Feat')))))


@pytest.mark.parametrize("link", ["child", "item"])
def test_a_catalogue_does_not_send_stac_to_another_host(link: str) -> None:
    publisher = Releases()
    holder = CATALOGUE if link == "child" else f"{CATALOGUE.rsplit('/', 1)[0]}/r1/places/x/collection.json"
    other = "https://elsewhere.test/a.json"
    publisher.documents[holder]["links"] = [{"rel": link, "href": other, "latest": True}]
    asked = list[str]()

    class Watched:
        def get(self, url: str, params: Any = None, **_: Any) -> HttpResponse:
            asked.append(url)
            return publisher.get(url)

    entry = spec("stac", CATALOGUE, children=CHILDREN)
    with pytest.raises(ChangedShapeError, match="another host"):
        list(walk(make(entry), Getter(cast("HttpClient", Watched()))))
    assert asked and other not in asked


def test_each_way_of_listing_layers_has_one_kind_and_one_walker() -> None:
    declared = [t.lists_layers for k in registry.kinds() if (t := registry.traits(k)).lists_layers]
    assert sorted(declared) == sorted(LayerList) == sorted(discover._WALKERS)  # pyright: ignore[reportPrivateUsage]


# -- held for the frozen pipeline --------------------------------------------------------------------------------------

REBUILD = ("contracts", "store", "landing", "producers", "engine", "runner", "harness")
# what only the captures of the frozen pipeline use (`jobs/capture.py`, `jobs/views.py`), deleted at the cutover
CAPTURE_MODULES = ("minetl.connectors.arcgis_image", "minetl.connectors.cog_grid")
CAPTURE_NAMES = {"ViewOptions", "ViewedOptions", "items_at", "export", "export_box", "window_bbox", "file_url"}


def test_no_package_of_the_rebuild_imports_or_calls_the_capture_code() -> None:
    found: list[str] = []
    for path in (p for part in REBUILD for p in (SRC / part).rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{a.name}" for a in node.names] + [a.name for a in node.names]
            elif isinstance(node, ast.Attribute):
                names = [node.attr]
            found += [
                f"{path.relative_to(SRC)} line {node.lineno}: {name}"  # pyright: ignore[reportAttributeAccessIssue]
                for name in names
                if name in CAPTURE_NAMES or name.startswith(CAPTURE_MODULES)
            ]
    assert not found, found


def _entries(kind: str) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for path in (REPO / "catalog" / "sources").glob("*.yaml"):
        held = cast("dict[str, Any]", yaml.load(path.read_text(), Loader=yaml.CSafeLoader))
        found |= {i: e for i, e in held.items() if isinstance(e, dict) and e.get("kind") == kind}
    return found


def _lacks(entry: dict[str, Any], option: str) -> bool:
    options = cast("dict[str, Any]", entry.get("options") or {})
    return not options.get(option) and options.get("format", "xml") == "xml"  # `attributes` is of XML files alone


@pytest.mark.parametrize(
    ("kind", "option", "source", "at_cutover"),
    [
        (
            "file",
            "attributes",
            "au_qld_heritage_register",
            "always read an XML element's attributes; delete the option",
        ),
        ("cog_grid", "tile_list", "xx_copernicus_dem_glo30", "set it on the entry; delete `needs_option`"),
    ],
)
def test_what_is_held_for_one_frozen_source_goes_with_the_frozen_pipeline(
    kind: str, option: str, source: str, at_cutover: str
) -> None:
    assert (SRC / "jobs").is_dir(), f"the frozen pipeline is gone: {at_cutover}"
    without = {i for i, e in _entries(kind).items() if _lacks(e, option)}
    assert without == {source}, f"when {source} no longer needs it: {at_cutover}"
