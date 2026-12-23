"""Takes each report's text from the publisher's own copy of it, one row a document.

The `read_text` producer. Pure: tables in, a table out.

The text is that of the publisher's OCR Word file, its sections joined by a newline; nothing in it is altered. A report
has one Word file read: the one named `OCR extract ...` where it has one (the others are the authors' own files and
appendices), else its first by name. The choice is made from the publisher's listing, so it does not depend on what
has arrived and one report never has rows from two files.

Bibliographic properties are as the report source's `documents` table words them.

The text is checked for use (D102), each Word section by itself; a document is usable when enough of its sections are.
"""

from __future__ import annotations

import string
import unicodedata
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc

from minetl.contracts.states import Cost
from minetl.producers.spec import Output, ProducerSpec

READ_TEXT = ProducerSpec(
    id="read_text",
    version=2,
    outputs=(Output("document", id=("document_id",), unhashed=("accessed_at",)),),
    cost=Cost.CPU,
)
WORD_NAME = "OCR extract"  # how the publisher names the file its OCR made
MAIN_NAME = "Report_Main"
RECORD_COLUMNS = ("urn", "native_id", "title", "publisher_type", "landing_url")
FILE_COLUMNS = ("document_urn", "file_id", "name", "format", "urls", "is_open")

DOCUMENT_SCHEMA = pa.schema(
    [
        ("document_id", pa.string()),
        ("title", pa.string()),
        ("publisher", pa.string()),
        ("type", pa.string()),
        ("report_number", pa.string()),
        ("source_url", pa.string()),
        ("accessed_at", pa.timestamp("us", tz="UTC")),
        ("text", pa.string()),
        ("text_origin", pa.string()),
        ("text_missing", pa.string()),
        ("word_pages", pa.list_(pa.struct([("span_start", pa.int32()), ("word_page", pa.int32())]))),
        ("usable_share", pa.float64()),
        ("character_count", pa.int64()),
        ("file_sha256", pa.string()),
    ]
)


@dataclass(frozen=True)
class Usability:
    min_characters: int
    min_word_share: float  # of the tokens: alphabetic or numeric once punctuation is set aside
    max_control_share: float  # of the characters
    min_usable_sections: float  # of a document's Word sections


@dataclass(frozen=True)
class Reports:
    """What the report source lists, cut to the reports whose text can be asked for."""

    records: Mapping[str, Mapping[str, Any]]  # document urn -> its `documents` row
    word_files: Mapping[str, str]  # file id -> urn: the one Word file a report's text is read from
    main_files: Mapping[str, str]  # file id -> urn: the `Report_Main` of a report that has no Word file


def reports(documents: Sequence[pa.Table], files: Sequence[pa.Table]) -> Reports:
    """The listing, from the parts of the report source's two tables (their columns `RECORD_COLUMNS` and
    `FILE_COLUMNS`); a later part's row is the current one."""
    listed: dict[str, tuple[str, str, str]] = {}  # file id -> urn, name, format: one for every file, so no dicts
    for table in files:
        wanted = pc.field("format").isin(["docx", "json"]) & pc.field("is_open")
        found = table.filter(wanted)
        # a file with nowhere to fetch from is no file
        found = found.filter(pc.greater(pc.list_value_length(found["urls"]), pa.scalar(0, pa.int32())))
        columns = [found[c].to_pylist() for c in ("file_id", "document_urn", "name", "format")]
        listed.update({file_id: (urn, str(name), kind) for file_id, urn, name, kind in zip(*columns, strict=True)})
    words: dict[str, tuple[bool, str, str]] = {}
    mains: dict[str, str] = {}
    for file_id, (urn, name, kind) in listed.items():
        if kind == "docx":
            key = (not name.startswith(WORD_NAME), name, file_id)
            words[urn] = min(key, words.get(urn, key))
        elif name.startswith(MAIN_NAME):
            mains[urn] = min(file_id, mains.get(urn, file_id))
    mains = {urn: file_id for urn, file_id in mains.items() if urn not in words}
    urns = pa.array(sorted({*words, *mains}), pa.string())
    records: dict[str, Mapping[str, Any]] = {}
    for table in documents:
        records.update({r["urn"]: r for r in table.filter(pc.is_in(table["urn"], value_set=urns)).to_pylist()})
    return Reports(
        records,
        {key[2]: urn for urn, key in words.items() if urn in records},
        {file_id: urn for urn, file_id in mains.items() if urn in records},
    )


def of_files(listing: Reports, file_ids: Collection[str]) -> Reports:
    """The listing cut to what the text of these files can be asked of: all `read_text` reads of it for them."""
    words = {f: listing.word_files[f] for f in file_ids if f in listing.word_files}
    mains = {f: listing.main_files[f] for f in file_ids if f in listing.main_files}
    records = {urn: listing.records[urn] for urn in {*words.values(), *mains.values()}}
    return Reports(records, words, mains)


def is_usable(text: str, rules: Usability) -> bool:
    """D102's check of one section."""
    tokens = text.split()
    if len(text) < rules.min_characters or not tokens:
        return False
    words = sum("".join(c for c in t if c not in string.punctuation).isalnum() for t in tokens)
    control = sum(unicodedata.category(c) == "Cc" and c not in "\n\t\r" for c in text)
    return words >= rules.min_word_share * len(tokens) and control < rules.max_control_share * len(text)


def _from_sections(sections: Sequence[Mapping[str, Any]], rules: Usability) -> dict[str, Any]:
    """The text properties of one Word file's `ocr_text` rows, in the order they are in."""
    out: dict[str, Any] = {"file_sha256": sections[0]["sha256"]}
    if sections[0]["text_missing"]:
        return {**out, "text_missing": sections[0]["text_missing"]}
    texts = [str(s["text"]) for s in sections]
    text = "\n".join(texts)
    share = sum(is_usable(t, rules) for t in texts) / len(texts)
    out |= {"usable_share": share, "character_count": len(text)}
    if share < rules.min_usable_sections:
        return {**out, "text_missing": "pending"}
    pages, start = list[dict[str, Any]](), 0
    for section, one in zip(sections, texts, strict=True):
        pages.append({"span_start": start, "word_page": section["word_page"]})
        start += len(one) + 1
    return {**out, "text": text, "text_origin": "publisher", "word_pages": pages}


def read_text(
    words: pa.Table,
    main_ids: Sequence[str],
    listing: Reports,
    *,
    publisher: str,
    rules: Usability,
    accessed_at: datetime | None,
) -> dict[str, pa.Table]:
    """One part of the collection: `words` is its `ocr_text` rows, `main_ids` the file ids of its `report_main` rows."""
    sections: dict[str, list[Mapping[str, Any]]] = {}
    ids = cast("list[str]", words["file_id"].to_pylist())
    wanted = [i for i, file_id in enumerate(ids) if file_id in listing.word_files]
    for row in words.take(pa.array(wanted, pa.int64())).to_pylist():
        sections.setdefault(row["file_id"], []).append(row)
    found = {listing.word_files[f]: _from_sections(rows, rules) for f, rows in sections.items()}
    found |= {listing.main_files[f]: {"text_missing": "pending"} for f in main_ids if f in listing.main_files}

    rows: list[dict[str, Any]] = []
    for urn, text in sorted(found.items()):
        record = listing.records[urn]
        rows.append(
            {
                "document_id": urn,
                "title": record["title"],
                "publisher": publisher,
                "type": record["publisher_type"],
                "report_number": record["native_id"],
                "source_url": record["landing_url"],
                "accessed_at": accessed_at,
                **text,
            }
        )
    return {"document": pa.Table.from_pylist(rows, schema=DOCUMENT_SCHEMA)}
