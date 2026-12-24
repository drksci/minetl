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

from minetl.connectors.ports import ConnectorSpec
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError
from minetl.core.http import HttpClient, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.runner import __main__ as cli
from minetl.runner.discover import check_draft
from rebuild.serving import CASES, Down, adapter, connector

SOURCE = "au_test_wfs"


def test_the_wfs_connector_passes_the_adapter_contract(tmp_path: Path) -> None:
    spec = CASES["wfs"].spec
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(spec, FakeWfs()), lambda: adapter(spec, Down()), tmp_path, expect_columns=("name",)
        )
    )


def test_a_sample_asks_for_one_page() -> None:
    fake = FakeWfs()
    reading = connector(wfs(), fake, limit=1)
    assert reading.decode(list(reading.pages()))["data"].num_rows == 1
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


def wfs(**options: Any) -> ConnectorSpec:
    settings = {"type_name": "mines:all", "page_size": 2, **options}
    return ConnectorSpec(source_id=SOURCE, kind="wfs", url=URL, options=settings)


def starts(http: Recorded) -> list[int]:
    return [p["startIndex"] for p in http.asked if "startIndex" in p]


def formats(http: Recorded) -> set[str]:
    return {p["outputFormat"] for p in http.asked if "outputFormat" in p}


def listed(http: Recorded, **options: Any) -> int:
    """Fetch and decode; the rows that came out."""
    reading = connector(wfs(**options), http)
    return reading.decode(list(reading.pages()))["data"].num_rows


def test_an_empty_last_page_with_no_features_list_ends_the_paging(tmp_path: Path) -> None:
    http = two_pages()
    assert listed(http) == 2 and starts(http) == [0, 2]
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(wfs(), two_pages()),
            lambda: adapter(wfs(), Down()),
            tmp_path,
            expect_columns=("name",),
        )
    )


def mapserver(*features: int) -> bytes:
    """A MapServer page, which says neither how many features matched nor how many it holds."""
    body = {"type": "FeatureCollection", "features": [{**feature(n), "id": None} for n in features]}
    return json.dumps(body).encode()


def test_an_empty_answer_after_a_short_page_ends_the_paging(tmp_path: Path) -> None:
    """MapServer answers a page past the last feature with a 200 and no body."""

    def served() -> Recorded:
        return Recorded({0: mapserver(1, 2), 2: mapserver(3), 3: b""}, count=None)

    http = served()
    assert listed(http, page_size=5) == 3 and starts(http) == [0, 2, 3]
    asyncio.run(
        assert_adapter_contract(
            lambda: adapter(wfs(), served()), lambda: adapter(wfs(), Down()), tmp_path, expect_columns=("name",)
        )
    )


def test_a_count_the_service_caps_does_not_end_the_paging() -> None:
    http = Recorded({0: mapserver(1, 2), 2: mapserver(3, 4), 4: mapserver(5), 5: b""}, count=2)
    reading = connector(wfs(), http)
    reading.probe()
    assert len(list(reading.pages())) == 4 and starts(http) == [0, 2, 4, 5]


GML_FORMAT = "application/gml+xml; version=3.2"


class Whole(Recorded):
    """A service that ignores `startIndex` and `count`: every answer holds every feature, and differs in its time
    alone."""

    def __init__(self, features: int, *, is_gml: bool) -> None:
        super().__init__({}, count=None)
        self.features, self.is_gml = features, is_gml

    def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
        if "startIndex" not in params:
            return super().get(url, params, **kw)
        self.asked.append(dict(params))
        if len(self.asked) > 20:
            raise AssertionError("the paging does not end")
        if not self.is_gml:
            body = json.loads(mapserver(*range(self.features)))
            return HttpResponse(200, {}, json.dumps(body | {"timeStamp": len(self.asked)}).encode())
        members = "".join(f'<m:member><a id="a.{n}"><name>{n}</name></a></m:member>' for n in range(self.features))
        root = f'<m:FeatureCollection xmlns:m="urn:m" timeStamp="{len(self.asked)}" numberMatched="unknown">'
        return HttpResponse(200, {}, f"{root}{members}</m:FeatureCollection>".encode())


@pytest.mark.parametrize("is_gml", [False, True])
def test_a_service_that_repeats_its_page_is_asked_no_third_time(is_gml: bool) -> None:
    http = Whole(3, is_gml=is_gml)
    with pytest.raises(ChangedShapeError, match="is_paged"):
        listed(http, page_size=5, output_format=GML_FORMAT if is_gml else "application/json")
    assert starts(http) == [0, 3]


@pytest.mark.parametrize("is_gml", [False, True])
def test_a_service_that_does_not_page_is_asked_once(is_gml: bool) -> None:
    http, said = Whole(3, is_gml=is_gml), GML_FORMAT if is_gml else "application/json"
    assert listed(http, page_size=5, is_paged=False, output_format=said) == 3 and starts(http) == [0]
    with pytest.raises(ChangedShapeError, match="page_size"):  # as many as were asked for: perhaps not all
        listed(Whole(5, is_gml=is_gml), page_size=5, is_paged=False, output_format=said)


def test_one_answer_cut_at_a_smaller_size_is_not_taken_for_the_whole() -> None:
    class Slow(Whole):
        """It honours `count`, and times out over two features."""

        def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
            if "startIndex" not in params:
                return super().get(url, params, **kw)
            size = int(params["count"])
            self.features = min(size, 3)
            reply = super().get(url, params, **kw)
            if size > 2:
                raise TransientError("timed out")
            return reply

    http = Slow(3, is_gml=False)
    with pytest.raises(ChangedShapeError, match="the 2 features asked for"):
        listed(http, page_size=4, min_page_size=1, is_paged=False)
    assert [p["count"] for p in http.asked if "startIndex" in p] == [4, 2]


def test_a_service_that_does_not_page_and_says_more_matched_is_refused() -> None:
    with pytest.raises(ChangedShapeError, match="1 of 3"):
        listed(Recorded({0: page([feature(1), feature(2)], 3)}), page_size=5, is_paged=False)


def test_an_empty_answer_anywhere_else_never_ends_the_paging() -> None:
    for pages in (
        {0: b""},
        {0: mapserver(1, 2), 2: b""},  # after a full page: more may follow
        {0: page([feature(1), feature(2)], 4), 2: page([feature(3)], 4), 3: b""},  # one is still owed
    ):
        with pytest.raises((ChangedShapeError, TransientError)):
            listed(Recorded(pages, count=None))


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
    arguments = [
        "check",
        SOURCE,
        "--store",
        f"file://{tmp_path / 'store'}",
        "--catalog",
        str(folder),
        "--work",
        str(tmp_path),
    ]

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
    assert check_draft(folder, SOURCE, cast("HttpClient", drafted), None, tmp_path).result.is_ok  # type: ignore[arg-type]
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
            lambda: adapter(wfs(), mapserver()),
            lambda: adapter(wfs(), Down()),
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
    reading = connector(wfs(), Recorded({0: page(bare, 2)}))
    table = reading.decode(list(reading.pages()))["data"]
    assert table.to_pylist() == [{"feature_id": None, "name": "b"}, {"feature_id": None, "name": "a"}]
    assert reading.row_key("data") is None


def test_ids_on_some_features_only_are_a_changed_shape() -> None:
    some = Recorded({0: page([feature(1), {"type": "Feature", "properties": {}}], 2)})
    with pytest.raises(ChangedShapeError, match="some have none"):
        listed(some)


def test_hits_with_no_count_leave_it_unknown_and_paging_still_reaches_the_end() -> None:
    http = Recorded({0: page([feature(1), feature(2)]), 2: page(None)}, count=None)
    assert asyncio.run(adapter(wfs(), http).probe()).value is None
    assert listed(http) == 2 and starts(http) == [0, 2]
