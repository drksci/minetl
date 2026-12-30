"""The `ckan_files` connector kind: the files of the records a `ckan` source lists, as a collection.

It is a rebuild package's connector, not one of `minetl.connectors`: it reads the rebuild's snapshots and producers,
which the frozen pipeline's packages do not import. Importing this module registers it; `run` does so.

Nothing is asked of the publisher to list them: the listing is that source's `document_files` table as already stored,
and only the files of open records are taken. Two resources: `ocr_text`, the publisher's OCR Word file of a report, and
`report_main`, its `Report_Main` JSON. A unit is one file, named by the publisher's file id; its change marker is the
size and modified time the listing gives, so a changed file is fetched again and an unchanged one never.

`decode` turns stored files into the two tables with no network. `word_page` is the page as numbered in the publisher's
Word file, not the scan's page. `report_main` keeps what the publisher gave: the whole `Open_Report` object as JSON
text, with its id and its mine links beside it.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, ClassVar, cast

import pyarrow as pa
import pyarrow.compute as pc

from minetl.connectors.ckan import DOCUMENT_FILES, DOCUMENTS, file_marker
from minetl.connectors.kind import LISTED, Ask, Body, Collection, Get, Traits, Unit
from minetl.connectors.ports import JSON
from minetl.connectors.registry import connector
from minetl.contracts import Missing, Storage
from minetl.producers.docx_text import VERSION, DocxError, docx_pages

OCR_TEXT = "ocr_text"  # the resources of the collection
REPORT_MAIN = "report_main"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
OCR_SCHEMA = pa.schema(
    [
        ("file_id", pa.string()),
        pa.field("word_page", pa.int32(), metadata={"description": "page as numbered in the publisher's Word file"}),
        ("text", pa.string()),
        ("text_missing", pa.string()),
        ("sha256", pa.string()),
    ]
)
MAIN_SCHEMA = pa.schema(
    [
        ("file_id", pa.string()),
        ("REPORT_ID", pa.string()),
        ("REPORT_IS_OF_SITE_MINE", pa.string()),
        ("open_report", pa.string()),
        ("open_report_missing", pa.string()),
        ("sha256", pa.string()),
    ]
)


@connector("ckan_files")
class CkanFilesConnector(Collection):
    """A collection: the files a `ckan` source lists."""

    traits = Traits(storage=(Storage.KEEP,))
    parse_version = str(VERSION)
    inputs: ClassVar[Mapping[str, tuple[str, ...]]] = {
        DOCUMENTS: ("urn", "native_id"),
        DOCUMENT_FILES: ("document_urn", "file_id", "name", "format", "size_bytes", "modified_at", "urls", "is_open"),
    }

    def units(self, get: Get) -> Iterable[Unit]:
        """The listing source's stored tables, given as `known`: nothing is asked of the publisher."""
        tables = cast("Mapping[str, list[pa.Table]]", self.context.known[LISTED])
        records = {r["urn"]: r["native_id"] for t in tables[DOCUMENTS] for r in t.to_pylist()}
        out: dict[str, Unit] = {}
        for table in tables[DOCUMENT_FILES]:
            wanted = table.filter(pc.field("format").isin(["docx", "json"]) & pc.field("is_open"))
            for row in wanted.to_pylist():
                if row["format"] == "docx":
                    resource, media_type = OCR_TEXT, DOCX
                elif str(row["name"]).startswith("Report_Main"):
                    resource, media_type = REPORT_MAIN, JSON
                else:
                    continue
                if not row["urls"]:
                    continue
                file_id, urls = str(row["file_id"]), row["urls"]
                ask = Ask(urls[0], alternates=tuple(urls[1:]), max_bytes=self.options.max_bytes)
                out.setdefault(
                    f"{resource}/{file_id}",
                    Unit(
                        resource,
                        file_id,
                        ask,
                        media_type,
                        version=file_marker(row["size_bytes"], row["modified_at"]),
                        size_bytes=row["size_bytes"],
                        at=records[row["document_urn"]],  # the record the file belongs to
                    ),
                )
        return list(out.values())

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        words: list[dict[str, Any]] = []
        mains: list[dict[str, Any]] = []
        for body in bodies:
            base = {"file_id": body.key, "sha256": body.sha256}
            if body.table == OCR_TEXT:
                words += [{**base, **row} for row in _word_rows(body.data)]
            else:
                mains.append({**base, **_main_row(body.data)})
        return {
            OCR_TEXT: pa.Table.from_pylist(words, schema=OCR_SCHEMA),
            REPORT_MAIN: pa.Table.from_pylist(mains, schema=MAIN_SCHEMA),
        }


def _word_rows(body: bytes | Path) -> list[dict[str, Any]]:
    try:
        pages = docx_pages(body) or [(None, "")]
    except DocxError:
        return [{"word_page": None, "text": None, "text_missing": Missing.INVALID.value}]
    return [{"word_page": page, "text": text, "text_missing": None} for page, text in pages]


def _main_row(body: bytes | Path) -> dict[str, Any]:
    try:
        data = cast("object", json.loads(body.read_bytes() if isinstance(body, Path) else body))
        report = cast("dict[str, Any]", cast("dict[str, Any]", data)["Open_Report"])
        ident, mines = report.get("REPORT_ID"), report.get("REPORT_IS_OF_SITE_MINE")
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"open_report_missing": Missing.INVALID.value}
    return {
        "REPORT_ID": _text(ident),
        "REPORT_IS_OF_SITE_MINE": _text(mines),
        "open_report": json.dumps(report, ensure_ascii=False),
    }


def _text(value: object) -> str | None:
    """A string as given; anything else as its JSON text."""
    return value if value is None or isinstance(value, str) else json.dumps(value, ensure_ascii=False)
