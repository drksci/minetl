"""The reports pass over small Word files made here: pages, order, resume without refetching, bad files."""

from __future__ import annotations

import asyncio
import io
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import table_path
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import RefusedError
from minetl.core.http import HttpResponse
from minetl.core.ids import document_urn
from minetl.producers.docx_text import docx_pages
from minetl.runner.reports import extract_reports, work_list
from minetl.store.files import FsFiles

SOURCE = "au_qld_gsq_reports"
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'


def docx(body: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}{MC}><w:body>{body}</w:body></w:document>")
    return out.getvalue()


def para(text: str, extra: str = "", section: str = "") -> str:
    props = f"<w:pPr><w:sectPr>{section}</w:sectPr></w:pPr>" if section else ""
    return f"<w:p>{props}<w:r><w:t>{text}</w:t>{extra}</w:r></w:p>"


class Server:
    """Serves each report's file from its URL and counts what was asked."""

    def __init__(self, files: Mapping[str, bytes | Exception]) -> None:
        self.files, self.asked = files, []

    def get(self, url: str, params: Any = None, **kw: Any) -> HttpResponse:
        self.asked.append(url)
        reply = self.files[url]
        if isinstance(reply, Exception):
            raise reply
        return HttpResponse(200, {}, reply)


def tables(tmp_path: Path, reports: Mapping[str, list[float] | None]) -> FsFiles:
    """The metadata tables of some reports, each with one docx."""
    store = FsFiles(f"file://{tmp_path}/store")
    urns = {r: str(document_urn(SOURCE, r)) for r in reports}
    docs = pa.table(
        {"urn": list(urns.values()), "native_id": list(reports), "bbox": list(reports.values())},
        schema=pa.schema([("urn", pa.string()), ("native_id", pa.string()), ("bbox", pa.list_(pa.float64()))]),
    )
    files = pa.table(
        {
            "document_urn": list(urns.values()),
            "file_id": [f"f-{r}" for r in reports],
            "format": ["docx"] * len(reports),
            "size_bytes": [10] * len(reports),
            "modified_at": ["2020-01-01"] * len(reports),
            "urls": [[f"u/{r}"] for r in reports],
        }
    )
    for name, table in (("documents", docs), ("document_files", files)):
        asyncio.run(store.write(table_path(SOURCE, name, 0), parquet_bytes(table, {})))
    return store


def run(store: FsFiles, tmp_path: Path, server: Server, **kw: Any) -> Any:
    return asyncio.run(extract_reports(store, tmp_path / "work", SOURCE, server, licence="CC-BY-4.0", **kw))


def parts(store: FsFiles) -> list[dict[str, Any]]:
    paths = asyncio.run(store.list(f"facets/page/{SOURCE}"))
    return [r for p in paths for r in pq.read_table(store.local_path(p)).to_pylist()]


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


def test_reports_near_underground_workings_come_first_and_those_without_a_footprint_last(tmp_path: Path) -> None:
    store = tables(
        tmp_path,
        {
            "cr1": None,
            "cr2": [150.0, -25.0, 150.1, -24.9],
            "cr3": [140.0, -20.0, 140.01, -19.99],
            "cr4": [138.0, -28.0, 153.0, -10.0],
        },
    )
    anchors = tmp_path / "sites.parquet"
    pq.write_table(pa.table({"lon": [140.0, 150.0], "lat": [-20.0, -25.0], "depth_m": [30.0, None]}), anchors)
    order = [w.report_id for w in asyncio.run(work_list(store, SOURCE, [anchors]))]
    assert order == ["cr3", "cr2", "cr4", "cr1"]  # cr2's mine records no depth; cr4 covers the state


def test_a_stopped_pass_goes_on_and_fetches_nothing_twice(tmp_path: Path) -> None:
    store = tables(tmp_path, {"cr1": None, "cr2": None, "cr3": None})
    server = Server({f"u/cr{n}": docx(para(f"report {n}")) for n in (1, 2, 3)})
    assert run(store, tmp_path, server, dry_run=True).todo == 3 and server.asked == []
    run(store, tmp_path, server, limit=1)
    assert run(store, tmp_path, server).fetched == 2
    again = run(store, tmp_path, server)
    assert (again.done, again.todo, server.asked) == (3, 0, ["u/cr1", "u/cr2", "u/cr3"])
    rows = parts(store)
    assert [r["text"] for r in rows] == ["report 1", "report 2", "report 3"] and {
        r["producer_version"] for r in rows
    } == {2}


def test_a_bad_file_is_recorded_and_passed_over_and_refusals_stop_the_pass(tmp_path: Path) -> None:
    store = tables(tmp_path, {f"cr{n}": None for n in range(1, 7)})
    refused = RefusedError("403")
    good = {"u/cr2": docx(para("fine")), "u/cr6": docx(para("later"))}
    server = Server({"u/cr1": b"not a zip", **good, **{f"u/cr{n}": refused for n in (3, 4, 5)}})
    result = run(store, tmp_path, server)
    assert (result.fetched, result.stopped, result.errors) == (1, "refused", {"invalid": 1, "refused": 3})
    assert "u/cr6" not in server.asked
    assert [(r["report_id"], r["text_missing"]) for r in parts(store)] == [("cr1", "invalid"), ("cr2", None)]
    server.asked.clear()
    again = run(store, tmp_path, server)  # what failed before goes last, so the pass gets past the dead files
    assert (again.fetched, again.stopped, server.asked) == (1, "refused", ["u/cr6", "u/cr3", "u/cr4", "u/cr5"])
    assert run(store, tmp_path, server, dry_run=True).todo == 3  # refused files are asked again, the bad one is not


def test_no_column_states_the_scans_page(tmp_path: Path) -> None:
    store = tables(tmp_path, {"cr1": None, "cr2": None})
    paged = para("one", section='<w:type w:val="nextPage"/>') + para("two", section='<w:type w:val="nextPage"/>')
    run(store, tmp_path, Server({"u/cr1": docx(paged), "u/cr2": docx(para("no breaks"))}))
    rows = parts(store)
    assert "page" not in rows[0]
    assert [(r["report_id"], r["word_page"], r["id"].removeprefix(r["document_id"])) for r in rows] == [
        ("cr1", 1, "/w1"),
        ("cr1", 2, "/w2"),
        ("cr2", None, ""),
    ]
