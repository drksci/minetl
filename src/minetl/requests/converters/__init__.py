"""The starter converters; backlog renditions (HTML for research, GeoJSON, GeoParquet, FlatGeobuf, PNG and WebP
previews, COG)
plug in the same way: one class, one `register` line (PLATFORM 3.7)."""

from __future__ import annotations

from minetl.requests.converters.document import JSON, TEXT, DocConverter
from minetl.requests.converters.plan_sheet import PlanSheetConverter
from minetl.requests.converters.table import PARQUET, ParquetFromJson, TableConverter
from minetl.requests.renditions import ConverterRegistry

__all__ = ["PARQUET", "default_registry"]


def default_registry() -> ConverterRegistry:
    registry = ConverterRegistry()
    for target in (TEXT, "text/markdown", JSON):
        registry.register(DocConverter(target))
    for target in (JSON, "text/csv"):
        registry.register(TableConverter(target))
    registry.register(ParquetFromJson())
    registry.register(PlanSheetConverter())
    return registry
