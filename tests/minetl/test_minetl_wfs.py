"""The wfs connector against a fake GeoServer, and the file connector's zip and position options."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
# (shapely and pyarrow ship partial types)
import io
import json
import urllib.parse
import zipfile
from collections.abc import Mapping, Sequence
from typing import Any

import pytest
import shapely
from test_minetl_http import Reply, Script, client, http_error

from minetl.connectors import registry
from minetl.connectors.file import FileConnector
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page
from minetl.connectors.wfs import WfsConnector
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HostStats, HttpResponse, Validators

URL = "https://example.test/geoserver/wfs"


def feature(n: int, **props: Any) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": f"mines.{n}",
        "geometry": {"type": "Point", "coordinates": [140.0 + n / 100, -30.0]},
        "properties": {"no": n, "name": f"Mine {n}", "depth": n * 1.5 if n % 2 else n, **props},
    }


class FakeWfs:
    """Implements `core.http.HttpClient`; records the requests, serves `features` by `startIndex` and `count`."""

    def __init__(self, n: int = 5) -> None:
        self.features = [feature(i) for i in range(1, n + 1)]
        self.requests: list[dict[str, Any]] = []
        self.fail: list[Exception] = []
        self.body_override: bytes | None = None
        self.capabilities = b""  # what `GetCapabilities` answers; empty: nothing that can be read
        self.capability_requests = 0
        self.states_crs = True

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        retries: int | None = None,
        max_bytes: int | None = None,
        alternates: Sequence[str] = (),
        **_: Any,
    ) -> HttpResponse:
        p = dict(params or {})
        if p.get("request") == "GetCapabilities":
            self.capability_requests += 1
            return HttpResponse(200, {}, self.capabilities)
        self.requests.append(p)
        if p.get("resultType") == "hits":
            return HttpResponse(
                200, {}, f'<wfs:FeatureCollection numberMatched="{len(self.features)}" numberReturned="0"/>'.encode()
            )
        if self.fail:
            raise self.fail.pop(0)
        if self.body_override is not None:
            return HttpResponse(200, {}, self.body_override)
        start, count = int(p["startIndex"]), int(p["count"])
        page = self.features[start : start + count]
        body: dict[str, Any] = {"type": "FeatureCollection", "features": page, "numberMatched": len(self.features)}
        if self.states_crs and "srsName" in p:  # as GeoServer does
            body["crs"] = {"type": "name", "properties": {"name": p["srsName"]}}
        return HttpResponse(200, {}, json.dumps(body).encode())

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        raise AssertionError("no POST")

    def stats(self) -> Mapping[str, HostStats]:
        return {}


def build(fake: FakeWfs, **options: Any) -> WfsConnector:
    spec = ConnectorSpec(
        source_id="au_test_wfs",
        kind="wfs",
        url=URL,
        crs="EPSG:4283",
        options={"type_name": "mines:all", "page_size": 2, "min_page_size": 1, "sort_by": "no", **options},
    )
    c = registry.build(spec, ConnectorContext(http=fake, staging=None))  # type: ignore[arg-type]
    assert isinstance(c, WfsConnector)
    return c


def test_pages_follow_start_index_in_order_and_ask_for_json_in_the_catalogue_crs() -> None:
    fake = FakeWfs(5)
    pages = list(build(fake).pages())
    assert [len(json.loads(p.body)["features"]) for p in pages] == [2, 2, 1]
    asked = [r for r in fake.requests if "startIndex" in r]
    assert [r["startIndex"] for r in asked] == [0, 2, 4]
    assert {r["outputFormat"] for r in asked} == {"application/json"} and {r["srsName"] for r in asked} == {"EPSG:4283"}
    assert {r["sortBy"] for r in asked} == {"no"} and {r["typeNames"] for r in asked} == {"mines:all"}


def test_the_probe_is_the_hit_count_and_is_weak() -> None:
    probe = build(FakeWfs(5)).probe()
    assert probe.fingerprint == "type=mines:all;count=5" and probe.strong is False


def test_a_cql_filter_is_sent_on_hits_and_pages() -> None:
    fake = FakeWfs(2)
    c = build(fake, cql_filter="STATE='ACT'")
    c.probe()
    list(c.pages())
    assert all(r["cql_filter"] == "STATE='ACT'" for r in fake.requests)


def test_a_transient_failure_halves_the_page() -> None:
    fake = FakeWfs(4)
    fake.fail = [TransientError("504")]
    c = build(fake, page_size=4)
    c._log = lambda _m: None
    assert [len(json.loads(p.body)["features"]) for p in c.pages()] == [2, 2]


def test_an_exception_report_is_not_data() -> None:
    fake = FakeWfs(2)
    fake.body_override = b'<?xml version="1.0"?><ows:ExceptionReport/>'
    with pytest.raises(ChangedShapeError):
        list(build(fake).pages())


def test_decode_types_columns_by_value_keeps_the_feature_id_and_writes_wkb() -> None:
    fake = FakeWfs(3)
    c = build(fake)
    table = c.decode(c.pages())["data"]
    assert table.column_names == ["feature_id", "no", "name", "depth", "geometry_wkb"]
    assert [str(f.type) for f in table.schema] == ["string", "int64", "string", "double", "binary"]
    assert table["feature_id"].to_pylist() == ["mines.1", "mines.2", "mines.3"]
    assert shapely.from_wkb(table["geometry_wkb"][0].as_py()).x == pytest.approx(140.01)
    assert c.row_key("data") == "feature_id"


def test_a_column_of_two_kinds_of_value_is_a_changed_shape() -> None:
    fake = FakeWfs(2)
    fake.features[1]["properties"]["name"] = 7
    c = build(fake)
    with pytest.raises(ChangedShapeError):
        c.decode(c.pages())


def test_a_feature_id_served_twice_is_refused() -> None:
    fake = FakeWfs(2)
    fake.features[1]["id"] = "mines.1"
    c = build(fake)
    with pytest.raises(ChangedShapeError):
        c.decode(c.pages())


def test_unknown_options_are_refused() -> None:
    with pytest.raises(ChangedShapeError):
        build(FakeWfs(1), layers=["1"])


# -- file: zip member and position -------------------------------------------------------------------------------------

CSV = "ID,E,N,Z,LON,LAT\n1,689906,7460097,53,,\n2,441251,7830729,53,,\n3,,,,,\n"


def file_connector(**options: Any) -> FileConnector:
    spec = ConnectorSpec(
        source_id="au_test_file", kind="file", url=URL, crs="EPSG:4283", options={"format": "csv", **options}
    )
    c = registry.build(spec, ConnectorContext(http=None, staging=None))  # type: ignore[arg-type]
    assert isinstance(c, FileConnector)
    return c


def zipped(name: str, text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo(name), text)  # a fixed time: the same content is the same bytes
    return buf.getvalue()


def test_a_zip_member_is_read_and_a_grid_position_becomes_geometry_in_the_catalogue_crs() -> None:
    c = file_connector(
        archive="zip", member="a/b.csv", position={"easting": "E", "northing": "N", "zone": "Z", "epsg_base": 28300}
    )
    table = c.decode([Page(index=0, body=zipped("a/b.csv", CSV), media_type="application/zip")])["data"]
    assert table.num_rows == 3 and table.column_names[-1] == "geometry_wkb"
    first = shapely.from_wkb(table["geometry_wkb"][0].as_py())
    assert first.x == pytest.approx(136.852, abs=0.001) and first.y == pytest.approx(-22.957, abs=0.001)
    assert table["geometry_wkb"][2].as_py() is None, "a row with no coordinates has no position, never a guessed one"


def test_a_missing_member_and_a_half_declared_archive_are_refused() -> None:
    c = file_connector(archive="zip", member="x.csv")
    with pytest.raises(ChangedShapeError):
        c.decode([Page(index=0, body=zipped("other.csv", CSV), media_type="application/zip")])
    with pytest.raises(ChangedShapeError):
        file_connector(archive="zip")


def test_lon_and_lat_columns_become_geometry() -> None:
    c = file_connector(position={"lon": "LON", "lat": "LAT"})
    body = b"ID,LON,LAT\n1,120.5,-26.5\n2,,\n"
    table = c.decode([Page(index=0, body=body, media_type="text/csv")])["data"]
    assert shapely.from_wkb(table["geometry_wkb"][0].as_py()).x == 120.5 and table["geometry_wkb"][1].as_py() is None


def test_the_entry_names_the_services_geojson_format() -> None:
    own, default = FakeWfs(), FakeWfs()
    list(build(own, output_format="application/geo+json").pages())
    list(build(default).pages())
    assert {r["outputFormat"] for r in own.requests} == {"application/geo+json"}
    assert {r["outputFormat"] for r in default.requests} == {"application/json"}


def format_connector(**options: Any) -> FileConnector:
    spec = ConnectorSpec(source_id="ch_test_file", kind="file", url=URL, crs="EPSG:2056", options=options)
    c = registry.build(spec, ConnectorContext(http=FakeWfs(), staging=None))  # type: ignore[arg-type]
    assert isinstance(c, FileConnector)
    return c


def decoded(connector: FileConnector, body: bytes) -> dict[str, list[Any]]:
    return connector.decode([Page(index=0, body=body, media_type="")])["data"].to_pydict()


def test_a_csv_is_split_on_the_delimiter_the_entry_names() -> None:
    body = b"ID;Name\n1;Pit, north\n"
    assert decoded(format_connector(format="csv", delimiter=";"), body) == {"ID": ["1"], "Name": ["Pit, north"]}


def geojson(crs: str, *features: dict[str, Any]) -> bytes:
    named = {"type": "name", "properties": {"name": crs}}
    return json.dumps({"type": "FeatureCollection", "crs": named, "features": list(features)}).encode()


def test_a_geojson_file_keeps_its_ids_as_served_and_needs_none() -> None:
    point = {"type": "Point", "coordinates": [2600000.5, 1200000.0]}
    rows = [{"type": "Feature", "properties": {"n": "first"}, "geometry": point}]
    rows += [{"type": "Feature", "id": 7, "properties": {"n": n}, "geometry": None} for n in ("second", "third")]
    table = decoded(format_connector(format="geojson"), geojson("urn:ogc:def:crs:EPSG::2056", *rows))
    assert table["feature_id"] == ["7", "7", None] and table["n"] == ["second", "third", "first"]
    kept: Any = shapely.from_wkb(table["geometry_wkb"][2])
    assert (kept.x, kept.y) == (2600000.5, 1200000.0), "not reprojected"


@pytest.mark.parametrize("body", [geojson("urn:ogc:def:crs:OGC:1.3:CRS84"), b'{"type": "Feature"}', b"<html>"])
def test_a_geojson_file_in_another_crs_or_shape_is_refused(body: bytes) -> None:
    with pytest.raises(ChangedShapeError):
        decoded(format_connector(format="geojson"), body)


def test_a_500_on_the_first_page_is_asked_three_times_in_all_and_then_fails() -> None:
    hits = Reply(body=b'<wfs:FeatureCollection numberMatched="9"/>')
    capabilities = Reply(body=b"<WFS_Capabilities/>")  # asked once, before the first page: no format is named
    script = Script(hits, capabilities, http_error(500), http_error(500), http_error(500))
    spec = ConnectorSpec(source_id="gl_test_wfs", kind="wfs", url=URL, options={"type_name": "a:b"})
    connector = registry.build(spec, ConnectorContext(http=client(script, []), staging=None))  # type: ignore[arg-type]
    assert connector.count() == 9
    with pytest.raises(TransientError, match="HTTP 500"):
        list(connector.pages())
    asked = [dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.full_url).query)) for r in script.seen]
    assert [q.get("count") for q in asked] == [None, None, "2000", "2000", "1000"]
