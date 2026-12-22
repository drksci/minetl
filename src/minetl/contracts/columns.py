"""The columns every facet row carries (NAMING.md section 4), in the order they are appended."""

from __future__ import annotations

COMMON_COLUMNS = (
    "id",
    "row_hash",
    "source",
    "licence",
    "origin",
    "producer",
    "producer_version",
    "input_hash",
    "row_status",
)
BASE_COLUMNS = (*COMMON_COLUMNS, "unit_id")  # a base facet's rows also say which unit they came from
