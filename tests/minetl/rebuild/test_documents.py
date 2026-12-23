"""`document` and `chunk` from the publisher's Word text (s4-document-text, groups 2 to 4). The collection's and the
report source's tables are written as `decode` leaves them; `run` builds the rest."""

from __future__ import annotations

import asyncio
import dataclasses
import shutil
import unicodedata
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from test_minetl_documents import Web, package

from minetl.connectors.ckan import DOCUMENT_SCHEMA, FILE_SCHEMA
from minetl.contracts import facet_card_path, facet_path, source_card_path, table_path
from minetl.contracts.metadata import META_CONTENT, META_FETCHED
from minetl.core.arrow import parquet_bytes
from minetl.engine.stamp import table_hash
from minetl.landing.raw import StoreRaw
from minetl.producers.chunk import bert_tokenizer, chunk_text
from minetl.producers.text import FILE_COLUMNS, RECORD_COLUMNS
from minetl.runner import derived
from minetl.runner.catalog_tables import CatalogueError, definitions
from minetl.runner.report_files import MAIN_SCHEMA, OCR_SCHEMA
from minetl.runner.run import StoreReader, run
from minetl.store.files import FsFiles
from rebuild.test_cycle import FILES, GOOD, LISTING, Publishers, World, docx

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
SETTINGS = Path("minetl") / "rebuild"
FETCHED = "2026-12-01T02:03:04+00:00"

PROSE = (
    "The drilling programme tested the northern lode of the old copper mine near the creek. Results show "
    "malachite and chalcopyrite in quartz veins over 4.5 m from 32 m depth, with 1.2 % copper.\n"
    "Further work is planned for the next year, including mapping, sampling and a ground magnetic survey.\n"
)
LONG = PROSE * 30  # several chunks
GARBAGE = "~~ ## @@ )( ;; :: ^^ || " * 20


def _table(path: Path, rows: list[dict[str, Any]], schema: pa.Schema) -> None:
    table = pa.Table.from_pylist(rows, schema=schema)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(parquet_bytes(table, {META_CONTENT: table_hash(table), META_FETCHED: FETCHED}))


def _listing(store: Path, listing: str, names: dict[str, list[tuple[str, str]]]) -> None:
    """The report source's two tables: `names` is report -> its files as (file id, file name)."""
    documents: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    for n, listed in names.items():
        urn = f"urn:minetl:document:au/x/{n}"
        documents.append(
            {
                "urn": urn,
                "source_id": listing,
                "native_id": n,
                "title": f"Report {n}",
                "publisher_type": "permit-report-annual",
                "landing_url": f"https://example.org/{n}",
            }
        )
        files += [
            {
                "urn": f"{urn}/{file_id}",
                "document_urn": urn,
                "source_id": listing,
                "file_id": file_id,
                "name": name,
                "format": "json" if name.startswith("Report_Main") else "docx",
                "urls": ["u"],
                "is_open": True,
            }
            for file_id, name in listed
        ]
    _table(store / table_path(listing, "documents", 0), documents, DOCUMENT_SCHEMA)
    _table(store / table_path(listing, "document_files", 0), files, FILE_SCHEMA)


def _part(store: Path, part: int, sections: dict[str, list[str] | None], mains: list[str], source: str = FILES) -> None:
    """One part of the collection: file id -> its Word sections (None: not a readable file), and `Report_Main` ids."""
    words: list[dict[str, Any]] = []
    for file_id, texts in sections.items():
        base = {"file_id": file_id, "sha256": "a" * 64}
        if texts is None:
            words.append({**base, "text_missing": "invalid"})
        else:
            words += [{**base, "word_page": n, "text": t} for n, t in enumerate(texts, 1)]
    _table(store / table_path(source, "ocr_text", part), words, OCR_SCHEMA)
    _table(store / table_path(source, "report_main", part), [{"file_id": f} for f in mains], MAIN_SCHEMA)


REPORTS = {
    "cr1": [("w1", "OCR extract of report cr1"), ("m1", "Report_Main_1.json")],
    "cr2": [("w2", "OCR extract of report cr2")],
    "cr3": [("m3", "Report_Main_3.json")],  # no Word file
    "cr4": [("w4", "OCR extract of report cr4"), ("m4", "Report_Main_4.json")],  # Word file not yet fetched
    "cr5": [("w5", "OCR extract of report cr5")],
    "cr6": [("x6", "Appendix 1"), ("w6", "OCR extract of report cr6")],
    "cr7": [("w7", "OCR extract of report cr7")],
}
FIRST = {
    "w1": [LONG, "Ünusual 🜁 words: " + PROSE, "Plate 1"],
    "w2": [GARBAGE],
    "w5": None,
    "w6": [PROSE],
    "x6": [PROSE + "appendix"],
    "gone": [PROSE],  # no longer listed
}


def _store(tmp: Path) -> Path:
    store = tmp / "store"
    _listing(store, LISTING, REPORTS)
    _part(store, 0, FIRST, ["m1", "m3", "m4"])
    return store


def _run(tmp: Path, catalog: Path = CATALOG) -> Any:
    store = FsFiles(f"file://{tmp / 'store'}")
    report = asyncio.run(run(store, StoreRaw(store), tmp / "work", catalog, [], stages=("derived",)))
    return report


def _calls(report: Any) -> dict[str, int]:
    """The calls of the two producers this file is about; others declared beside them read the same listing."""
    mine = ("read_text", "chunk_text")
    return {name: n for stage in report.stages for name, n in stage.counts.calls.items() if name in mine}


def _rows(tmp: Path, facet: str, part: int = 0, partition: str = FILES) -> list[dict[str, Any]]:
    return pq.read_table(tmp / "store" / facet_path(facet, partition, part)).to_pylist()


def _count(text: str, vocabulary: set[str]) -> int:
    """BERT's uncased WordPiece count with `[CLS]` and `[SEP]`, written again here so that the producer's count is not
    checked by itself."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    spaced = "".join(
        f" {c} " if unicodedata.category(c).startswith("P") or (c.isascii() and not c.isalnum()) else c for c in plain
    )
    total = 2
    for word in spaced.split():
        start, pieces = 0, 0
        while start < len(word):
            end = len(word)
            while end > start and ("##" if start else "") + word[start:end] not in vocabulary:
                end -= 1
            if end == start:  # no piece fits: the whole word is one unknown
                pieces = 1
                break
            start, pieces = end, pieces + 1
        total += pieces
    return total


def test_documents_have_text_or_the_reason_they_have_none(tmp_path: Path) -> None:
    _store(tmp_path)
    report = _run(tmp_path)
    assert report.error is None, report.error
    found = {r["report_number"]: r for r in _rows(tmp_path, "document")}
    assert sorted(found) == ["cr1", "cr2", "cr3", "cr5", "cr6"]  # cr4 and cr7: their Word files are still to come
    assert {n: r["text_missing"] for n, r in found.items()} == {
        "cr1": None,
        "cr2": "pending",
        "cr3": "pending",
        "cr5": "invalid",
        "cr6": None,
    }
    assert all((r["text_origin"] == "publisher") == (r["text"] is not None) for r in found.values())
    one = found["cr1"]
    assert one["text"] == "\n".join(FIRST["w1"] or []), "the publisher's words, unaltered"
    assert one["usable_share"] == pytest.approx(2 / 3) and one["character_count"] == len(one["text"])
    assert (found["cr2"]["usable_share"], found["cr2"]["character_count"]) == (0.0, len(GARBAGE))
    assert found["cr3"]["file_sha256"] is None and found["cr3"]["usable_share"] is None
    assert found["cr6"]["text"] == PROSE, "the OCR extract, not the appendix"
    assert (one["id"], one["title"], one["type"]) == (
        "urn:minetl:document:au/x/cr1",
        "Report cr1",
        "permit-report-annual",
    )
    assert one["publisher"] == yaml.safe_load((CATALOG / "sources" / "au.yaml").read_text())[LISTING]["publisher"]
    assert one["accessed_at"].isoformat() == FETCHED and one["source_url"] == "https://example.org/cr1"
    assert (one["source"], one["licence"], one["origin"]) == (FILES, "CC-BY", "source")
    schema = pq.read_schema(tmp_path / "store" / facet_path("document", FILES, 0))
    assert schema.names == [
        *("id", "title", "publisher", "type", "report_number", "source_url", "accessed_at", "text", "text_origin"),
        *("text_missing", "word_pages", "usable_share", "character_count", "file_sha256"),
        *("row_hash", "source", "licence", "origin", "producer", "producer_version", "input_hash"),
    ]


def test_chunks_are_spans_with_the_word_files_page_and_an_exact_count(tmp_path: Path) -> None:
    _store(tmp_path)
    assert _run(tmp_path).error is None
    documents = {r["id"]: r for r in _rows(tmp_path, "document")}
    chunks = _rows(tmp_path, "chunk")
    settings = yaml.safe_load((CATALOG / SETTINGS / "document.yaml").read_text())["chunk"]
    vocabulary = set((CATALOG / SETTINGS / settings["tokenizer"]["file"]).read_text().split("\n"))
    assert len(chunks) > 5 and "page_id" not in chunks[0]
    assert {c["document_id"] for c in chunks} == {i for i, d in documents.items() if d["text"]}
    for chunk in chunks:
        document = documents[chunk["document_id"]]
        assert chunk["text"] == document["text"][chunk["span_start"] : chunk["span_end"]]
        starts = [p["span_start"] for p in document["word_pages"]]
        assert chunk["word_page"] == sum(s <= chunk["span_start"] for s in starts)  # pages here are numbered 1, 2, 3
        assert chunk["token_count"] == _count(chunk["text"], vocabulary) <= settings["target_tokens"]
        assert chunk["tokenizer"] == "bert-base-uncased" and chunk["origin"] == "derived"
    assert [c["id"] for c in chunks[:2]] == [f"urn:minetl:document:au/x/cr1/c{n}" for n in (0, 1)]
    assert max(c["word_page"] for c in chunks) > 1


def test_a_chunk_never_counts_past_its_target() -> None:
    settings = yaml.safe_load((CATALOG / SETTINGS / "document.yaml").read_text())["chunk"]
    vocabulary = (CATALOG / SETTINGS / settings["tokenizer"]["file"]).read_text()
    document = {"id": "d", "text": "ore " * 500, "word_pages": [{"span_start": 0, "word_page": None}]}
    rows = chunk_text(pa.Table.from_pylist([document]), bert_tokenizer(vocabulary), name="x", target_tokens=50)
    counts = cast("list[int]", rows["chunk"]["token_count"].to_pylist())
    assert max(counts) == 50 and sum(c - 2 for c in counts) == 500


def test_only_what_changed_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = _store(tmp_path)
    assert _calls(_run(tmp_path)) == {"read_text": 1, "chunk_text": 1}
    read: list[str] = []  # every read but what keys a part: its file ids and the listing's columns
    table = StoreReader.table

    async def seen(self: StoreReader, path: str, columns: Any = None) -> pa.Table:
        if columns not in (["file_id"], RECORD_COLUMNS, FILE_COLUMNS):
            read.append(path)
        return await table(self, path, columns)

    monkeypatch.setattr(StoreReader, "table", seen)
    assert _run(tmp_path).calls == 0 and read == [], "unchanged: no stored text is read"

    _part(store, 1, {"w7": [PROSE]}, [])
    second = _run(tmp_path)
    assert second.error is None and _calls(second) == {"read_text": 1, "chunk_text": 1}
    assert [p for p in read if "ocr_text" in p] == [table_path(FILES, "ocr_text", 1)]
    assert [r["report_number"] for r in _rows(tmp_path, "document", 1)] == ["cr7"]

    read.clear()
    bumped = dataclasses.replace(derived.text.CHUNK_TEXT, version=2)
    monkeypatch.setattr(derived.text, "CHUNK_TEXT", bumped)
    third = _run(tmp_path)
    assert third.error is None and _calls(third) == {"chunk_text": 2}
    assert sorted(read) == [facet_path("document", FILES, n) for n in (0, 1)], "no row of the publisher's tables"


def test_a_file_fetched_again_is_one_row_and_rebuilds_only_the_part_that_had_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path)
    _part(store, 1, {"w7": [PROSE]}, [])
    _part(store, 2, {"w4": [PROSE]}, [])
    assert _run(tmp_path).error is None
    built: list[list[str]] = []  # the file ids of the words each call of `read_text` was given
    read_text = derived.text.read_text

    def computed(words: pa.Table, *args: Any, **kwargs: Any) -> Any:
        built.append(sorted(set(cast("list[str]", words["file_id"].to_pylist()))))
        return read_text(words, *args, **kwargs)

    monkeypatch.setattr(derived.text, "read_text", computed)
    changed = PROSE + "A sentence the publisher added.\n"
    _part(store, 3, {"w1": [changed]}, ["m3"])  # a Word file and a `Report_Main`, both of part 0
    report = _run(tmp_path)
    assert report.error is None and _calls(report) == {"read_text": 2, "chunk_text": 2}
    assert sorted(built) == [["gone", "w2", "w5", "w6", "x6"], ["w1"]], "part 0 without what part 3 holds, and part 3"
    documents = [r for n in range(4) for r in _rows(tmp_path, "document", n)]
    assert sorted(r["report_number"] for r in documents) == ["cr1", "cr2", "cr3", "cr4", "cr5", "cr6", "cr7"]
    chunks = [r for n in range(4) for r in _rows(tmp_path, "chunk", n)]
    assert len({r["id"] for r in chunks}) == len(chunks)
    (one,) = [r for r in documents if r["report_number"] == "cr1"]
    mine = [r for r in chunks if r["document_id"] == one["id"]]
    assert one["text"] == changed and all(r["text"] == changed[r["span_start"] : r["span_end"]] for r in mine)
    assert mine and _rows(tmp_path, "chunk", 3) == mine


def test_a_new_listing_builds_only_the_parts_whose_reports_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path)
    _part(store, 1, {"w7": [PROSE]}, [])
    _part(store, 2, {"w4": [PROSE]}, [])
    assert _run(tmp_path).error is None

    def published() -> dict[str, tuple[bytes, int]]:
        return {
            f"{facet}/{n}": (path.read_bytes(), path.stat().st_mtime_ns)
            for facet in ("document", "chunk")
            for n in range(3)
            for path in [store / facet_path(facet, FILES, n)]
        }

    before = published()
    built: list[list[str]] = []
    read_text = derived.text.read_text

    def computed(words: pa.Table, *args: Any, **kwargs: Any) -> Any:
        built.append(sorted(set(cast("list[str]", words["file_id"].to_pylist()))))
        return read_text(words, *args, **kwargs)

    monkeypatch.setattr(derived.text, "read_text", computed)
    listed = {**REPORTS, "cr8": [("w8", "OCR extract of report cr8")]}  # a new report, its file not yet fetched
    _listing(store, LISTING, listed)
    report = _run(tmp_path)
    assert report.error is None and _calls(report) == {} and published() == before, "no report that is here changed"

    # the next week's listing also words the title of one report of part 2 differently
    documents = store / table_path(LISTING, "documents", 0)
    rows = pq.read_table(documents).to_pylist()
    for row in rows:
        if row["native_id"] == "cr4":
            row["title"] = "Report cr4, revised"
    _table(documents, rows, DOCUMENT_SCHEMA)
    report = _run(tmp_path)
    assert report.error is None and _calls(report) == {"read_text": 1, "chunk_text": 1} and built == [["w4"]]
    after = published()
    assert [name for name in before if after[name] != before[name]] == ["document/2", "chunk/2"]
    assert [r["title"] for r in _rows(tmp_path, "document", 2)] == ["Report cr4, revised"]


def test_one_part_is_loaded_and_computed_at_a_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = _store(tmp_path)
    for n in range(1, 8):
        _part(store, n, {"w7": [PROSE]}, [])
    events: list[str] = []
    table, read_text = StoreReader.table, derived.text.read_text

    async def seen(self: StoreReader, path: str, columns: Any = None) -> pa.Table:
        if "ocr_text" in path and columns != ["file_id"]:
            events.append("load")
        return await table(self, path, columns)

    def computed(*args: Any, **kwargs: Any) -> Any:
        events.append("computed")
        return read_text(*args, **kwargs)

    monkeypatch.setattr(StoreReader, "table", seen)
    monkeypatch.setattr(derived.text, "read_text", computed)
    assert _run(tmp_path).error is None
    assert events == ["load", "computed"] * 8


def test_one_bad_collection_leaves_the_others_built(tmp_path: Path) -> None:
    store, catalog, other = _store(tmp_path), tmp_path / "catalog", "au_nsw_report_files"
    shutil.copytree(CATALOG, catalog)
    settings = catalog / SETTINGS / "document.yaml"
    settings.write_text(settings.read_text().replace(f"[{FILES}]", f"[{other}, {FILES}]"))
    sources = catalog / "sources" / "au.yaml"
    entries = yaml.safe_load(sources.read_text())
    added = {other: {**entries[FILES], "options": {"from": "au_nsw_reports"}}, "au_nsw_reports": entries[LISTING]}
    sources.write_text(sources.read_text() + yaml.safe_dump(added))
    _part(store, 0, {"w": [PROSE]}, [], source=other)  # its listing source has no tables
    report = _run(tmp_path, catalog)
    assert [k for k in report.failed] == [f"read_text {other}"]
    assert "au_nsw_reports has no tables" in str(report.failed[f"read_text {other}"])
    assert len(_rows(tmp_path, "document")) == 5 and _rows(tmp_path, "chunk")


def test_a_facet_without_a_summary_does_not_load(tmp_path: Path) -> None:
    found = definitions(CATALOG)
    assert found is not None and {"document", "chunk"} <= set(found[0])
    for kind, name in (("facets", "chunk"), ("properties", "text_origin")):
        catalog = tmp_path / name
        (catalog / SETTINGS).mkdir(parents=True)
        data = yaml.safe_load((CATALOG / SETTINGS / "facets.yaml").read_text())
        del data[kind][name]["summary"]
        (catalog / SETTINGS / "facets.yaml").write_text(yaml.safe_dump(data))
        with pytest.raises(CatalogueError, match=f"{name} has no summary"):
            definitions(catalog)


def test_a_run_publishes_the_documents_and_chunks_of_fetched_word_files(tmp_path: Path) -> None:
    packages = [package(f"cr{n}", f"Report {n}") for n in (1, 2)]
    routes: dict[str, Any] = {}
    for p in packages:
        for r in p["resources"]:
            r["format"] = "docx"
            routes[r["download_url"]] = docx(PROSE.replace("\n", " ") + p["name"])
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(Web(packages, routes)))
    assert world.run() == 0, world.lines
    published = world.facets_repo.tree()
    for facet in ("document", "chunk"):
        assert facet_path(facet, FILES, 0) in published and facet_card_path(facet) in published
    assert source_card_path(FILES) in published
    head = world.facets_repo.head()
    world.lines.clear()
    assert world.run() == 0 and world.facets_repo.head() == head
    assert not [
        line for line in world.lines if line.startswith(("read_text", "chunk_text")) and " calls=0 " not in line
    ]
