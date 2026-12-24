"""`discover` walks a fake server: it lists every layer, drafts and checks only the marked ones, and says why when
there are none."""

from __future__ import annotations

import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from typer.testing import CliRunner

from minetl.core.errors import RefusedError, TransientError, UpstreamError
from minetl.core.http import HttpResponse
from minetl.runner.__main__ import app
from minetl.runner.discover import StoppingClient, check_draft, discover, is_marked, walk
from minetl.runner.probe import FILE, note_outcome
from minetl.sources.catalogue import load_entry
from rebuild.serving import commands_over

ROOT = "https://gis.agency.test/arcgis/rest/services"
CATALOG = Path(__file__).parents[3] / "catalog"


class Server:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers, self.asked = answers, list[str]()

    def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
        self.asked.append(url)
        address = url.split("?")[0]
        answer = self.answers[address]
        if isinstance(answer, Exception):
            raise answer
        body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        return HttpResponse(200, {}, body)


def _layer(number: int, name: str, oid: str) -> dict[str, Any]:
    return {
        "id": number,
        "name": name,
        "type": "Feature Layer",
        "geometryType": "esriGeometryPoint",
        "objectIdField": oid,
        "extent": {"spatialReference": {"wkid": 102100, "latestWkid": 3857}},
    }


def _arcgis() -> Server:
    answers: dict[str, Any] = {
        ROOT: {"folders": ["Geo"], "services": []},
        f"{ROOT}/Geo": {
            "services": [{"name": "Geo/Base", "type": "MapServer"}, {"name": "Geo/Base", "type": "FeatureServer"}]
        },
        f"{ROOT}/Geo/Base/MapServer/layers": {
            "layers": [_layer(0, "AbandonedMines", "FID"), _layer(1, "Roads", "OBJECTID")]
        },
        f"{ROOT}/Geo/Base/MapServer/0/query": {"count": 7},
        f"{ROOT}/Geo/Base/MapServer/1/query": {"count": 9},
    }
    return Server(answers)


def test_the_word_list_marks_mines_and_tenure_only() -> None:
    assert all(is_marked(n) for n in ("AbandonedMines", "Mining_Claims", "Concessões", "Carrières", "aml_points"))
    assert not any(is_marked(n) for n in ("Roads", "Examined sites", "Wetlands", "Water wells"))


def test_every_layer_is_listed_and_only_marked_ones_are_drafted_and_checked(tmp_path: Path) -> None:
    catalog, checked = tmp_path / "catalog", list[str]()
    shutil.copytree(CATALOG, catalog)

    def check(trial: Path, source: str) -> tuple[bool, str]:
        entry = load_entry(trial, source)
        checked.append(source)
        assert entry.native_id == "FID" and entry.options == {"order_by": "FID"} and entry.crs == "EPSG:3857"
        return True, f"{source}: ok"

    server: Any = _arcgis()
    out = tmp_path / "drafts.yaml"
    lines = discover(ROOT, server, tmp_path, catalog, check, prefix="xx_agency", out=out)
    assert checked == ["xx_agency_abandonedmines"]
    assert list(yaml.safe_load(out.read_text())) == checked
    assert any(line.startswith("  Roads | Point | 9") for line in lines)
    assert lines[-1].startswith("layers=2 marked=1 check_ok=1")


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ({"services": []}, "no dataset"),
        (TransientError("reset"), "down"),
        (RefusedError("403"), "blocked (unconfirmed: run probe --compare first)"),
        ({"error": {"code": 499, "message": "Token Required"}}, "blocked (unconfirmed: run probe --compare first)"),
    ],
)
def test_nothing_found_prints_the_reason_word(tmp_path: Path, answer: Any, reason: str) -> None:
    server: Any = Server({ROOT: answer})
    assert walk(ROOT, server, tmp_path).reason() == reason


def test_a_wfs_is_listed_from_its_capabilities(tmp_path: Path) -> None:
    caps = (
        b'<wfs:WFS_Capabilities xmlns:wfs="http://www.opengis.net/wfs/2.0"><wfs:FeatureTypeList><wfs:FeatureType>'
        b"<wfs:Name>a:rivers</wfs:Name><wfs:DefaultCRS>urn:ogc:def:crs:EPSG::3059</wfs:DefaultCRS>"
        b"</wfs:FeatureType></wfs:FeatureTypeList></wfs:WFS_Capabilities>"
    )
    server: Any = Server({"https://w.test/geoserver/ows": caps})
    [layer] = walk("https://w.test/geoserver/ows", server, tmp_path).layers
    assert (layer.name, layer.crs, layer.marked, len(server.asked)) == ("a:rivers", "EPSG:3059", False, 1)


WFS = "https://w.test/geoserver/ows"


def _capabilities(constraints: str, formats: tuple[str, ...]) -> bytes:
    values = "".join(f"<ows:Value>{f}</ows:Value>" for f in formats)
    return (
        '<wfs:WFS_Capabilities xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:ows="http://www.opengis.net/ows/1.1">'
        "<ows:ServiceIdentification><ows:Fees>NONE</ows:Fees>"
        f"<ows:AccessConstraints>{constraints}</ows:AccessConstraints></ows:ServiceIdentification>"
        "<ows:ServiceProvider><ows:ProviderName>Geological Survey</ows:ProviderName></ows:ServiceProvider>"
        '<ows:OperationsMetadata><ows:Operation name="GetFeature"><ows:Parameter name="outputFormat">'
        f"<ows:AllowedValues>{values}</ows:AllowedValues></ows:Parameter></ows:Operation></ows:OperationsMetadata>"
        "<wfs:FeatureTypeList><wfs:FeatureType><wfs:Name>a:mines</wfs:Name><wfs:Title>Mines</wfs:Title>"
        "<wfs:DefaultCRS>urn:ogc:def:crs:EPSG::3059</wfs:DefaultCRS></wfs:FeatureType></wfs:FeatureTypeList>"
        "</wfs:WFS_Capabilities>"
    ).encode()


class Wfs(Server):
    """A WFS: the answer depends on the request, not the address."""

    def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
        self.asked.append(url)
        if "GetCapabilities" in url:
            return HttpResponse(200, {}, self.answers["capabilities"])
        if "resultType=hits" in url:
            return HttpResponse(200, {}, b'<wfs:FeatureCollection numberMatched="3"/>')
        feature = {"id": "mines.1", "geometry": {"type": "Point", "coordinates": [1, 2]}, "properties": {"gid": 1}}
        return HttpResponse(200, {}, json.dumps({"type": "FeatureCollection", "features": [feature]}).encode())


def _draft(tmp_path: Path, url: str, server: Any) -> tuple[dict[str, Any], list[str]]:
    out = tmp_path / "drafts.yaml"
    lines = discover(url, server, tmp_path, CATALOG, lambda trial, sid: (True, sid), prefix="xx_a", out=out)
    [entry] = yaml.safe_load(out.read_text()).values()
    return entry, lines


@pytest.mark.parametrize(
    ("constraints", "licence", "statement"),
    [("NONE", "not stated", None), ("CC BY 4.0", "unclear", "AccessConstraints: CC BY 4.0")],
)
def test_a_wfs_draft_holds_only_what_the_server_states(
    tmp_path: Path, constraints: str, licence: str, statement: str | None
) -> None:
    server: Any = Wfs({"capabilities": _capabilities(constraints, ("GML32", "application/geo+json"))})
    entry, lines = _draft(tmp_path, WFS, server)
    assert entry["options"] == {"type_name": "a:mines", "output_format": "application/geo+json"}
    assert (entry["title"], entry["publisher"], entry["crs"]) == ("Mines", "Geological Survey", "EPSG:3059")
    assert (entry["licence"], entry.get("licence_statement")) == (licence, statement)
    assert not {"native_id", "not_filled", "language"} & set(entry)
    assert any("possible key, not written: gid" in line for line in lines)


def test_an_ogc_draft_names_no_crs_and_is_one_its_connector_accepts(tmp_path: Path) -> None:
    base = "https://o.test/api"
    server: Any = Server(
        {
            f"{base}/collections": {"collections": [{"id": "mines", "title": "Mines"}]},
            f"{base}/collections/mines/items": {"numberMatched": 2, "features": [{"id": 1, "geometry": None}]},
        }
    )
    entry, _ = _draft(tmp_path, f"{base}/collections", server)
    assert (entry["kind"], entry.get("crs"), entry.get("native_id")) == ("ogc_api", None, None)


@pytest.mark.parametrize(
    "answer",
    [RefusedError("403"), TransientError("HTTP 500", status=500), {"error": {"code": 500, "message": "failed"}}],
)
def test_a_host_that_refuses_or_answers_500_is_asked_nothing_more(tmp_path: Path, answer: Any) -> None:
    server = _arcgis()
    server.answers[f"{ROOT}/Geo/Base/MapServer/0/query"] = answer
    client: Any = server
    out = tmp_path / "drafts.yaml"

    def check(trial: Path, source: str) -> tuple[bool, str]:
        raise AssertionError("a stopped host was checked")

    lines = discover(ROOT, client, tmp_path, CATALOG, check, prefix="xx_agency", out=out)
    assert server.asked[-1].startswith(f"{ROOT}/Geo/Base/MapServer/0/query") and len(server.asked) == 4
    assert any(line.startswith("stopped: gis.agency.test") for line in lines) and "1 drafts not checked" in lines
    assert lines[-1].startswith("layers=2 marked=1 check_ok=0")


def test_a_refusal_during_a_check_stops_the_remaining_checks(tmp_path: Path) -> None:
    server = _arcgis()
    server.answers[f"{ROOT}/Geo/Base/MapServer/layers"] = {
        "layers": [_layer(0, "Mines", "OBJECTID"), _layer(1, "Quarries", "OBJECTID")]
    }
    fake: Any = server
    client = StoppingClient(fake)
    checked = list[str]()

    def check(trial: Path, source: str) -> tuple[bool, str]:
        checked.append(source)
        server.answers[ROOT] = RefusedError("403")
        with pytest.raises(RefusedError):
            client.get(ROOT)
        return False, f"{source}: refused"

    lines = discover(ROOT, client, tmp_path, CATALOG, check, prefix="xx_agency", out=tmp_path / "d.yaml")
    assert len(checked) == 1 and "1 drafts not checked" in lines


def test_a_wfs_with_no_geojson_is_drafted_as_gml(tmp_path: Path) -> None:
    page = (
        b'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2"'
        b' xmlns:a="urn:a" numberMatched="3" numberReturned="1"><wfs:member><a:mines gml:id="mines.1"><a:gid>1</a:gid>'
        b'<a:geom><gml:Point srsName="urn:ogc:def:crs:EPSG::3059" gml:id="g.1"><gml:pos>500000 300000</gml:pos>'
        b"</gml:Point></a:geom></a:mines></wfs:member></wfs:FeatureCollection>"
    )

    class Gml(Wfs):
        def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
            if "GetCapabilities" in url or "resultType=hits" in url:
                return super().get(url, params, **kw)
            self.asked.append(url)
            return HttpResponse(200, {}, page)

    formats = ("text/xml; subtype=gml/3.1.1", "application/gml+xml; version=3.2", "shape-zip")
    server: Any = Gml({"capabilities": _capabilities("NONE", formats)})
    entry, lines = _draft(tmp_path, WFS, server)
    assert entry["options"] == {"type_name": "a:mines", "output_format": "application/gml+xml; version=3.2"}
    assert any(line.startswith("* a:mines | Point | 3 | EPSG:3059 | gid") for line in lines)
    assert "outputFormat=application%2Fgml%2Bxml" in server.asked[-1] and "srsName=EPSG%3A3059" in server.asked[-1]


def _command(tmp_path: Path, url: str) -> str:
    args = ["discover", url, "--catalog", str(CATALOG), "--work", str(tmp_path / "work"), "--prefix", "xx_a"]
    done = CliRunner().invoke(app, [*args, "--out", str(tmp_path / "drafts.yaml")])
    assert done.exit_code == 0, done.output
    return done.output


def test_the_command_asks_nothing_of_a_resting_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opener, session = commands_over(monkeypatch, tmp_path, lambda url: b"")
    for _ in range(3):
        note_outcome(WFS, tmp_path / "work", datetime.now(UTC), is_ok=False)
    output = _command(tmp_path, WFS)
    assert "w.test failed 3 times in the last day" in output, output
    assert opener.asked == session.asked == []


def test_the_command_goes_on_in_the_browser_when_the_plain_request_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publisher = Wfs({"capabilities": _capabilities("NONE", ("application/geo+json",))})

    def serve(url: str) -> bytes:
        if re.search(r"startIndex=[1-9]", url):  # the one feature is the whole type, so `check` can read to its end
            return b'{"type": "FeatureCollection", "features": []}'
        if "resultType=hits" in url:
            return b'<wfs:FeatureCollection numberMatched="1"/>'
        return publisher.get(url).body

    opener, session = commands_over(monkeypatch, tmp_path, serve)
    output = _command(tmp_path, WFS)
    assert "layers=1 marked=1 check_ok=1" in output, output
    assert len(opener.asked) == 1 and len(session.asked) > 1


@pytest.mark.parametrize(
    ("answer", "is_ok"),
    [
        (RefusedError("403"), False),
        (TransientError("reset"), False),
        (UpstreamError("404", status=404), True),
        (b"no feature collection", True),
    ],
    ids=["refused", "silent", "gone", "unreadable"],
)
def test_how_the_host_answered_the_check_of_a_draft_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Any, is_ok: bool
) -> None:
    """The listing answers here and the check's page does not. An answer nobody can read is still an answer."""
    publisher = Wfs({"capabilities": _capabilities("NONE", ("application/geo+json",))})

    def serve(url: str) -> bytes:
        if "startIndex" not in url:
            return publisher.get(url).body
        if isinstance(answer, Exception):
            raise answer
        return answer

    commands_over(monkeypatch, tmp_path, serve)
    assert "check_ok=0" in _command(tmp_path, WFS)
    said = [json.loads(line)["ok"] for line in (tmp_path / "work" / FILE).read_text().splitlines()]
    assert said == [True, True, True, is_ok], "the capabilities, the count, a sample, and then the check"


def test_a_host_that_only_fails_drafts_is_left_alone_after_three(tmp_path: Path) -> None:
    server: Any = Server({WFS: TransientError("reset")})
    trial, sid = tmp_path / "catalog", "xx_a_mines"
    (trial / "sources").mkdir(parents=True)
    entry = {"title": "Mines", "kind": "wfs", "url": WFS, "options": {"type_name": "a:mines"}}
    (trial / "sources" / "xx.yaml").write_text(yaml.safe_dump({sid: _entry_of(tmp_path) | entry}))
    none: Any = None
    said = [check_draft(trial, sid, StoppingClient(server), none, tmp_path / "work") for _ in range(4)]
    assert len(server.asked) == 3 and not any(c.result.is_ok for c in said)
    assert "w.test failed 3 times in the last day" in said[-1].line


def test_a_draft_no_request_was_sent_for_says_nothing_of_its_host(tmp_path: Path) -> None:
    server: Any = Server({WFS: RefusedError("403")})
    entry, none = _entry_of(tmp_path), cast("Any", None)
    client = StoppingClient(server)  # the first is refused, so the second is not sent; the third cannot be built
    for n, options in enumerate(({"type_name": "a:mines"}, {"type_name": "a:mines"}, {"no_such": 1})):
        trial = tmp_path / str(n)
        (trial / "sources").mkdir(parents=True)
        (trial / "sources" / "xx.yaml").write_text(yaml.safe_dump({"xx_a_mines": entry | {"options": options}}))
        assert not check_draft(trial, "xx_a_mines", client, none, tmp_path / "work").result.is_ok
    assert len(server.asked) == 1 and len((tmp_path / "work" / FILE).read_text().splitlines()) == 1


def _entry_of(tmp_path: Path) -> dict[str, Any]:
    """An entry as `discover` drafts it."""
    server: Any = Wfs({"capabilities": _capabilities("NONE", ("application/geo+json",))})
    return _draft(tmp_path, WFS, server)[0]
