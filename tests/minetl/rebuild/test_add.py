"""`add` drafts a source's entry and mapping from a fake publisher's answers, proves them with `check`, and writes
nothing into the catalogue. Every response here is made by hand."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyogrio and pyarrow ship partial types)
import hashlib
import io
import json
import tempfile
import urllib.parse
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
import shapely
import yaml
from typer.testing import CliRunner

from minetl.core.errors import RefusedError, UpstreamError
from minetl.core.http import HttpResponse
from minetl.landing.connector import adapter_of
from minetl.landing.ports import PLAIN
from minetl.producers.statement import statement_rows
from minetl.publish.stores import LocalObjectStore
from minetl.runner.__main__ import app
from minetl.runner.add import add, kind_of_address
from minetl.runner.discover import catalogued
from minetl.runner.probe import FILE, note_outcome
from minetl.sources.catalogue import load_entry
from minetl.sources.crosswalk import Vocabularies
from rebuild.serving import commands_over
from rebuild.test_adapter_ows import BODIES as CAPABILITIES
from rebuild.test_adapter_stac import ROOT, Releases

CATALOG = Path(__file__).parents[3] / "catalog"
ARC = "https://gis.agency.test/arcgis/rest/services/Geo/Base/MapServer"
WFS = "https://w.test/geoserver/ows"
OGC = "https://o.test/api"
CKAN = "https://data.ckan.test"
Route = Callable[[str, dict[str, str]], Any]


class Publisher:
    """Answers by address and query, whether the query came in the URL or beside it."""

    def __init__(self, route: Route) -> None:
        self.route, self.asked = route, list[str]()

    def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
        address, _, query = url.partition("?")
        asked = dict(urllib.parse.parse_qsl(query)) | {k: str(v) for k, v in (params or {}).items()}
        self.asked.append(url)
        answer = self.route(address, asked)
        if isinstance(answer, Exception):
            raise answer
        body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        if to := kw.get("to"):
            to.write_bytes(body)
            return HttpResponse(200, {}, b"")
        return HttpResponse(200, {}, body)


def _arcgis(address: str, query: dict[str, str]) -> Any:
    fields = [
        {"name": "OBJECTID", "type": "esriFieldTypeOID"},
        {"name": "NAME", "type": "esriFieldTypeString"},
        {"name": "COMMODITY", "type": "esriFieldTypeString"},
        {"name": "SHIRE", "type": "esriFieldTypeString"},
    ]
    layer = {
        "id": 0,
        "name": "Mines",
        "type": "Feature Layer",
        "geometryType": "esriGeometryPoint",
        "objectIdField": "OBJECTID",
        "maxRecordCount": 1000,
        "description": "<p>Mines of the agency.</p>",
        "extent": {"spatialReference": {"wkid": 4283}},
        "fields": fields,
    }
    if address == f"{ARC}/layers":
        return {"layers": [layer, layer | {"id": 1, "name": "Roads"}]}
    if address in (f"{ARC}/0", f"{ARC}/1"):
        return layer
    if query.get("returnCountOnly"):
        return {"count": 1}
    attributes = {"OBJECTID": 1, "NAME": "Big Hole", "COMMODITY": "Gold", "SHIRE": "North"}
    return {"features": [{"attributes": attributes, "geometry": {"x": 151.0, "y": -27.0}}]}


def _wfs(address: str, query: dict[str, str]) -> Any:
    if query.get("request") == "GetCapabilities":
        return (
            b'<wfs:WFS_Capabilities xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ows="http://www.opengis.net/ows/1.1">'
            b"<ows:ServiceProvider><ows:ProviderName>Geological Survey</ows:ProviderName></ows:ServiceProvider>"
            b'<ows:OperationsMetadata><ows:Constraint name="CountDefault"><ows:DefaultValue>500</ows:DefaultValue>'
            b"</ows:Constraint></ows:OperationsMetadata><wfs:FeatureTypeList><wfs:FeatureType>"
            b"<wfs:Name>a:mines</wfs:Name><wfs:Title>Mines</wfs:Title><wfs:Abstract>Known mines.</wfs:Abstract>"
            b"<wfs:DefaultCRS>urn:ogc:def:crs:EPSG::4283</wfs:DefaultCRS></wfs:FeatureType></wfs:FeatureTypeList>"
            b"</wfs:WFS_Capabilities>"
        )
    if query.get("resultType") == "hits":
        return b'<wfs:FeatureCollection numberMatched="1"/>'
    feature = {
        "type": "Feature",
        "id": "mines.1",
        "geometry": {"type": "Point", "coordinates": [151, -27]},
        "properties": {"gid": 1, "name": "Big Hole"},
    }
    return {"type": "FeatureCollection", "numberMatched": 1, "features": [feature]}


def _ogc(address: str, query: dict[str, str]) -> Any:
    if address == f"{OGC}/collections":
        return {"collections": [{"id": "mines", "title": "Mines", "description": "Known mines."}]}
    feature = {
        "type": "Feature",
        "id": 1,
        "geometry": {"type": "Point", "coordinates": [151, -27]},
        "properties": {"name": "Big Hole"},
    }
    return {"type": "FeatureCollection", "numberMatched": 1, "features": [feature]}


def _ckan(address: str, query: dict[str, str]) -> Any:
    record = {
        "id": "1f",
        "name": "mine-plans",
        "title": "Mine plans",
        "notes": "Plans of old mines.",
        "license_title": "CC BY 4.0",
        "organization": {"title": "Department of Mines"},
        "metadata_modified": "2026-01-02T00:00:00",
        "resources": [{"id": "r1", "name": "plans", "format": "PDF", "url": f"{CKAN}/plans.pdf"}],
    }
    if address.endswith("package_show"):
        return {"success": True, "result": record}
    found = [] if query.get("rows") == "0" else [record]
    return {"success": True, "result": {"count": 1, "results": found}}


def _add(tmp_path: Path, url: str, server: Publisher, licence: str = "CC-BY-4.0", **kw: Any) -> tuple[list[str], int]:
    staging = LocalObjectStore(tmp_path / "staged")
    return add(url, licence, cast("Any", server), tmp_path / "work", CATALOG, staging, **kw)


def _drafted(tmp_path: Path) -> tuple[str, dict[str, Any], Path]:
    """(id, entry, its folder) of the one draft, loaded through the catalogue's own loader."""
    [folder] = (tmp_path / "work" / "add").iterdir()
    [(sid, entry)] = yaml.safe_load((folder / "entry.yaml").read_text()).items()
    trial = tmp_path / "loaded"
    (trial / "sources").mkdir(parents=True)
    (trial / "sources" / "a.yaml").write_text((folder / "entry.yaml").read_text())
    loaded = load_entry(trial, sid)
    assert (loaded.kind, loaded.url, loaded.crs) == (entry["kind"], entry["url"], entry.get("crs"))
    return sid, entry, folder


def _tree() -> str:
    seen = hashlib.sha256()
    for path in sorted(CATALOG.rglob("*")):
        if path.is_file():
            seen.update(f"{path}\n".encode() + path.read_bytes())
    return seen.hexdigest()


def test_an_arcgis_layer_is_drafted_with_every_inferred_value_and_passes_check(tmp_path: Path) -> None:
    before = _tree()
    lines, code = _add(tmp_path, f"{ARC}/0", Publisher(_arcgis))
    assert code == 0, lines
    sid, entry, folder = _drafted(tmp_path)
    assert (sid, entry["kind"], entry["native_id"], entry["crs"]) == (
        "xx_agency_mines",
        "arcgis",
        "OBJECTID",
        "EPSG:4283",
    )
    assert entry["options"] == {"page_size": 1000}
    assert (entry["title"], entry["summary"], entry["licence"]) == ("Mines", "Mines of the agency.", "CC-BY-4.0")
    assert "Change marker: weak (a count)" in entry["note"] and "not_filled" not in entry
    assert any(line.startswith("check: xx_agency_mines: ok rows=1") for line in lines)
    assert any("rung 1 of D83" in line for line in lines)
    assert any(line.startswith("next: ") and "catalog/sources/xx.yaml" in line for line in lines)
    assert "not stated: language" in lines and "guessed: country, cadence, publisher" in lines
    assert (folder / "mapping.yaml").is_file() and _tree() == before


def test_name_commodity_and_geometry_get_suggestions_and_the_rest_are_listed(tmp_path: Path) -> None:
    lines, code = _add(tmp_path, f"{ARC}/0", Publisher(_arcgis))
    assert code == 0, lines
    sid, _, folder = _drafted(tmp_path)
    text = (folder / "mapping.yaml").read_text()
    mapping = yaml.safe_load(text)
    table = mapping["tables"]["data"]
    assert set(table["columns"]) == {"OBJECTID", "NAME", "COMMODITY", "geometry_wkb"}
    assert [line.split(":")[1].split(" -> ")[0].strip() for line in lines if line.startswith("suggested:")] == [
        "data.NAME",
        "data.COMMODITY",
        "data.geometry_wkb",
    ]
    assert "no suggestion: data.SHIRE" in lines
    inside = text.split("    row:")[1].splitlines()
    assert all(line.endswith("# suggested") for line in inside if line and line.strip() != "columns:")

    # the draft is a mapping the interpreter reads: statements come out of the rows `check` parsed
    trial = tmp_path / "loaded"
    entry = load_entry(trial, sid)
    adapter = adapter_of(entry.spec, cast("Any", Publisher(_arcgis)), LocalObjectStore(tmp_path / "s"), limit=1)
    rows = statement_rows(
        _parsed(adapter), entry, mapping, retrieved_at=datetime(2026, 1, 1, tzinfo=UTC), vocabs=Vocabularies(CATALOG)
    )["statement"]
    assert {"name", "commodity", "position"} <= set(rows["attribute"].to_pylist())


def _parsed(adapter: Any) -> Any:
    import asyncio

    from minetl.landing.ports import UnitRecord

    async def read() -> Any:
        bodies = []
        async for u in adapter.units(PLAIN):
            body = b"".join([c async for c in adapter.fetch(u)])
            record = UnitRecord(
                u.unit_id, "", len(body), "landed", u.resource, u.table, u.media_type, "json", u.part, u.index
            )
            bodies.append((record, body))
        return adapter.parse(bodies)

    return asyncio.run(read())


@pytest.mark.parametrize(
    ("url", "layer", "route", "kind", "extra"),
    [
        (WFS, "a:mines", _wfs, "wfs", {"options": {"type_name": "a:mines", "page_size": 500}, "crs": "EPSG:4283"}),
        (f"{OGC}/collections/mines", None, _ogc, "ogc_api", {"summary": "Known mines."}),
        (f"{CKAN}/dataset/mine-plans", None, _ckan, "ckan", {"native_id": "name", "summary": "Plans of old mines."}),
    ],
)
def test_each_kind_of_server_is_recognised_drafted_and_checked(
    tmp_path: Path, url: str, layer: str | None, route: Route, kind: str, extra: dict[str, Any]
) -> None:
    lines, code = _add(tmp_path, url, Publisher(route), "not stated", layer=layer)
    assert code == 0, lines
    _, entry, folder = _drafted(tmp_path)
    assert f"kind: {kind}" in lines and (entry["kind"], entry["licence"]) == (kind, "not stated")
    assert {k: entry[k] for k in extra} == extra
    assert (folder / "mapping.yaml").is_file() == (kind != "ckan")


def test_a_value_not_found_is_left_out_and_named(tmp_path: Path) -> None:
    lines, code = _add(tmp_path, WFS, Publisher(_wfs), layer="a:mines")
    assert code == 0, lines
    _, entry, _ = _drafted(tmp_path)
    assert "native_id" not in entry and "licence_statement" not in entry
    assert "not stated: native_id, language" in lines and "possible key, not written: gid" in lines
    assert any("no key column" in line for line in lines)


def test_a_server_is_listed_until_a_layer_is_named(tmp_path: Path) -> None:
    lines, code = _add(tmp_path, ARC, Publisher(_arcgis))
    assert code == 0 and lines[-1] == "layers=2; name one with --layer <name or number>"
    assert any(line.startswith("  Roads | Point") for line in lines)
    assert not (tmp_path / "work" / "add").exists()
    lines, code = _add(tmp_path, ARC, Publisher(_arcgis), layer="1")
    assert code == 0, lines
    assert _drafted(tmp_path)[0] == "xx_agency_roads"


@pytest.mark.parametrize(
    ("url", "body", "kind"),
    [
        ("https://m.test/report.pdf", b"", "pdf"),
        ("https://m.test/mines", b"<!DOCTYPE html><html></html>", "html"),
        ("https://m.test/arcgis/rest/services/A/ImageServer", b"", "arcgis_image"),
    ],
)
def test_a_kind_with_no_connector_is_named_and_nothing_is_written(
    tmp_path: Path, url: str, body: bytes, kind: str
) -> None:
    lines, code = _add(tmp_path, url, Publisher(lambda a, q: body))
    assert code == 1 and lines[0].startswith(f"kind: {kind};")
    assert not (tmp_path / "work" / "add").exists()


@pytest.mark.parametrize("url", [f"{ARC}/0", WFS, f"{CKAN}/dataset/mine-plans", "https://f.test/mines.csv"])
def test_a_refusal_is_reported_and_the_host_is_asked_nothing_more(tmp_path: Path, url: str) -> None:
    server = Publisher(lambda address, query: RefusedError("403"))
    lines, code = _add(tmp_path, url, server)
    assert code == 1 and len(server.asked) == 1, lines
    assert any("rung 1 of D83" in line and "was refused" in line for line in lines)
    assert not (tmp_path / "work" / "add").exists()


def test_a_failing_check_prints_its_class_and_leaves_the_catalogue_alone(tmp_path: Path) -> None:
    def route(address: str, query: dict[str, str]) -> Any:
        if address.endswith("/query") and not query.get("returnCountOnly"):
            return UpstreamError("HTTP 404", status=404)
        return _arcgis(address, query)

    before = _tree()
    lines, code = _add(tmp_path, f"{ARC}/0", Publisher(route))
    assert code == 1 and any(line.startswith("check: xx_agency_mines: changed_shape") for line in lines), lines
    assert lines[-1] == "next: fix the draft; it did not pass `check`" and _tree() == before


def test_a_layer_the_catalogue_reads_is_not_drafted_again(tmp_path: Path) -> None:
    _, reads = catalogued(CATALOG)
    (address, _), sid = next((k, v) for k, v in reads.items() if "/MapServer/" in k[0])
    service, number = address.rsplit("/", 1)

    def route(asked: str, query: dict[str, str]) -> Any:
        layer = {"id": int(number), "name": "Mines", "type": "Feature Layer"}
        return {"layers": [layer]} if asked.endswith("/layers") else {"count": 1}

    lines, code = _add(tmp_path, f"https://{service}/{number}", Publisher(route))
    assert code == 1 and lines[-1] == f"already in the catalogue as {sid}; nothing drafted", lines


def test_a_geojson_file_is_fetched_once_and_its_crs_is_not_invented(tmp_path: Path) -> None:
    feature = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [151, -27]}, "properties": {"Name": "A"}}
    server = Publisher(lambda a, q: {"type": "FeatureCollection", "features": [feature]})
    lines, code = _add(tmp_path, "https://f.test/open/mines.geojson", server)
    assert code == 0 and len(server.asked) == 1, lines
    _, entry, folder = _drafted(tmp_path)
    assert (entry["kind"], entry["options"], entry.get("crs")) == ("file", {"format": "geojson"}, None)
    table = yaml.safe_load((folder / "mapping.yaml").read_text())["tables"]["data"]
    assert table["columns"]["geometry_wkb"]["crs"] == "EPSG:4326"
    assert any(line.startswith("mapping crs: EPSG:4326") for line in lines)


def test_a_csv_delimiter_is_written(tmp_path: Path) -> None:
    server = Publisher(lambda a, q: b"mine_name;status\nA;open\n")
    lines, code = _add(tmp_path, "https://f.test/mines.csv", server)
    assert code == 0, lines
    assert _drafted(tmp_path)[1]["options"] == {"format": "csv", "delimiter": ";"}
    assert "suggested: data.mine_name -> name" in lines and "suggested: data.status -> status_raw" in lines


def test_a_zipped_shapefile_gives_the_crs_it_states(tmp_path: Path) -> None:
    from pyogrio.raw import write

    with tempfile.TemporaryDirectory() as folder:
        write(
            str(Path(folder) / "mines.shp"),
            geometry=np.array([bytes(shapely.to_wkb(shapely.Point(151, -27)))], dtype=object),
            field_data=[np.array(["A"], dtype=object)],
            fields=["name"],
            driver="ESRI Shapefile",
            geometry_type="Point",
            crs="EPSG:4283",
        )
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            for part in Path(folder).iterdir():
                z.write(part, part.name)
    server = Publisher(lambda a, q: packed.getvalue())
    lines, code = _add(tmp_path, "https://f.test/mines.zip", server)
    assert code == 0, lines
    _, entry, _ = _drafted(tmp_path)
    assert (entry["options"], entry["crs"]) == ({"format": "shapefile", "archive": "zip"}, "EPSG:4283")


def test_an_address_alone_names_the_kind_where_it_can() -> None:
    assert [kind_of_address(u) for u in (f"{ARC}/0", WFS, OGC, f"{CKAN}/dataset/x/resource/y/download/m.csv")] == [
        "arcgis",
        "wfs",
        None,
        "file",
    ]


@pytest.mark.parametrize(
    ("url", "kind", "options"),
    [
        ("https://m.test/a/WMTS/1.0.0/WMTSCapabilities.xml", "wmts", {}),
        ("https://m.test/geoserver/wms?service=WMS&layers=sites", "wms", {"layers": ["sites"]}),
        ("https://m.test/mines", "wms", {}),  # told by the answer
        ("https://m.test/mines/map", "wmts", {}),
        ("https://m.test/stac/catalog.json", "stac", {}),
        ("https://m.test/mines/releases", "stac", {}),
    ],
)
def test_a_service_or_catalogue_is_drafted_as_its_listing(
    tmp_path: Path, url: str, kind: str, options: dict[str, Any]
) -> None:
    catalogue = Releases().documents[ROOT]["links"][0] | {"rel": "item", "href": "./item.json"}
    stac = {**Releases().documents[ROOT], "links": [catalogue]}
    item = Releases().documents["https://x.test/stac/r1/places/x/r1-1.json"]

    def answer(address: str, query: dict[str, str]) -> Any:
        if kind != "stac":
            return CAPABILITIES[kind]
        return item if address.endswith("item.json") else stac

    lines, code = _add(tmp_path, url, Publisher(answer))
    assert code == 0, lines
    _, entry, folder = _drafted(tmp_path)
    assert (entry["kind"], entry.get("options", {}), entry["url"]) == (kind, options, url)
    assert "no mapping: what it lists is read without one" in lines and not (folder / "mapping.yaml").exists()


def _command(tmp_path: Path, url: str) -> tuple[int, str]:
    args = ["add", url, "--licence", "CC-BY-4.0", "--catalog", str(CATALOG), "--work", str(tmp_path / "work")]
    done = CliRunner().invoke(app, args)
    return done.exit_code, done.output


def _refused(url: str) -> bytes:
    raise RefusedError("HTTP 403 in the browser")


@pytest.mark.parametrize("url", [f"{ARC}/0", "https://f.test/mines.csv", ROOT], ids=["server", "file", "listing"])
def test_the_command_asks_nothing_of_a_resting_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    opener, session = commands_over(monkeypatch, tmp_path, _refused)
    for _ in range(3):
        note_outcome(url, tmp_path / "work", datetime.now(UTC), is_ok=False)
    code, output = _command(tmp_path, url)
    assert code == 1 and "failed 3 times in the last day" in output, output
    assert opener.asked == session.asked == []


def test_a_download_that_is_refused_is_remembered_for_its_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opener, session = commands_over(monkeypatch, tmp_path, _refused)
    said = [_command(tmp_path, "https://f.test/mines.csv")[1] for _ in range(4)]
    assert len(opener.asked) == len(session.asked) == 3, said
    assert "failed 3 times in the last day" in said[-1]


def test_the_command_goes_on_in_the_browser_when_the_plain_request_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publisher = Publisher(_arcgis)
    opener, session = commands_over(monkeypatch, tmp_path, lambda url: publisher.get(url).body)
    code, output = _command(tmp_path, f"{ARC}/0")
    assert code == 0 and "check: xx_agency_mines: ok rows=1" in output, output
    assert len(opener.asked) == 1 and len(session.asked) > 1


def test_a_host_that_refuses_the_check_of_a_draft_is_remembered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publisher = Publisher(_arcgis)

    def serve(url: str) -> bytes:
        return _refused(url) if "resultOffset" in url else publisher.get(url).body

    commands_over(monkeypatch, tmp_path, serve)
    code, output = _command(tmp_path, f"{ARC}/0")
    assert code == 1 and "refused" in output, output
    said = [json.loads(line)["ok"] for line in (tmp_path / "work" / FILE).read_text().splitlines()]
    assert said == [True, True, False]
