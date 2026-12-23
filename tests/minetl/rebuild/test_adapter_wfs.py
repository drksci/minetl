"""The wfs connector through the adapter contract, over the fake GeoServer."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from test_minetl_wfs import URL, FakeWfs, feature
from typer.testing import CliRunner

from minetl.connectors import registry
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.connector import ConnectorAdapter
from minetl.runner import __main__ as cli
from minetl.runner.discover import check_draft
from rebuild.serving import Down, parsed_from_store

SOURCE = "au_test_wfs"


def make_connector(http: HttpClient) -> Connector:
    spec = ConnectorSpec(
        source_id=SOURCE,
        kind="wfs",
        url=URL,
        crs="EPSG:4283",
        options={"type_name": "mines:all", "page_size": 2, "min_page_size": 1, "sort_by": "no"},
    )
    return registry.build(spec, ConnectorContext(http=http, staging=None))  # type: ignore[arg-type]


def adapter(fake: object) -> ConnectorAdapter:
    return ConnectorAdapter(SOURCE, make_connector, cast("HttpClient", fake))  # FakeWfs.get predates byte_range


def test_the_wfs_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(lambda: adapter(FakeWfs()), lambda: adapter(Down()), tmp_path, expect_columns=("name",))
    )


def test_stored_bodies_decode_to_what_the_connector_decodes(tmp_path: Path) -> None:
    connector = make_connector(cast("HttpClient", FakeWfs()))
    expected = connector.decode(list(connector.pages()))

    tables = parsed_from_store(adapter(FakeWfs()), adapter(Down()), tmp_path)
    assert set(tables) == set(expected) and all(tables[n].equals(expected[n]) for n in expected)


def test_a_sample_asks_for_one_page() -> None:
    fake = FakeWfs()
    spec = ConnectorSpec(source_id=SOURCE, kind="wfs", url=URL, options={"type_name": "mines:all", "page_size": 2})
    context = ConnectorContext(http=cast("HttpClient", fake), staging=None)  # type: ignore[arg-type]
    connector = registry.build(spec, context, limit=1)
    assert connector.decode(list(connector.pages()))["data"].num_rows == 1
    assert [p["startIndex"] for p in fake.requests if "startIndex" in p] == [0]


# -- recorded answers: the shapes a GeoServer and a MapServer give, the values invented -------------------------------

STAMP = "2026-01-01T00:00:00.000Z"


def page(features: list[dict[str, Any]] | None, matched: int | str = "unknown") -> bytes:
    """A GeoServer page. Its last one, past the end, has no `features` list at all."""
    body: dict[str, Any] = {"type": "FeatureCollection", "numberMatched": matched, "timeStamp": STAMP, "crs": None}
    if features is not None:
        body["features"] = features
    return json.dumps(body | {"numberReturned": len(features or [])}).encode()


def capabilities(*formats: str) -> bytes:
    values = "".join(f"<ows:Value>{f}</ows:Value>" for f in formats)
    return (
        '<?xml version="1.0"?><wfs:WFS_Capabilities version="2.0.0" xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:ows="http://www.opengis.net/ows/1.1"><ows:OperationsMetadata><ows:Operation name="GetFeature">'
        f'<ows:Parameter name="outputFormat"><ows:AllowedValues>{values}</ows:AllowedValues></ows:Parameter>'
        "</ows:Operation></ows:OperationsMetadata></wfs:WFS_Capabilities>"
    ).encode()


class Recorded:
    """Answers `GetFeature` by `startIndex` with a recorded page, `hits` with its count and capabilities as given."""

    def __init__(self, pages: Mapping[int, bytes], offered: bytes = b"", count: int | None = 2) -> None:
        self.pages, self.offered, self.count = pages, offered, count
        self.asked: list[dict[str, Any]] = []

    def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
        p = dict(params)
        self.asked.append(p)
        if p["request"] == "GetCapabilities":
            return HttpResponse(200, {}, self.offered)
        if p.get("resultType") == "hits":
            matched = "" if self.count is None else f' numberMatched="{self.count}"'
            return HttpResponse(200, {}, f"<FeatureCollection{matched}/>".encode())
        return HttpResponse(200, {}, self.pages[p["startIndex"]])


def two_pages(last: bytes | None = None) -> Recorded:
    return Recorded({0: page([feature(1), feature(2)]), 2: last or page(None)})


def recorded_adapter(http: object, **options: Any) -> ConnectorAdapter:
    spec = ConnectorSpec(
        source_id=SOURCE, kind="wfs", url=URL, options={"type_name": "mines:all", "page_size": 2, **options}
    )

    def build(client: HttpClient) -> Connector:
        return registry.build(spec, ConnectorContext(http=client, staging=None))  # type: ignore[arg-type]

    return ConnectorAdapter(SOURCE, build, cast("HttpClient", http))


def starts(http: Recorded) -> list[int]:
    return [p["startIndex"] for p in http.asked if "startIndex" in p]


def formats(http: Recorded) -> set[str]:
    return {p["outputFormat"] for p in http.asked if "outputFormat" in p}


def listed(http: Recorded, **options: Any) -> int:
    """Fetch and decode; the rows that came out."""
    connector = registry.build(
        ConnectorSpec(
            source_id=SOURCE, kind="wfs", url=URL, options={"type_name": "mines:all", "page_size": 2, **options}
        ),
        ConnectorContext(http=cast("HttpClient", http), staging=None),  # type: ignore[arg-type]
    )
    return connector.decode(list(connector.pages()))["data"].num_rows


def test_an_empty_last_page_with_no_features_list_ends_the_paging(tmp_path: Path) -> None:
    http = two_pages()
    assert listed(http) == 2 and starts(http) == [0, 2]
    asyncio.run(
        assert_adapter_contract(
            lambda: recorded_adapter(two_pages()),
            lambda: recorded_adapter(Down()),
            tmp_path,
            expect_columns=("name",),
        )
    )


def test_a_page_with_no_features_while_more_are_owed_is_a_changed_shape() -> None:
    with pytest.raises(ChangedShapeError, match="1 of 3 still owed"):
        listed(Recorded({0: page([feature(1), feature(2)], 3), 2: page(None)}))
    with pytest.raises(ChangedShapeError):
        listed(two_pages(b'<?xml version="1.0"?><ows:ExceptionReport/>'))
    with pytest.raises(ChangedShapeError):
        listed(two_pages(b'{"type": "Error", "message": "no"}'))


def catalogue(folder: Path) -> Path:
    (folder / "sources").mkdir(parents=True)
    (folder / "countries.yaml").write_text("AU:\n  name: Australia\n")
    entry = yaml.safe_load((Path(__file__).resolve().parents[3] / "catalog" / "sources" / "au.yaml").read_text())
    ours = entry["au_vic_minsite"] | {"url": URL, "options": {"type_name": "mines:all", "page_size": 2}}
    ours.pop("native_id")
    (folder / "sources" / "au.yaml").write_text(yaml.safe_dump({SOURCE: ours}))
    return folder


def test_check_reads_a_short_source_to_its_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = catalogue(tmp_path / "catalog")
    arguments = ["check", SOURCE, "--store", f"file://{tmp_path / 'store'}", "--catalog", str(folder)]

    def run(http: Recorded) -> int:
        def client(*_: object) -> Recorded:
            return http

        monkeypatch.setattr(cli, "_client", client)
        return CliRunner().invoke(cli.app, arguments).exit_code

    good = two_pages()
    assert run(good) == 0 and starts(good) == [0, 2]
    bad = two_pages(b"<html>no</html>")
    assert run(bad) == 1 and starts(bad) == [0, 2]
    large = Recorded({n: page([feature(n + 1), feature(n + 2)], 100) for n in range(0, 100, 2)}, count=100)
    assert run(large) == 0 and starts(large) == [0, 2], "a large source costs one page more, never all of it"
    drafted = two_pages()
    assert check_draft(folder, SOURCE, cast("HttpClient", drafted), None).result.is_ok  # type: ignore[arg-type]
    assert starts(drafted) == [0, 2]


MAPSERVER = "application/json; subtype=geojson"


def test_the_json_format_the_capabilities_list_is_asked_for_and_read(tmp_path: Path) -> None:
    def mapserver() -> Recorded:
        http = two_pages()
        http.offered = capabilities("text/xml; subtype=gml/3.2.1", MAPSERVER)
        return http

    http = mapserver()
    assert listed(http) == 2 and formats(http) == {MAPSERVER}
    assert [p["request"] for p in http.asked] == ["GetCapabilities", "GetFeature", "GetFeature"], "asked once"
    asyncio.run(
        assert_adapter_contract(
            lambda: recorded_adapter(mapserver()),
            lambda: recorded_adapter(Down()),
            tmp_path,
            expect_columns=("name",),
        )
    )


@pytest.mark.parametrize(
    ("offered", "chosen"),
    [
        (capabilities("json", "application/json; subtype=geojson", "application/json"), "application/json"),
        (capabilities("json", "geojson"), "geojson"),
        (capabilities("GML2", "json"), "json"),
        (capabilities("GML2"), "application/json"),
        (b"<ows:ExceptionReport xmlns:ows='http://www.opengis.net/ows/1.1'/>", "application/json"),
        (b"<html>not xml", "application/json"),
    ],
)
def test_the_format_chosen_from_capabilities(offered: bytes, chosen: str) -> None:
    http = two_pages()
    http.offered = offered
    listed(http)
    assert formats(http) == {chosen}


def test_the_entrys_format_wins_and_a_refused_or_failed_capabilities_request_is_raised() -> None:
    http = two_pages()
    listed(http, output_format="application/geo+json")
    assert formats(http) == {"application/geo+json"} and "GetCapabilities" not in [p["request"] for p in http.asked]

    for error in (RefusedError("403"), TransientError("503")):

        class Failing(Recorded):
            def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
                raise error  # noqa: B023

        with pytest.raises(type(error)):
            listed(Failing({}))


def test_features_without_an_id_are_rows_in_the_order_served_with_no_row_key() -> None:
    bare = [{"type": "Feature", "geometry": None, "properties": {"name": n}} for n in ("b", "a")]
    spec = ConnectorSpec(source_id=SOURCE, kind="wfs", url=URL, options={"type_name": "mines:all", "page_size": 2})
    http = Recorded({0: page(bare, 2)})
    connector = registry.build(spec, ConnectorContext(http=cast("HttpClient", http), staging=None))  # type: ignore[arg-type]
    table = connector.decode(list(connector.pages()))["data"]
    assert table.to_pylist() == [{"feature_id": None, "name": "b"}, {"feature_id": None, "name": "a"}]
    assert connector.row_key("data") is None


def test_ids_on_some_features_only_are_a_changed_shape() -> None:
    some = Recorded({0: page([feature(1), {"type": "Feature", "properties": {}}], 2)})
    with pytest.raises(ChangedShapeError, match="some have none"):
        listed(some)


def test_hits_with_no_count_leave_it_unknown_and_paging_still_reaches_the_end() -> None:
    http = Recorded({0: page([feature(1), feature(2)]), 2: page(None)}, count=None)
    connector = recorded_adapter(http)
    assert asyncio.run(connector.probe()).value is None
    assert listed(http) == 2 and starts(http) == [0, 2]
