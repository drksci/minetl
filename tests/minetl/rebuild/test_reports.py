"""A collection of report files: listed from stored tables, landed as served in batches, decoded a batch at a time.

The publisher is a fake, the Word files are made here and the catalogue is a fixture.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from hub_fake import Add, Delete, Hub

from minetl.contracts import raw_prefix, table_path
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import RefusedError, UpstreamError
from minetl.core.http import HttpResponse
from minetl.core.ids import document_urn
from minetl.landing.ports import Snapshot
from minetl.landing.raw import SOURCE_REPO, StoreRaw
from minetl.producers.docx_text import docx_pages
from minetl.producers.spec import Output
from minetl.runner import publish as publish_module
from minetl.runner import run as run_module
from minetl.runner.compact import published_path
from minetl.runner.publish import publish, verify
from minetl.runner.reports import extract_reports
from minetl.services.hf import HfRepo
from minetl.store.files import FsFiles

LISTING, SOURCE = "au_qld_gsq_reports", "au_qld_gsq_report_files"
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
CATALOGUE = f"""
{SOURCE}:
  title: Report files
  publisher: A Survey
  country: AU
  kind: ckan_files
  url: https://example.org
  options: {{from: {LISTING}}}
  licence: CC-BY-4.0
  licence_url: https://creativecommons.org/licenses/by/4.0/
  attribution: (c) A Survey
  redistribute: true
  licence_evidence: confirmed
"""


def docx(body: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}{MC}><w:body>{body}</w:body></w:document>")
    return out.getvalue()


def para(text: str, extra: str = "", section: str = "") -> str:
    props = f"<w:pPr><w:sectPr>{section}</w:sectPr></w:pPr>" if section else ""
    return f"<w:p>{props}<w:r><w:t>{text}</w:t>{extra}</w:r></w:p>"


def main_json(report: str, mines: Any) -> bytes:
    return json.dumps({"Open_Report": {"REPORT_ID": report, "REPORT_IS_OF_SITE_MINE": mines}}).encode()


class Server:
    """Serves each file from its URL and records what was asked."""

    def __init__(self, files: Mapping[str, bytes | BaseException]) -> None:
        self.files = dict(files)
        self.asked: list[str] = []

    def get(self, url: str, params: Any = None, *, to: Path | None = None, **kw: Any) -> HttpResponse:
        self.asked.append(url)
        reply = self.files[url]
        if isinstance(reply, BaseException):
            raise reply
        assert to is not None, "a file of a collection is downloaded to disk"
        to.write_bytes(reply)
        return HttpResponse(200, {}, b"")


class World:
    """A store holding the listing source's tables, and a catalogue with the collection."""

    def __init__(
        self,
        tmp: Path,
        reports: Mapping[str, list[float] | None],
        files: list[tuple[str, str, str, str]] | None = None,  # report, file id, format, name
        closed: frozenset[str] = frozenset(),
    ) -> None:
        self.tmp = tmp
        self.url = f"file://{tmp}/store"
        self.store = FsFiles(self.url)
        self.catalog = tmp / "catalog"
        (self.catalog / "sources").mkdir(parents=True)
        (self.catalog / "countries.yaml").write_text("AU:\n  name: Australia\n")
        (self.catalog / "sources" / "au.yaml").write_text(CATALOGUE)
        self.reports = reports
        self.files = files or [(r, f"f-{r}", "docx", f"OCR extract of report {r}") for r in reports]
        self.closed = closed
        self.list_tables()

    def list_tables(self, sizes: Mapping[str, int] | None = None, snapshot: str = "s1") -> None:
        urns = {r: str(document_urn(LISTING, r)) for r in self.reports}
        docs = pa.table(
            {"urn": list(urns.values()), "native_id": list(self.reports), "bbox": list(self.reports.values())},
            schema=pa.schema([("urn", pa.string()), ("native_id", pa.string()), ("bbox", pa.list_(pa.float64()))]),
        )
        files = pa.table(
            {
                "document_urn": [urns[r] for r, *_ in self.files],
                "file_id": [f for _, f, *_ in self.files],
                "name": [n for *_, n in self.files],
                "format": [fmt for _, _, fmt, _ in self.files],
                "size_bytes": [(sizes or {}).get(f, 10) for _, f, *_ in self.files],
                "modified_at": ["2020-01-01"] * len(self.files),
                "urls": [[f"u/{f}"] for _, f, *_ in self.files],
                "is_open": [f not in self.closed for _, f, *_ in self.files],
            }
        )
        for name, table in (("documents", docs), ("document_files", files)):
            stamped = table.replace_schema_metadata({b"minetl.snapshot": snapshot.encode()})
            asyncio.run(
                self.store.write(table_path(LISTING, name, 0), parquet_bytes(stamped, {"minetl.snapshot": snapshot}))
            )

    def run(self, server: Server, **kw: Any) -> Any:
        http, none = cast("Any", server), cast("Any", None)
        return asyncio.run(
            extract_reports(self.store, self.tmp / "work", self.catalog, SOURCE, http, staging=none, **kw)
        )

    @property
    def raw(self) -> StoreRaw:
        return StoreRaw(self.store, self.tmp / "read")

    def chain(self) -> list[Snapshot]:
        return asyncio.run(self.raw.chain(SOURCE))

    def body(self, unit_id: str) -> bytes:
        unit = asyncio.run(self.raw.units(SOURCE))[unit_id]
        return asyncio.run(self.raw.open(SOURCE, unit))

    def rows(self, resource: str = "ocr_text", part: int | None = None) -> list[dict[str, Any]]:
        paths = asyncio.run(self.store.list(f"tables/{SOURCE}/{resource}/"))
        if part is not None:
            paths = [table_path(SOURCE, resource, part)]
        return [r for p in sorted(paths) for r in pq.read_table(self.tmp / "store" / p).to_pylist()]


def unit(file_id: str, resource: str = "ocr_text") -> str:
    return f"{SOURCE}/{resource}/id:{file_id}"


def test_pages_follow_page_breaks_and_sections_and_a_text_box_is_read_once() -> None:
    box = "<w:txbxContent>" + para("boxed") + "</w:txbxContent>"
    body = (
        para("one", section='<w:type w:val="nextPage"/>')
        + para(
            "two",
            f"<mc:AlternateContent><mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent>",
        )
        + para("still two", '<w:br w:type="page"/><w:t>three</w:t>', section='<w:type w:val="nextPage"/>')
        + para("same page", section='<w:type w:val="continuous"/>')
    )
    assert docx_pages(docx(body)) == [(1, "one"), (2, "boxed\ntwo\nstill two"), (3, "three\nsame page")]
    assert docx_pages(docx(para("no markers") + para("at all"))) == [(None, "no markers\nat all")]


def test_files_are_stored_as_served_extracted_in_the_same_pass_and_never_fetched_twice(tmp_path: Path) -> None:
    paged = docx(para("one", section='<w:type w:val="nextPage"/>') + para("two", section='<w:type w:val="nextPage"/>'))
    main = main_json("cr1", ["mine/7"])
    world = World(
        tmp_path,
        {"cr1": None, "cr2": None},
        [
            ("cr1", "w1", "docx", "OCR extract of report cr1"),
            ("cr1", "m1", "json", "Report_Main_1"),
            ("cr1", "other", "json", "Something else"),
            ("cr2", "w2", "docx", "OCR extract of report cr2"),
            ("cr2", "shut", "docx", "OCR extract of report cr2"),
        ],
        closed=frozenset({"shut"}),
    )
    server = Server({"u/w1": paged, "u/m1": main, "u/w2": b"not a zip"})
    dry = world.run(server, dry_run=True)
    assert (dry.collected.todo, server.asked) == (3, [])
    result = world.run(server)
    assert result.is_ok and result.collected.fetched == 3 and sorted(server.asked) == ["u/m1", "u/w1", "u/w2"]
    assert world.body(unit("w1")) == paged and world.body(unit("m1", "report_main")) == main
    assert world.body(unit("w2")) == b"not a zip", "a file that cannot be read is kept as served all the same"
    assert [(r["file_id"], r["word_page"], r["text"], r["text_missing"]) for r in world.rows()] == [
        ("w1", 1, "one", None),
        ("w1", 2, "two", None),
        ("w2", None, None, "invalid"),
    ]
    assert "page" not in world.rows()[0]
    (row,) = world.rows("report_main")
    assert (row["file_id"], row["REPORT_ID"], row["REPORT_IS_OF_SITE_MINE"]) == ("m1", "cr1", '["mine/7"]')
    assert json.loads(row["open_report"]) == json.loads(main)["Open_Report"]

    server.asked.clear()
    again = world.run(server)
    assert (again.collected.todo, again.collected.held, server.asked) == (0, 3, [])
    assert again.rows == result.rows == 4 and len(world.chain()) == 1
    assert not list((tmp_path / "work" / "scratch").glob("*/*"))


def test_the_order_and_the_selection_are_parameters_of_the_run(tmp_path: Path) -> None:
    boxes = {"cr1": None, "cr2": [150.0, -25.0, 150.01, -24.99], "cr3": [140.0, -20.0, 140.01, -19.99]}
    world = World(tmp_path, {**boxes, "cr4": [138.0, -28.0, 153.0, -10.0]})
    anchors = tmp_path / "sites.parquet"
    pq.write_table(pa.table({"lon": [140.0, 150.0], "lat": [-20.0, -25.0], "depth_m": [30.0, None]}), anchors)
    server = Server({f"u/f-cr{n}": docx(para(f"report {n}")) for n in range(1, 5)})
    world.run(server, near=[anchors], within_km=5)
    assert server.asked == ["u/f-cr3"]  # cr2's mine records no depth
    world.run(server, near=[anchors], limit=2)
    assert server.asked == ["u/f-cr3", "u/f-cr2", "u/f-cr4"]  # cr4 covers the state; cr1 has no footprint
    world.run(server)
    assert server.asked[-1] == "u/f-cr1" and len(server.asked) == 4
    assert [r["text"] for r in world.rows()] == ["report 3", "report 2", "report 4", "report 1"]
    history = [json.loads(line) for line in (tmp_path / "work" / "runs.jsonl").read_text().splitlines()]
    assert history[0]["message"] == "near=['sites.parquet'] within_km=5 limit=None"
    assert all(s.params == {} for s in world.chain()), "the selection is not part of a snapshot's identity"


def test_a_pass_killed_inside_a_batch_refetches_that_batch_only(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 6)})
    bodies = {f"u/f-cr{n}": docx(para(f"report {n}")) for n in range(1, 6)}
    two = len(bodies["u/f-cr1"]) * 2
    with pytest.raises(KeyboardInterrupt):
        world.run(Server({**bodies, "u/f-cr4": KeyboardInterrupt()}), batch_bytes=two)
    assert [len(s.units) for s in world.chain()] == [2]
    server = Server(bodies)
    result = world.run(server, batch_bytes=two)
    assert server.asked == ["u/f-cr3", "u/f-cr4", "u/f-cr5"]
    assert [s.is_delta for s in world.chain()] == [True, True, True] and result.rows == 5
    assert [[r["file_id"] for r in world.rows(part=n)] for n in range(3)] == [
        ["f-cr1", "f-cr2"],
        ["f-cr3", "f-cr4"],
        ["f-cr5"],
    ]


def test_a_changed_file_goes_to_a_later_part_and_the_latest_row_wins(tmp_path: Path) -> None:
    world = World(tmp_path, {"cr1": None, "cr2": None})
    server = Server({"u/f-cr1": docx(para("first")), "u/f-cr2": docx(para("kept"))})
    world.run(server)
    first = (tmp_path / "store" / table_path(SOURCE, "ocr_text", 0)).read_bytes()
    server.files["u/f-cr1"] = docx(para("second"))
    server.asked.clear()
    world.list_tables(sizes={"f-cr1": 11}, snapshot="s2")
    world.run(server)
    assert server.asked == ["u/f-cr1"]
    assert (tmp_path / "store" / table_path(SOURCE, "ocr_text", 0)).read_bytes() == first
    assert world.body(unit("f-cr1")) == server.files["u/f-cr1"]
    assert world.body(unit("f-cr2")) == server.files["u/f-cr2"]
    latest = {r["file_id"]: r["text"] for r in world.rows()}  # parts in order: a later row replaces an earlier one
    assert latest == {"f-cr1": "second", "f-cr2": "kept"}


def test_a_failed_file_is_left_out_and_a_refusing_host_ends_the_pass(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 7)})
    refused = RefusedError("403")
    good = {f"u/f-cr{n}": docx(para(f"report {n}")) for n in (1, 2, 6)}
    server = Server({**good, **{f"u/f-cr{n}": refused for n in (3, 4, 5)}})
    result = world.run(server)
    assert (result.collected.fetched, result.collected.stopped, result.collected.errors) == (
        2,
        "refused",
        {"refused": 3},
    )
    assert "u/f-cr6" not in server.asked and len(asyncio.run(world.raw.units(SOURCE))) == 2 and not result.is_ok
    server.asked.clear()
    world.run(server)  # what failed before goes last, so the pass gets past the dead files
    assert server.asked == ["u/f-cr6", "u/f-cr3", "u/f-cr4", "u/f-cr5"]


def test_dead_files_at_the_head_of_the_order_do_not_stop_the_pass(tmp_path: Path) -> None:
    world = World(tmp_path, {f"cr{n}": None for n in range(1, 7)})
    gone = {f"u/f-cr{n}": UpstreamError("HTTP 404", status=404) for n in (1, 2, 3)}
    server = Server({**gone, **{f"u/f-cr{n}": docx(para(f"report {n}")) for n in (4, 5, 6)}})
    result = world.run(server)
    assert (result.collected.fetched, result.collected.failed, result.collected.stopped) == (3, 3, None)


def test_publish_and_verify_cover_the_whole_chain(tmp_path: Path) -> None:
    world = World(tmp_path, {"cr1": None, "cr2": None})
    world.run(Server({f"u/f-cr{n}": docx(para(f"report {n}")) for n in (1, 2)}), batch_bytes=1)
    assert len(world.chain()) == 2
    hub = Hub()
    repo = HfRepo(hub, SOURCE_REPO, add_op=Add, delete_op=Delete, filesystem=hub)
    report = publish(world.url, world.catalog, repo, [SOURCE])
    assert not report.failed and not report.held
    checked = verify(world.url, world.catalog, repo, SOURCE)
    assert (checked.is_ok, checked.bodies_ok, checked.tables_ok) == (True, 2, 4)
    head, _ = publish_module._remote(repo)  # pyright: ignore[reportPrivateUsage]
    text = repo.fetch("README.md", head, tmp_path / "card").read_text()
    assert f"`{SOURCE}`: a file that changed is in more than one table part" in text
    assert [p for p in asyncio.run(world.store.list(raw_prefix(SOURCE)))], "the packs are what was published"


def test_reads_grow_with_the_batches_not_with_their_square(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    batches = 10  # the counts are exact, so ten show the growth as well as fifty, at a fifth of the time
    world = World(tmp_path, {f"cr{n:02d}": None for n in range(batches)})
    server = Server({f"u/f-cr{n:02d}": docx(para(f"report {n}")) for n in range(batches)})
    reads: Counter[str] = Counter()
    read, footer = FsFiles.read, run_module._footer  # pyright: ignore[reportPrivateUsage]

    async def counted_read(store: FsFiles, path: str) -> bytes:
        reads[path.split("/")[0]] += 1
        return await read(store, path)

    async def counted_footer(store: Any, path: str) -> Any:
        reads["footer"] += 1
        return await footer(store, path)

    monkeypatch.setattr(FsFiles, "read", counted_read)
    monkeypatch.setattr(run_module, "_footer", counted_footer)
    world.run(server, batch_bytes=1)
    assert (len(world.chain()), reads["snapshots"] - batches, reads["footer"]) == (batches, 0, 0)
    reads.clear()
    world.run(server)  # nothing new: each snapshot is read once, and each part's two footers once
    assert (reads["snapshots"], reads["footer"]) == (batches, 2 * batches)


def test_the_default_part_and_a_whole_listing_are_written_as_before() -> None:
    table = Output("data", kind="table")
    assert published_path(table, LISTING) == table_path(LISTING, "data", 0)
    assert published_path(table, LISTING, 3) == table_path(LISTING, "data", 3)
    recorded = {
        "snapshot_id": "abcdefghijklmnopqrstuv2345",
        "source": LISTING,
        "parent": None,
        "watermark": {"value": None, "is_strong": False, "modified_at": None},
        "fetched_at": "2026-12-23T00:00:00+00:00",
        "is_complete": True,
        "params": {},
        "units": [
            {
                **dict.fromkeys(("unit_id", "sha256", "status", "resource", "table", "media_type", "ext"), "x"),
                "byte_count": 1,
                "part": "rows",
                "index": 0,
                "pack": None,
            }
        ],
    }
    written = Snapshot.from_json(recorded).to_json()
    assert json.loads(json.dumps(written)) == recorded
