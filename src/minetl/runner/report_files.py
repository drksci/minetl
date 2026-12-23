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
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
from pydantic import BaseModel, ConfigDict, Field

from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page, PageCache, Probe
from minetl.connectors.registry import connector
from minetl.contracts import unit_id
from minetl.core.errors import ChangedShapeError
from minetl.landing.ports import FetchUnit, UnitRecord
from minetl.producers.docx_text import VERSION, DocxError, docx_pages

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
JSON = "application/json"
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


class Select(BaseModel):
    """Which files are wanted and in what order: those nearest the points of a facet first."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    near: str  # a facet in the store with `lon` and `lat`
    has: str | None = None  # a column of it: only rows with a value above zero count; absent: every row
    within_km: float | None = None  # absent: every file


class CkanFilesOptions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    from_source: str = Field(alias="from")  # the `ckan` source whose tables list the files
    max_bytes: int = 268_435_456  # a larger file is recorded as failed, not truncated
    select: Select | None = None  # absent: every file, in id order


@connector("ckan_files")
class CkanFilesConnector:
    """A `landing.collection.CollectionConnector`. It has no pages: a collection is fetched file by file."""

    Options = CkanFilesOptions
    parse_version = str(VERSION)
    inputs: Mapping[str, tuple[str, ...]] = {
        "documents": ("urn", "native_id"),
        "document_files": ("document_urn", "file_id", "name", "format", "size_bytes", "modified_at", "urls", "is_open"),
    }

    def __init__(self, spec: ConnectorSpec, options: CkanFilesOptions, context: ConnectorContext) -> None:
        self.source_id = spec.source_id
        self.from_source = options.from_source
        self.max_bytes = options.max_bytes
        self.near = options.select.near if options.select else None
        self.has = options.select.has if options.select else None
        self.within_km = options.select.within_km if options.select else None
        self.cache: PageCache | None = None

    def listing(self, tables: Mapping[str, list[pa.Table]]) -> list[FetchUnit]:
        records = {r["urn"]: r["native_id"] for t in tables["documents"] for r in t.to_pylist()}
        out: dict[str, FetchUnit] = {}
        for table in tables["document_files"]:
            wanted = table.filter(pc.field("format").isin(["docx", "json"]) & pc.field("is_open"))
            for row in wanted.to_pylist():
                if row["format"] == "docx":
                    resource, media_type = "ocr_text", DOCX
                elif str(row["name"]).startswith("Report_Main"):
                    resource, media_type = "report_main", JSON
                else:
                    continue
                if not row["urls"]:
                    continue
                ident = unit_id(self.source_id, resource, "id", str(row["file_id"]))
                out.setdefault(
                    ident,
                    FetchUnit(
                        unit_id=ident,
                        resource=resource,
                        table=resource,
                        media_type=media_type,
                        urls=tuple(row["urls"]),
                        marker=f"{row['size_bytes']}/{row['modified_at']}",
                        size_bytes=row["size_bytes"],
                        record=records[row["document_urn"]],
                    ),
                )
        return list(out.values())

    def decode_files(self, files: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        words: list[dict[str, Any]] = []
        mains: list[dict[str, Any]] = []
        for unit, body in sorted(files, key=lambda f: f[0].unit_id):
            base = {"file_id": unit.unit_id.partition("/id:")[2], "sha256": unit.sha256}
            if unit.resource == "ocr_text":
                words += [{**base, **row} for row in _word_rows(body)]
            else:
                mains.append({**base, **_main_row(body)})
        return {
            "ocr_text": pa.Table.from_pylist(words, schema=OCR_SCHEMA),
            "report_main": pa.Table.from_pylist(mains, schema=MAIN_SCHEMA),
        }

    # -- the page protocol, which a collection does not have --------------------------------------------------------

    @property
    def state(self) -> Mapping[str, Any]:
        return {}

    def row_key(self, table: str) -> str | None:
        return None

    def probe(self) -> Probe:
        return Probe()

    def count(self) -> int | None:
        return None

    def pages(self) -> Iterator[Page]:
        raise ChangedShapeError(f"{self.source_id}: a collection is fetched file by file, not as pages")

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        raise ChangedShapeError(f"{self.source_id}: a collection is decoded from its files")


def _word_rows(body: bytes | Path) -> list[dict[str, Any]]:
    try:
        pages = docx_pages(body) or [(None, "")]
    except DocxError:
        return [{"word_page": None, "text": None, "text_missing": "invalid"}]
    return [{"word_page": page, "text": text, "text_missing": None} for page, text in pages]


def _main_row(body: bytes | Path) -> dict[str, Any]:
    try:
        data = cast("object", json.loads(body.read_bytes() if isinstance(body, Path) else body))
        report = cast("dict[str, Any]", cast("dict[str, Any]", data)["Open_Report"])
        ident, mines = report.get("REPORT_ID"), report.get("REPORT_IS_OF_SITE_MINE")
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"open_report_missing": "invalid"}
    return {
        "REPORT_ID": _text(ident),
        "REPORT_IS_OF_SITE_MINE": _text(mines),
        "open_report": json.dumps(report, ensure_ascii=False),
    }


def _text(value: object) -> str | None:
    """A string as given; anything else as its JSON text."""
    return value if value is None or isinstance(value, str) else json.dumps(value, ensure_ascii=False)
