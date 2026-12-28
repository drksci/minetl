"""The columns every facet row carries (NAMING.md section 4), in the order they are appended."""

from __future__ import annotations

from collections.abc import Collection

# What a licence expression carries for a source with no licence recorded (D177). It grants nothing.
NOT_STATED_LICENCE = "LicenseRef-minetl-not-stated"

COMMON_COLUMNS = (
    "id",
    "row_hash",
    "source",
    "licence",
    "origin",
    "producer",
    "producer_version",
    "input_hash",
)
SOURCE_ROW_HASH = "minetl_row_hash"  # of a source table, last: the hash of the row's filled cells
# The columns a reader adds to a source table; `minetl_<name>` where the publisher has one of that name.
READER_COLUMNS = frozenset({"feature_id", "folder", "geometry_wkb", "geometry_error", "decode_error"})
FILE_ID = "file_id"  # which file of a collection a row was read from
BASE_COLUMNS = (*COMMON_COLUMNS, "unit_id")  # a base facet's rows also say which unit they came from


def is_ours(name: str, names: Collection[str]) -> bool:
    """Whether a column of a source table with these columns is one that minetl added."""
    return name.startswith("minetl_") or (name in READER_COLUMNS and f"minetl_{name}" not in names)
