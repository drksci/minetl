"""Tables to JSON, CSV and Parquet, over pyarrow."""

from __future__ import annotations

import io
import json
from typing import Any, cast

import pyarrow as pa
import pyarrow.csv as pacsv

from minetl.core.arrow import parquet_bytes, read_parquet_bytes
from minetl.requests.renditions import ConversionError

PARQUET = "application/vnd.apache.parquet"
JSON = "application/json"


class TableConverter:
    sources = frozenset({PARQUET})
    version = "1"

    def __init__(self, target: str) -> None:
        self.target = target

    def convert(self, data: bytes, source_media_type: str) -> bytes:
        table = read_parquet_bytes(data)
        sink = io.BytesIO()
        if self.target == "text/csv":
            pacsv.write_csv(table, sink)
        else:
            rows = table.to_pylist()
            sink.write(
                (
                    json.dumps({"rows": rows, "count": len(rows)}, default=str, ensure_ascii=False, indent=2) + "\n"
                ).encode()
            )
        return sink.getvalue()


class ParquetFromJson:
    """Rows as JSON to Parquet: the third table form for a result stored as JSON (an analysis)."""

    sources = frozenset({JSON})
    target = PARQUET
    version = "1"

    def convert(self, data: bytes, source_media_type: str) -> bytes:
        payload = cast("object", json.loads(data))
        rows = cast("dict[str, object]", payload).get("rows") if isinstance(payload, dict) else payload
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in cast("list[object]", rows)):
            raise ConversionError("the JSON is not a list of rows", code="not_tabular")
        return parquet_bytes(pa.Table.from_pylist(cast("list[dict[str, Any]]", rows)), {})
