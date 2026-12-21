"""The statement table: one row per value a source states about a site, with where it came from (D77, D149).

A statement is never edited and never overwritten by another: two sources that disagree give two statements.
Exactly one value family is filled, as `value_type` says. Columns are fixed and typed, so the same input gives the
same bytes (`parquet_bytes`).

| value_type | filled columns                                        |
|------------|-------------------------------------------------------|
| text       | v_text                                                |
| number     | v_num (v_num_min, v_num_max, v_unit, v_qualifier)     |
| term       | v_term_vocab, v_term_code (None: unmapped), v_term_match, v_text (the publisher's word) |
| position   | v_lon, v_lat, v_accuracy_m, v_crs                     |
| period     | v_start, v_end (ISO, year or day), v_precision, v_text (the publisher's label) |
| ref        | v_ref_kind, v_ref_key, v_text (the publisher's reference) |
"""

from __future__ import annotations

import hashlib
import io
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

STATEMENT_SCHEMA = pa.schema(
    [
        ("statement_id", pa.string()),
        ("site_key", pa.string()),  # the occurrence number, int_text
        ("source_id", pa.string()),
        ("source_table", pa.string()),
        ("source_row", pa.int32()),
        ("source_column", pa.string()),
        ("attribute", pa.string()),
        ("emit_key", pa.string()),
        ("of_term", pa.string()),
        ("value_type", pa.string()),
        ("v_text", pa.string()),
        ("v_num", pa.float64()),
        ("v_num_min", pa.float64()),
        ("v_num_max", pa.float64()),
        ("v_unit", pa.string()),
        ("v_qualifier", pa.string()),
        ("v_term_vocab", pa.string()),
        ("v_term_code", pa.string()),
        ("v_term_match", pa.string()),
        ("v_lon", pa.float64()),
        ("v_lat", pa.float64()),
        ("v_accuracy_m", pa.float64()),
        ("v_crs", pa.string()),
        ("v_start", pa.string()),
        ("v_end", pa.string()),
        ("v_precision", pa.string()),
        ("v_ref_kind", pa.string()),
        ("v_ref_key", pa.string()),
        ("origin", pa.string()),  # source | derived
        ("confidence", pa.float64()),
        ("basis", pa.string()),  # "column Mine Status" or "rule dimensions_v1 on WORK_EXTENT"
        ("rule", pa.string()),
        ("rule_version", pa.int32()),
        ("note", pa.string()),
        ("mapping_version", pa.int32()),
        ("retrieved_at", pa.timestamp("s", tz="UTC")),
    ]
)
COLUMNS = STATEMENT_SCHEMA.names
VALUE_COLUMNS = tuple(n for n in COLUMNS if n.startswith("v_"))
VALUE_TYPES = ("text", "number", "term", "position", "period", "ref")


class StatementBuilder:
    """Collects statements column-wise; `table()` returns them in emit order with unique ids."""

    def __init__(self, source_id: str, mapping_version: int, retrieved_at: datetime) -> None:
        self.source_id = source_id
        self.mapping_version = mapping_version
        self.retrieved_at = retrieved_at.astimezone(UTC).replace(microsecond=0)
        self._cols: dict[str, list[Any]] = {c: [] for c in COLUMNS}
        self._seen: Counter[str] = Counter()
        self.per_table: Counter[str] = Counter()

    def __len__(self) -> int:
        return len(self._cols["statement_id"])

    def emit(
        self,
        *,
        site_key: str,
        table: str,
        row: int,
        column: str,
        attribute: str,
        value_type: str,
        origin: str = "source",
        confidence: float = 1.0,
        basis: str | None = None,
        rule: str | None = None,
        rule_version: int | None = None,
        emit_key: str | None = None,
        of_term: str | None = None,
        note: str | None = None,
        **values: Any,
    ) -> None:
        if value_type not in VALUE_TYPES:
            raise ValueError(f"unknown value_type {value_type!r}")
        base = f"{self.source_id}|{table}|{row}|{column}|{attribute}|{emit_key or ''}|{of_term or ''}"
        n = self._seen[base]
        self._seen[base] += 1
        sid = hashlib.sha1((base + (f"|{n}" if n else "")).encode()).hexdigest()[:16]
        c = self._cols
        c["statement_id"].append(sid)
        c["site_key"].append(site_key)
        c["source_id"].append(self.source_id)
        c["source_table"].append(table)
        c["source_row"].append(row)
        c["source_column"].append(column)
        c["attribute"].append(attribute)
        c["emit_key"].append(emit_key)
        c["of_term"].append(of_term)
        c["value_type"].append(value_type)
        c["origin"].append(origin)
        c["confidence"].append(round(confidence, 4))
        c["basis"].append(basis or f"column {column}")
        c["rule"].append(rule)
        c["rule_version"].append(rule_version)
        c["note"].append(note)
        c["mapping_version"].append(self.mapping_version)
        c["retrieved_at"].append(self.retrieved_at)
        for name in VALUE_COLUMNS:
            c[name].append(values.pop(name[2:], None))
        if values:
            raise ValueError(f"unknown value fields {sorted(values)}")
        self.per_table[table] += 1

    def table(self) -> pa.Table:
        return pa.Table.from_pydict(self._cols, schema=STATEMENT_SCHEMA)


def parquet_bytes(table: pa.Table, metadata: dict[str, str]) -> bytes:
    """Deterministic Parquet: fixed codec, row-group size and version, no clock, metadata sorted."""
    table = table.replace_schema_metadata({k: metadata[k] for k in sorted(metadata)})
    sink = io.BytesIO()
    pq.write_table(  # pyright: ignore[reportUnknownMemberType]
        table,
        sink,
        compression="zstd",
        compression_level=9,
        row_group_size=100_000,
        version="2.6",
        data_page_version="2.0",
        use_dictionary=True,
        write_statistics=True,
        store_schema=True,
    )
    return sink.getvalue()


def concat(tables: Iterable[pa.Table]) -> pa.Table:
    return pa.concat_tables(list(tables)).combine_chunks()
