"""A KML document that links to other files: the listing (`kml_links`) and the files (`kml_link_files`), over a written
tree of two levels of documents and the KMZ files below them."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
import shapely

from minetl.connectors.ports import Backoff
from minetl.core.errors import ChangedShapeError, RefusedError, UpstreamError
from minetl.core.http import HttpResponse, Validators
from minetl.landing.raw import StoreRaw
from minetl.runner.fill import fill
from minetl.runner.runlog import RunRow
from minetl.runner.status import states
from minetl.store.files import FsFiles
from rebuild.serving import connector, kml, source_spec, zipped

AT = datetime(2026, 12, 24, tzinfo=UTC)
HOST = "https://x.test/"
ROOT = f"{HOST}data/all.kml"
LISTING, SOURCE = "ca_x_inventory_links", "ca_x_inventory"
YEAR = timedelta(days=400)
ENTRIES = f"""
{LISTING}: {{title: Links, publisher: A Survey, country: CA, url: "{ROOT}", kind: kml_links, options: {{levels: 2}},
  cadence: annual, licence: unknown, redistribute: unclear}}
{SOURCE}: {{title: Inventory, publisher: A Survey, country: CA, url: "{ROOT}", kind: kml_link_files,
  options: {{from: {LISTING}}}, crs: "EPSG:4326", cadence: annual, licence: unknown, redistribute: unclear}}
"""


def links(*hrefs: str) -> bytes:
    return kml("".join(f"<NetworkLink><name>{h}</name><Url><href>{h}</href></Url></NetworkLink>" for h in hrefs))


def site(name: str, more: str = "") -> bytes:
    point = "<Point><coordinates>-80.5,45,0</coordinates></Point>"
    return zipped("doc.kml", kml(f'<Placemark id="{name}"><name>{name}</name>{more}{point}</Placemark>').decode())


def zip_with(text: str, **flags: int) -> bytes:
    """A KMZ of one document. `damage` spoils the packed bytes; `locked` says they need a password."""
    body = bytearray(zipped("doc.kml", text))
    if flags.get("damage"):
        start = body.index(b"doc.kml") + len(b"doc.kml")
        body[start : start + 8] = b"\xff" * 8
    if flags.get("no_directory"):  # the place of the directory, in the last record of the file
        body[-6:-2] = b"\xff" * 4
    if flags.get("locked"):
        body[6] |= 1
        body[body.index(b"PK\x01\x02") + 8] |= 1
    return bytes(body)


def encoded(name: str) -> str:
    """A document that names an encoding the parser cannot read."""
    return f'<?xml version="1.0" encoding="{name}"?>{kml("<Placemark/>").decode()}'


class Tree:
    """The publisher. With `tags`, each file has an ETag that changes with it, and a request that has it gets a 304,
    which `is_bare` when it does not repeat the ETag."""

    def __init__(self, files: Mapping[str, bytes | BaseException], *, tags: bool = True, is_bare: bool = False) -> None:
        self.is_bare = is_bare
        self.files, self.tags = {HOST + path: body for path, body in files.items()}, tags
        self.asked: list[str] = []
        self.sent: list[str] = []  # the requests answered with a body

    def get(
        self, url: str, params: Any = None, *, to: Path | None = None, validators: Validators | None = None, **kw: Any
    ) -> HttpResponse:
        self.asked.append(url.removeprefix(HOST))
        reply = self.files[url]
        if isinstance(reply, BaseException):
            raise reply
        headers = {"etag": f'"{hash(reply)}"'} if self.tags else {}
        if validators and validators.etag and validators.etag == headers.get("etag"):
            return HttpResponse(304, {} if self.is_bare else headers, b"")
        self.sent.append(url.removeprefix(HOST))
        if to is None:
            return HttpResponse(200, headers, reply)
        to.write_bytes(reply)
        return HttpResponse(200, headers, b"")

    def stats(self) -> Mapping[str, Any]:
        return {}


DOCUMENTS = {
    "data/all.kml": links("PAST MINE/doc.kml", "PROSPECT/doc.kml"),
    "data/PAST%20MINE/doc.kml": links("a.kmz", "b.kmz"),
    "data/PROSPECT/doc.kml": links("c.kmz", "d.kmz"),
}
FILES = {
    "data/PAST%20MINE/a.kmz": site("a"),
    "data/PAST%20MINE/b.kmz": site("b", "<ExtendedData><Data name='code'><value>007</value></Data></ExtendedData>"),
    "data/PROSPECT/c.kmz": site("c"),
    "data/PROSPECT/d.kmz": site("d"),
}


class World:
    def __init__(self, tmp: Path) -> None:
        self.tmp, self.catalog = tmp, tmp / "catalog"
        (self.catalog / "sources").mkdir(parents=True)
        (self.catalog / "countries.yaml").write_text("CA:\n  name: Canada\n")
        (self.catalog / "sources" / "ca.yaml").write_text(ENTRIES)
        self.store = FsFiles(f"file://{tmp / 'store'}")
        self.raw = StoreRaw(self.store, tmp / "work" / "scratch")

    def fill(self, tree: Tree, at: datetime = AT, **options: Any) -> list[RunRow]:
        def shared(_: Backoff) -> Any:
            return tree

        given: Any = {"http": shared, "staging": None, "run_id": f"urn:minetl:run:fill/{at:%Y%m%d}", "now": lambda: at}
        sources = (LISTING, SOURCE)
        return asyncio.run(fill(self.store, self.raw, self.tmp / "work", self.catalog, sources, **{**given, **options}))

    def rows(self, source: str = SOURCE) -> list[dict[str, Any]]:
        paths = sorted((self.tmp / "store" / "tables" / source).rglob("*.parquet"))
        return [row for path in paths for row in pq.read_table(path).to_pylist()]


def names(world: World) -> list[tuple[str, str | None]]:
    return [(r["file_url"].removeprefix(HOST), r["name"]) for r in world.rows()]


def test_one_table_has_the_rows_of_every_file_and_each_row_names_its_file(tmp_path: Path) -> None:
    world, tree = World(tmp_path), Tree({**DOCUMENTS, **FILES})
    listing, files = world.fill(tree)
    assert (listing.status, files.status, files.row_count) == ("ok", "ok", 4)
    assert names(world) == [(path, path[-5]) for path in FILES]
    row = world.rows()[1]
    assert (row["feature_id"], json.loads(row["properties"])) == ("b", {"code": "007"})
    assert shapely.from_wkb(row["geometry_wkb"]).equals(shapely.Point(-80.5, 45))
    assert sorted(tree.asked) == sorted([*DOCUMENTS, *FILES]), "each document and each file is asked for once"
    assert {r["document"] for r in world.rows(LISTING)} == {
        f"{HOST}data/PAST%20MINE/doc.kml",
        f"{HOST}data/PROSPECT/doc.kml",
    }


def test_a_fetch_killed_halfway_asks_again_for_no_file_that_was_finished(tmp_path: Path) -> None:
    world = World(tmp_path)
    with pytest.raises(BaseException) as killed:
        world.fill(Tree({**DOCUMENTS, **FILES, "data/PROSPECT/c.kmz": KeyboardInterrupt()}))
    assert isinstance(killed.value, KeyboardInterrupt) or killed.group_contains(KeyboardInterrupt)
    tree = Tree({**DOCUMENTS, **FILES})
    world.fill(tree)
    assert tree.asked == ["data/PROSPECT/c.kmz", "data/PROSPECT/d.kmz"]
    assert names(world) == [(path, path[-5]) for path in FILES]


def test_a_capped_fetch_keeps_what_it_got_and_the_next_goes_on(tmp_path: Path) -> None:
    world, tree = World(tmp_path), Tree({**DOCUMENTS, **FILES})
    given: Any = {"now": lambda: AT + timedelta(minutes=len(tree.asked)), "cap": timedelta(minutes=3)}
    world.fill(tree, **given)  # a request a minute: the three documents, then three of the four files
    assert len(names(world)) == 3 and len(tree.asked) == 6
    world.fill(tree, run_id="urn:minetl:run:fill/next", **given)
    assert names(world) == [(path, path[-5]) for path in FILES] and len(tree.asked) == 7


@pytest.mark.parametrize(
    "bad",
    [
        UpstreamError("HTTP 404", status=404),
        b"PK\x03\x04 cut short",
        b"<html><body>gone</body></html>",
        zip_with(kml("<Placemark/>" * 50).decode(), damage=1),
        zip_with(kml("<Placemark/>").decode(), no_directory=1),
        zip_with(kml("<Placemark/>").decode(), locked=1),
        zip_with(encoded("GB2312")),
        zip_with(encoded("x-unknown")),
    ],
    ids=[
        "gone",
        "broken",
        "a web page",
        "damaged",
        "a damaged directory",
        "locked",
        "an encoding of many bytes",
        "an unknown encoding",
    ],
)
def test_a_bad_file_costs_itself_only_and_is_counted(tmp_path: Path, bad: bytes | Exception) -> None:
    world, tree = World(tmp_path), Tree({**DOCUMENTS, **FILES, "data/PAST%20MINE/b.kmz": bad})
    _, files = world.fill(tree)
    assert (files.status, files.row_count, len(files.failed_units)) == ("ok", 3, 1)
    (state,) = asyncio.run(states(world.store, world.raw, world.catalog, [SOURCE], None, AT))
    assert "1 of the files asked for failed" in state.reason


def test_a_file_with_nothing_to_read_says_so_in_a_row(tmp_path: Path) -> None:
    tree = Tree({**DOCUMENTS, **FILES, "data/PROSPECT/c.kmz": zipped("doc.kml", links("e.kmz").decode()),
                 "data/PROSPECT/d.kmz": zipped("doc.kml", kml("").decode())})  # fmt: skip
    world = World(tmp_path)
    world.fill(tree)
    said = {r["file_url"][-5:]: r["file_error"] for r in world.rows()}
    assert said == {
        "a.kmz": None,
        "b.kmz": None,
        "c.kmz": "it links to 1 more file(s), which are not read",
        "d.kmz": "it holds no placemark",
    }


@pytest.mark.parametrize("is_bare", [False, True])
def test_a_later_fetch_sends_the_validators_and_adds_no_row_for_an_unchanged_file(
    tmp_path: Path, is_bare: bool
) -> None:
    world, tree = World(tmp_path), Tree({**DOCUMENTS, **FILES}, is_bare=is_bare)
    world.fill(tree)
    tree.files[f"{HOST}data/PROSPECT/c.kmz"] = site("c2")
    tree.asked.clear()
    tree.sent.clear()
    world.fill(tree, AT + YEAR)
    assert sorted(p for p in tree.asked if p in FILES) == sorted(FILES)
    assert [p for p in tree.sent if p in FILES] == ["data/PROSPECT/c.kmz"]
    assert sorted(str(n) for _, n in names(world)) == ["a", "b", "c", "c2", "d"], (
        "the later row replaces the earlier one"
    )
    tree.sent.clear()
    (_, again) = world.fill(tree, AT + YEAR * 2)
    assert again.status in ("ok", "unchanged") and not [p for p in tree.sent if p in FILES]
    assert len(names(world)) == 5


def test_a_server_without_validators_is_asked_for_the_files_and_no_row_is_repeated(tmp_path: Path) -> None:
    world, tree = World(tmp_path), Tree({**DOCUMENTS, **FILES}, tags=False)
    world.fill(tree)
    tree.sent.clear()
    world.fill(tree, AT + YEAR)
    assert sorted(p for p in tree.sent if p in FILES) == sorted(FILES)
    assert len(names(world)) == 4


def test_a_document_that_holds_placemarks_is_itself_a_file(tmp_path: Path) -> None:
    both = links("a.kmz").replace(b"</Document>", b"<Placemark><name>own</name></Placemark></Document>")
    world, tree = World(tmp_path), Tree({"data/all.kml": both, "data/a.kmz": site("a")})
    world.fill(tree)
    assert names(world) == [("data/a.kmz", "a"), ("data/all.kml", "own")]


@pytest.mark.parametrize(
    ("tree", "options", "said"),
    [
        ({"data/all.kml": links("https://elsewhere.test/a.kmz")}, {}, "another host: elsewhere.test"),
        ({"data/all.kml": links("a.kmz", "b.kmz", "c.kmz")}, {"max_links": 2}, "over 2 links"),
        ({"data/all.kml": links("b.kml"), "data/b.kml": links("a.kmz")}, {}, "below level 1"),
        ({"data/all.kml": b"<html/>"}, {}, "no KML"),
    ],
    ids=["another host", "too many", "too deep", "a web page"],
)
def test_a_tree_that_goes_too_far_is_refused(tree: Mapping[str, bytes], options: dict[str, Any], said: str) -> None:
    built = connector(source_spec("kml_links", ROOT, **options), Tree(tree))
    with pytest.raises(ChangedShapeError, match=said):
        list(built.pages())


def test_documents_that_link_to_each_other_are_read_once() -> None:
    tree = Tree({"data/all.kml": links("b.kml"), "data/b.kml": links("all.kml", "a.kmz")})
    built = connector(source_spec("kml_links", ROOT, levels=2), tree)
    assert built.decode(list(built.pages()))["data"].to_pylist() == [
        {"url": f"{HOST}data/a.kmz", "name": "a.kmz", "document": f"{HOST}data/b.kml"}
    ]
    assert tree.asked == ["data/all.kml", "data/b.kml"]


def test_a_host_that_refuses_ends_the_pass(tmp_path: Path) -> None:
    refused = {path: RefusedError("403") for path in FILES}
    world, tree = World(tmp_path), Tree({**DOCUMENTS, **refused})
    _, files = world.fill(tree)
    assert (files.status, files.error_class) == ("failed", "refused") and len(tree.asked) == len(DOCUMENTS) + 3
