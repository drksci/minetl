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
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
from pydantic import BaseModel, ConfigDict, Field

from minetl.connectors.kind import Ask, Body, Get, Kind, Traits, Unit
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Options
from minetl.connectors.registry import connector
from minetl.contracts import Missing, unit_id
from minetl.contracts.types import Storage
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
LISTED = "tables"  # the key of `known` under which the listing source's stored tables come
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

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    near: str
    """A facet in the store with `lon` and `lat`."""
    has: str | None = None
    """A column of it: only rows with a value above zero count; absent: every row."""
    within_km: float | None = None
    """Only files this near; absent: every file."""


class CkanFilesOptions(Options):
    from_source: str = Field(alias="from")
    """The `ckan` source whose tables list the files."""
    max_bytes: int = 268_435_456
    """A larger file is recorded as failed, not truncated."""
    select: Select | None = None
    """Which files come first; absent: every file, in id order."""


@connector("ckan_files")
class CkanFilesConnector(Kind):
    """A collection: the files a `ckan` source lists (`landing.collection.CollectionConnector`)."""

    traits = Traits(storage=(Storage.KEEP,))
    Options = CkanFilesOptions
    options: CkanFilesOptions
    is_whole = False
    parse_version = str(VERSION)
    inputs: Mapping[str, tuple[str, ...]] = {
        "documents": ("urn", "native_id"),
        "document_files": ("document_urn", "file_id", "name", "format", "size_bytes", "modified_at", "urls", "is_open"),
    }

    def __init__(self, spec: ConnectorSpec, options: CkanFilesOptions, context: ConnectorContext) -> None:
        super().__init__(spec, options, context)
        self.source_id = spec.source_id
        self.from_source = options.from_source
        self.max_bytes = options.max_bytes
        self.near = options.select.near if options.select else None
        self.has = options.select.has if options.select else None
        self.within_km = options.select.within_km if options.select else None

    def units(self, get: Get) -> Iterable[Unit]:
        """The listing source's stored tables, given as `known`: nothing is asked of the publisher."""
        return self._listed(cast("Mapping[str, list[pa.Table]]", self.context.known[LISTED]))

    def _listed(self, tables: Mapping[str, list[pa.Table]]) -> list[Unit]:
        records = {r["urn"]: r["native_id"] for t in tables["documents"] for r in t.to_pylist()}
        out: dict[str, Unit] = {}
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
                file_id, urls = str(row["file_id"]), row["urls"]
                ask = Ask(urls[0], alternates=tuple(urls[1:]), max_bytes=self.max_bytes)
                out.setdefault(
                    f"{resource}/{file_id}",
                    Unit(
                        resource,
                        file_id,
                        ask,
                        media_type,
                        version=f"{row['size_bytes']}/{row['modified_at']}",
                        size_bytes=row["size_bytes"],
                        at=records[row["document_urn"]],  # the record the file belongs to
                    ),
                )
        return list(out.values())

    def listing(self, tables: Mapping[str, list[pa.Table]]) -> list[FetchUnit]:
        return [
            FetchUnit(
                unit_id=unit_id(self.source_id, u.table, "id", u.key),
                resource=u.table,
                table=u.table,
                media_type=u.media_type,
                urls=(u.ask.url, *u.ask.alternates),
                marker=u.version,
                size_bytes=u.size_bytes,
                record=u.at,
            )
            for u in self._listed(tables)
        ]

    def decode_files(self, files: Iterable[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        return self.parse(
            Body(unit.resource, body, key=unit.unit_id.partition("/id:")[2], sha256=unit.sha256)
            for unit, body in sorted(files, key=lambda f: f[0].unit_id)
        )

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        words: list[dict[str, Any]] = []
        mains: list[dict[str, Any]] = []
        for body in bodies:
            base = {"file_id": body.key, "sha256": body.sha256}
            if body.table == "ocr_text":
                words += [{**base, **row} for row in _word_rows(body.data)]
            else:
                mains.append({**base, **_main_row(body.data)})
        return {
            "ocr_text": pa.Table.from_pylist(words, schema=OCR_SCHEMA),
            "report_main": pa.Table.from_pylist(mains, schema=MAIN_SCHEMA),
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
