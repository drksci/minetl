"""The contract of a connector kind (`connectors/kind.py`, source-coverage tasks 1.1 and 1.2): a test for each of its
five properties, what registration refuses, and the settings every source has."""

from __future__ import annotations

import ast
import asyncio
import inspect
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import FrozenInstanceError, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest
from fakes import LAYER_URL, FakeArcgis, recorded_features, transient
from pydantic import ValidationError
from test_minetl_arcgis_gappy import GappyArcgis
from test_minetl_documents import BASE
from test_minetl_documents import options as ckan_options
from test_minetl_wfs import CSV, URL, FakeWfs

import minetl.runner.report_files  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers `ckan_files`
from minetl.connectors import mirrored, registry
from minetl.connectors.bridge import Bridged
from minetl.connectors.drive import Getter, aux_bodies, walk
from minetl.connectors.kind import LISTED, Ask, Body, Get, Kind, Paged, Traits, Unit
from minetl.connectors.mirrored import Part, Storage
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Options
from minetl.contracts.states import Part as ContractPart
from minetl.contracts.types import Storage as ContractStorage
from minetl.core.errors import ChangedShapeError, OptionsError
from minetl.core.http import HttpClient, HttpResponse
from minetl.landing.check import check
from minetl.landing.collection import collection_of
from minetl.landing.connector import ConnectorAdapter, adapter_of
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.sources.catalogue import SourceEntry
from minetl.store.files import FsFiles
from rebuild.serving import Down, Served, docx, listed_tables, stored_listing
from rebuild.test_adapter_ckan import portal
from rebuild.test_adapter_ogc_api import ROOT, ROWS, FakeApi
from rebuild.test_adapter_ows import BODIES as CAPABILITIES

pytestmark = pytest.mark.fast

SRC = Path(__file__).resolve().parents[3] / "src" / "minetl"
RASTERS = {"arcgis_image", "cog_grid"}  # they list nothing until task 2.3
SERVICES = {"wms", "wmts"}  # what they list is by address
FIRST_ID = recorded_features()[0]["attributes"]["objectid"]


class Unused:
    """The client of a kind's context: a kind asks through `get` alone."""

    def get(self, *args: object, **kwargs: object) -> HttpResponse:
        raise AssertionError("a kind asked through its context, not through `get`")


def spec(kind: str, url: str, crs: str | None = None, **options: Any) -> ConnectorSpec:
    return ConnectorSpec(source_id=f"xx_test_{kind}", kind=kind, url=url, crs=crs, options=options)


def arcgis(**options: Any) -> ConnectorSpec:
    return spec("arcgis", LAYER_URL, "EPSG:4283", **{"page_size": 2, "min_page_size": 1, **options})


def failing(fake: Any, **knob: Any) -> Any:
    for name, value in knob.items():
        setattr(fake, name, value)
    return fake


def capable() -> FakeWfs:
    values = "<ows:Value>application/geo+json</ows:Value>"
    document = (
        '<c xmlns:ows="http://www.opengis.net/ows/1.1"><ows:Operation name="GetFeature">'
        f'<ows:Parameter name="outputFormat">{values}</ows:Parameter></ows:Operation></c>'
    )
    return cast("FakeWfs", failing(FakeWfs(5), capabilities=document.encode()))


@dataclass(frozen=True)
class Case:
    name: str
    spec: ConnectorSpec
    serve: Callable[[], object]


CASES = (
    Case("arcgis", arcgis(), FakeArcgis),
    # a page that fails is asked for at half the size, and so is every page after it
    Case("arcgis_halved", arcgis(page_size=4), lambda: failing(FakeArcgis(), fail_pages=[transient(), transient()])),
    Case(
        "arcgis_gappy",
        arcgis(page_size=7, gappy=True, geometry_window=10),
        lambda: GappyArcgis(40, range(FIRST_ID + 3, FIRST_ID + 9)),
    ),
    Case("ogc_api", spec("ogc_api", ROOT, collections=list(ROWS), page_size=2), FakeApi),
    # the output format is read from the capabilities and carried from page to page
    Case("wfs", spec("wfs", URL, type_name="mines:all", page_size=2), capable),
    Case(
        "wfs_halved",
        spec("wfs", URL, type_name="mines:all", page_size=4, min_page_size=1),
        lambda: failing(FakeWfs(9), fail=[transient(), transient()]),
    ),
    Case("ckan", spec("ckan", BASE, **ckan_options(page_size=2).model_dump(mode="json", by_alias=True)), portal),
    Case("file", spec("file", "https://x.test/a.csv", format="csv"), lambda: Served(CSV.encode())),
    Case("wms", spec("wms", "https://x.test/wms"), lambda: Served(CAPABILITIES["wms"])),
    Case("wmts", spec("wmts", "https://x.test/wmts"), lambda: Served(CAPABILITIES["wmts"])),
)
BY_NAME = pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])


def make(of: ConnectorSpec, known: Mapping[str, Any] | None = None, http: object | None = None) -> Kind:
    context = ConnectorContext(http=cast("HttpClient", http or Unused()), staging=cast("Any", None), known=known or {})
    return cast("Kind", registry.build(of, context))


@dataclass
class Listed:
    units: list[tuple[str, str, str, str]]
    bodies: list[bytes]
    tables: Mapping[str, pa.Table]


def drive(kind_for_call: Callable[[], Kind], get_for_call: Callable[[], Get]) -> Listed:
    """The loop of `walk`, written out so that the instance and the client are chosen for every call."""
    units: list[tuple[str, str, str, str]] = []
    bodies: list[Body] = []
    for first in list(kind_for_call().units(get_for_call())):
        unit: Unit | None = first
        while unit is not None:
            fetched = kind_for_call().fetch(unit, get_for_call())
            for data in fetched.bodies:
                units.append((unit.table, unit.part, unit.key, unit.media_type))
                bodies.append(Body(unit.table, data, unit.part, unit.media_type))
            unit = fetched.next
    get = get_for_call()
    aux = list(aux_bodies(kind_for_call(), get))
    tables = kind_for_call().parse([*bodies, *aux])
    return Listed(units, [cast("bytes", b.data) for b in bodies], tables)


def same(one: Listed, other: Listed) -> None:
    assert one.units == other.units and one.bodies == other.bodies
    assert set(one.tables) == set(other.tables)
    assert all(one.tables[n].equals(other.tables[n]) for n in one.tables)


def state(kind: Kind) -> dict[str, Any]:
    """What a kind holds, but for what the frozen pipeline's bridge holds for it."""
    return {k: v for k, v in vars(kind).items() if k not in ("get", "_parsed", "context", "_log")}


# -- 1. list, fetch one and parse are all a kind gives; `mark` is optional ---------------------------------------


class Index(Paged):
    """The smallest paged kind: nothing but the three it must give and `after`."""

    traits = Traits(storage=(Storage.KEEP,))
    Options = Options

    def units(self, get: Get) -> Iterable[Unit]:
        yield Unit("data", "0", Ask(self.spec.url), "text/plain")

    def after(self, unit: Unit, body: bytes) -> Unit | None:
        return None

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        return {"data": pa.table({"text": [cast("bytes", b.data).decode() for b in bodies]})}


def test_a_kind_with_only_list_fetch_and_parse_is_landed_and_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry.kinds()
    monkeypatch.setattr(registry, "_KINDS", dict(registry._KINDS))  # pyright: ignore[reportPrivateUsage]
    registry.connector("index")(Index)
    served = Served(b"one")
    adapter = ConnectorAdapter(
        "xx_test_index",
        lambda http: registry.build(spec("index", "https://x.test/i"), ConnectorContext(http, cast("Any", None))),
        cast("HttpClient", served),
    )

    async def go() -> Mapping[str, pa.Table]:
        assert (await adapter.probe()).value is None  # no `mark`: only the cadence
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        snapshot = await land(adapter, raw)
        return adapter.parse([(u, await raw.body("xx_test_index", u)) for u in snapshot.stored])

    assert asyncio.run(go())["data"].to_pylist() == [{"text": "one"}]


def _not_a_kind() -> type:
    class Plain:
        """Not a kind."""

    return Plain


def _open_member() -> type:
    class NoParse(Kind):
        """Parses nothing."""

        traits = Traits(storage=(Storage.KEEP,))
        Options = Options

        def units(self, get: Get) -> Iterable[Unit]:
            return ()

    return NoParse


def _without(**changes: Any) -> type:
    return type("Changed", (Index,), {"__doc__": "Changed.", "traits": Index.traits, **changes})


@pytest.mark.parametrize(
    ("cls", "part"),
    [
        (_not_a_kind(), "is not a Kind"),
        (_open_member(), "leaves parse open"),
        (_without(__doc__=None), "has no first docstring line"),
        (_without(__doc__="\n    Said on the second line."), "has no first docstring line"),
        (_without(Options=object), "declares no Options"),
        (_without(traits=Traits()), "states no storage modes"),
    ],
    ids=["class", "member", "docstring", "first-line", "options", "storage"],
)
def test_registration_refuses_a_class_and_names_what_it_lacks(cls: type, part: str) -> None:
    with pytest.raises(TypeError, match=part):
        registry.connector("refused")(cls)
    assert "refused" not in registry.kinds()


# -- 2. a unit is plain frozen data with a stable key and a version ----------------------------------------------


@BY_NAME
def test_a_unit_is_frozen_data_with_a_stable_key_and_a_version(case: Case) -> None:
    http = case.serve()
    units = list(make(case.spec).units(Getter(cast("HttpClient", http))))
    again = list(make(case.spec).units(Getter(cast("HttpClient", case.serve()))))
    assert units and units == again, "two listings gave different units"
    assert len({(u.table, u.part, u.key) for u in units}) == len(units)
    for unit in units:
        assert unit.version is None or isinstance(unit.version, str)
        with pytest.raises(FrozenInstanceError):
            unit.key = "other"  # pyright: ignore[reportAttributeAccessIssue]
        with pytest.raises(FrozenInstanceError):
            unit.ask.url = "other"  # pyright: ignore[reportAttributeAccessIssue]


def test_the_files_of_a_collection_carry_their_version() -> None:
    tables = listed_tables()
    kind = make(spec("ckan_files", BASE, **{"from": "xx_source"}), known={LISTED: tables})
    (unit,) = kind.units(Getter(cast("HttpClient", Unused())))
    assert (unit.table, unit.key, unit.version, unit.size_bytes) == ("ocr_text", "7", "10/2026-01-01", 10)


def test_check_runs_a_collection_over_a_stored_listing(tmp_path: Path) -> None:
    store = stored_listing(tmp_path)
    collection = collection_of(
        spec("ckan_files", BASE, **{"from": "xx_test_source"}),
        cast("HttpClient", Served(docx("page one"))),
        cast("Any", None),
        store,
        limit=1,
    )
    assert collection is not None
    before = asyncio.run(store.list(""))
    result = asyncio.run(check(collection, expect_columns=("text",)))
    assert (result.is_ok, result.unit_count, result.row_count) == (True, 1, 1), result.reason
    assert asyncio.run(store.list("")) == before


# -- 3. `fetch` returns the bodies and the next unit: no kind has a page loop ------------------------------------


@BY_NAME
def test_fetch_gives_one_answer_and_names_the_next_unit(case: Case) -> None:
    """Every page costs one call of `fetch`; a failed try asked again at half the size is inside that call."""
    http = case.serve()
    get = Getter(cast("HttpClient", http))
    kind = make(case.spec)
    bodies = 0
    for first in kind.units(get):
        unit: Unit | None = first
        while unit is not None:
            fetched = kind.fetch(unit, get)
            got = list(fetched.bodies)
            assert len(got) <= 1, "one call of fetch read more than one page"
            bodies += len(got)
            assert fetched.next != unit, "fetch named the unit it was given"
            unit = fetched.next
    assert bodies == len(list(walk(make(case.spec), Getter(cast("HttpClient", case.serve())))))


def test_a_halved_page_size_goes_on_in_the_next_unit() -> None:
    http = failing(FakeArcgis(), fail_pages=[transient()])
    get = Getter(cast("HttpClient", http))
    kind = make(arcgis(page_size=4))
    (first,) = kind.units(get)
    fetched = kind.fetch(first, get)
    assert first.ask.params is not None and first.ask.params["resultRecordCount"] == 4
    assert fetched.next is not None and fetched.next.ask.params is not None
    assert fetched.next.ask.params["resultRecordCount"] == 2


# -- 4. a kind keeps nothing on itself between calls -------------------------------------------------------------


@BY_NAME
def test_a_fresh_instance_for_every_call_gives_the_same_units_bytes_and_tables(case: Case) -> None:
    kept, client = make(case.spec), Getter(cast("HttpClient", case.serve()))
    one = drive(lambda: kept, lambda: client)
    served = case.serve()
    other = drive(lambda: make(case.spec), lambda: Getter(cast("HttpClient", served)))
    same(one, other)
    assert state(kept) == state(make(case.spec)), "a call left something on the instance"


def test_a_fresh_instance_decodes_a_collection_the_same() -> None:
    of = spec("ckan_files", BASE, **{"from": "xx_source"})
    body = Body("report_main", b'{"Open_Report": {"REPORT_ID": "1"}}', key="7", sha256="s")
    one = make(of).parse([body])
    assert one["report_main"].equals(make(of).parse([body])["report_main"])
    assert one["report_main"].to_pylist()[0]["REPORT_ID"] == "1"


def test_what_was_found_out_is_a_result_and_what_was_known_is_an_argument() -> None:
    """Etags, counts, the fields a table will not have and the column that is unique."""
    fake = FakeArcgis()
    get = Getter(cast("HttpClient", fake))
    marked = make(arcgis()).mark(get)["data"]
    told = make(arcgis()).remember(get)
    assert told["etags"]["data"] == fake.etag and told["digests"]["data"]
    again = make(arcgis(), known=told).mark(Getter(cast("HttpClient", fake)))["data"]
    assert fake.not_modified == 1 and again.fingerprint == marked.fingerprint
    assert make(arcgis()).total(get) == len(fake.features)
    fake.layer = fake.layer | {"fields": [*fake.layer["fields"], {"name": "scan", "type": "esriFieldTypeRaster"}]}
    kind = make(arcgis())
    aux = list(aux_bodies(kind, Getter(cast("HttpClient", fake))))
    assert kind.left_out_of(aux) == {"data": ("scan (esriFieldTypeRaster)",)}
    assert make(arcgis()).key_column("data", None, aux) == "objectid"


def test_an_unkeyed_table_is_read_from_the_table_not_remembered() -> None:
    kind = make(spec("ogc_api", ROOT))
    page = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"a": 1}}]}
    parsed = kind.parse([Body("data", json.dumps(page).encode())])["data"]
    assert make(spec("ogc_api", ROOT)).key_column("data", parsed, []) is None


def test_the_state_of_a_downloaded_file_survives_the_file(tmp_path: Path) -> None:
    served = Served(CSV.encode())
    of = spec("file", "https://x.test/a.csv", format="csv")
    adapter = ConnectorAdapter(
        "xx_test_file",
        lambda http: registry.build(of, ConnectorContext(http, cast("Any", None))),
        cast("HttpClient", served),
        known={},
    )

    async def go() -> None:
        await adapter.probe()
        await land(adapter, StoreRaw(FsFiles(f"file://{tmp_path}")))

    asyncio.run(go())
    assert adapter.state["digest"]


# -- 5. a kind imports no engine, writes to no store and reads no `storage` --------------------------------------


def _kind_classes() -> list[type]:
    return list(registry.registered().values())


@pytest.mark.parametrize("cls", _kind_classes(), ids=list(registry.registered()))
def test_a_kind_imports_no_engine_writes_to_no_store_and_reads_no_storage(cls: type) -> None:
    module = ast.parse(Path(inspect.getfile(cls)).read_text())
    imported = {n.module or "" for n in ast.walk(module) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(module) if isinstance(n, ast.Import) for a in n.names}
    barred = ("cocoindex", "minetl.engine", "minetl.store")
    assert not {name for name in imported if name.startswith(barred)}
    body = ast.parse(inspect.getsource(cls))
    reached = {n.attr for n in ast.walk(body) if isinstance(n, ast.Attribute)}
    assert "storage" not in reached, "the mode is the driver's to apply"
    calls = {n.func.attr for n in ast.walk(body) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not calls & {"put", "put_bytes", "commit", "delete"}


def test_the_shared_modules_of_the_contract_import_no_engine() -> None:
    for name in ("kind", "drive", "bridge", "registry", "ports"):
        text = (SRC / "connectors" / f"{name}.py").read_text()
        assert "import cocoindex" not in text and "from cocoindex" not in text


@pytest.mark.parametrize("kind", sorted(RASTERS))
def test_a_raster_kind_lists_nothing_yet(kind: str) -> None:
    options = {"tile": "{lat}{lon}.tif"} if kind == "cog_grid" else {}
    built = make(spec(kind, "https://x.test/r", **options))
    with pytest.raises(ChangedShapeError, match="captured as windows"):
        list(built.units(Getter(cast("HttpClient", Unused()))))
    assert built.traits.storage == (Storage.REFERENCE, Storage.NEVER)


# -- the rebuild does not use the frozen pipeline's bridge --------------------------------------------------------

FROZEN = ("pages", "decode", "probe", "count", "row_key", "state", "cache", "max_pages", "get", "kind")


def test_landing_runner_harness_and_the_kinds_do_not_import_the_bridge() -> None:
    modules = [p for package in ("landing", "runner", "harness") for p in (SRC / package).rglob("*.py")]
    modules += [Path(inspect.getfile(cls)) for cls in registry.registered().values()]
    for path in modules:
        assert "connectors.bridge" not in path.read_text(), path


@pytest.mark.parametrize("limit", [None, 1], ids=["whole", "sample"])
@BY_NAME
def test_a_source_is_landed_and_parsed_without_the_bridge(
    case: Case, limit: int | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(_: object) -> None:
        raise AssertionError("the frozen pipeline's interface was used on a kind")

    for name in FROZEN:
        monkeypatch.setattr(Bridged, name, property(refused))
    served = cast("HttpClient", case.serve())

    async def go() -> None:
        raw = StoreRaw(FsFiles(f"file://{tmp_path}"))
        none = cast("Any", None)
        live = adapter_of(case.spec, served, none, limit=limit, resume=tmp_path / "resume")
        await live.probe()
        snapshot = await land(live, raw)
        stored = [(u, await raw.open(case.spec.source_id, u)) for u in snapshot.stored]
        assert adapter_of(case.spec, cast("HttpClient", Down()), none, limit=limit).parse(stored)
        assert isinstance(live.state, Mapping) and isinstance(live.left_out, Mapping)

    asyncio.run(go())


# -- the settings every source has (task 1.2) --------------------------------------------------------------------

MODES: dict[str, tuple[Storage, ...]] = {
    **{k: (Storage.KEEP, Storage.NEVER) for k in ("arcgis", "wfs", "ogc_api", "ckan")},
    "file": (Storage.KEEP, Storage.REFERENCE, Storage.NEVER),
    "ckan_files": (Storage.KEEP,),
    **{k: (Storage.REFERENCE, Storage.NEVER) for k in RASTERS | SERVICES},
}
NEEDS: dict[str, dict[str, Any]] = {  # what a kind cannot be built without
    "ckan": {"fields": {"record": {}, "file": {}}},
    "ckan_files": {"from": "xx_source"},
    "cog_grid": {"tile": "{lat}{lon}.tif"},
    "file": {"format": "csv"},
    "wfs": {"type_name": "a:b"},
}


def entry(kind: str, **settings: Any) -> dict[str, Any]:
    base = {"source_id": "xx_yy_z", "kind": kind, "url": "https://x.test/a", "country": "xx"}
    return {**base, "options": NEEDS.get(kind, {}), **settings}


@pytest.mark.parametrize(("here", "there"), [(Storage, ContractStorage), (Part, ContractPart)], ids=["storage", "part"])
def test_a_repeated_name_is_the_contracts_own(here: type[StrEnum], there: type[StrEnum]) -> None:
    """Every member, name and value, in order: a member added on either side fails."""
    assert [(m.name, m.value) for m in here] == [(m.name, m.value) for m in there]


def test_every_enum_of_the_mirror_is_compared() -> None:
    declared = {name for name, value in vars(mirrored).items() if isinstance(value, type) and value is not StrEnum}
    assert declared - {"annotations"} == {"Storage", "Part"}


def test_the_live_packages_name_no_contract() -> None:
    for package in ("connectors", "sources"):
        for path in (SRC / package).rglob("*.py"):
            assert "minetl.contracts" not in path.read_text(), path


def test_only_the_connectors_read_the_mirror() -> None:
    for path in SRC.rglob("*.py"):
        if path.relative_to(SRC).parts[0] not in ("connectors", "sources"):
            assert "mirrored" not in path.read_text(), path


def test_every_kind_states_its_storage_modes_the_first_its_default() -> None:
    assert {kind: registry.traits(kind).storage for kind in registry.kinds()} == MODES


@pytest.mark.parametrize("kind", sorted(MODES))
def test_an_entry_of_every_kind_refuses_what_is_unknown(kind: str) -> None:
    assert SourceEntry.model_validate(entry(kind, backoff={"timeout_s": 5}, limits={"buffer_units": 1}))
    for bad in (
        {"storage": "somewhere"},
        {"backoff": {"no_such_setting": 1}},
        {"limits": {"no_such_setting": 1}},
    ):
        with pytest.raises(ValidationError):
            SourceEntry.model_validate(entry(kind, **bad))
    for mode in Storage:
        if mode in MODES[kind]:
            assert SourceEntry.model_validate(entry(kind, storage=mode.value)).spec.storage is mode
        else:
            with pytest.raises(ValidationError, match="does not support storage"):
                SourceEntry.model_validate(entry(kind, storage=mode.value))
            with pytest.raises(OptionsError, match="does not support storage"):
                make(spec(kind, "https://x.test/a", **NEEDS.get(kind, {})).model_copy(update={"storage": mode}))


def test_an_entry_keeps_its_descriptive_keys_and_its_settings_reach_the_spec() -> None:
    read = SourceEntry.model_validate(entry("file", title="t", cadence="one-off (2012)", backoff={"attempts": 2}))
    assert (read.spec.cadence, read.spec.backoff.attempts) == ("one-off (2012)", 2)


def _undescribed(schema: Mapping[str, Any]) -> list[str]:
    models = [schema, *cast("Mapping[str, Mapping[str, Any]]", schema.get("$defs", {})).values()]
    return [
        f"{model.get('title')}.{name}"
        for model in models
        for name, field in cast("Mapping[str, Mapping[str, Any]]", model.get("properties", {})).items()
        if not field.get("description")
    ]


@pytest.mark.parametrize("kind", sorted(MODES))
def test_the_schema_of_a_kind_describes_every_option(kind: str) -> None:
    assert not _undescribed(registry.options_model(kind).model_json_schema())
