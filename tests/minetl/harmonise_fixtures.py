"""Small tables in the shape of the two MINOCC distributions, for the harmonise tests.

The service table has the columns the format-1 mapping reads. The database tables are built from the real format-2
mapping's own column lists, so every mapped column exists and a test names only the values it cares about.
"""

# pyright: basic
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import yaml

REPO = Path(__file__).resolve().parents[2]
CATALOG = REPO / "catalog"
RETRIEVED = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)

SERVICE_COLUMNS = [
    "objectid",
    "site_no",
    "occur_name",
    "loc_accuracy",
    "latitude",
    "longitude",
    "mine_status",
    "exposure_type",
    "work_extent",
    "work_extent_comments",
    "main_commodity_code",
    "all_commodities",
]


def service_table(rows: list[dict[str, Any]]) -> pa.Table:
    full = [{c: r.get(c) for c in SERVICE_COLUMNS} | {"objectid": i + 1} for i, r in enumerate(rows)]
    return pa.Table.from_pylist(full)


def service_row(site_no: int, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "site_no": site_no,
        "occur_name": f"MINE {site_no}",
        "latitude": -17.1,
        "longitude": 145.2,
        "loc_accuracy": 50,
        "mine_status": "ABANDONED MINE",
        "main_commodity_code": "Sn",
        "all_commodities": "Sn(vs);Cu(vs)",
    }
    return base | kw


def service_mapping() -> dict[str, Any]:
    return yaml.safe_load((CATALOG / "mappings" / "au_qld_minocc.yaml").read_text())


def database_mapping(
    tables: tuple[str, ...] = ("Location", "Workings", "Text", "Biblio", "Company reports"),
) -> dict[str, Any]:
    """The real format-2 mapping, cut down to the tables a test builds."""
    mapping = yaml.safe_load((CATALOG / "mappings" / "au_qld_minocc_db.yaml").read_text())
    mapping["tables"] = {t: mapping["tables"][t] for t in tables}
    return mapping


def database_table(mapping: dict[str, Any], table: str, rows: list[dict[str, Any]]) -> pa.Table:
    """Every column the mapping lists for `table`, null unless a row sets it."""
    columns = list(mapping["tables"][table]["columns"])
    if not rows:
        return pa.Table.from_pydict({c: pa.nulls(0) for c in columns})
    full = [{c: r.get(c) for c in columns} for r in rows]
    return pa.Table.from_pylist(full)


def location_row(site_no: int | str, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "SITE_NO": site_no,
        "Mine Name": f"MINE {site_no}",
        "LAT94": Decimal("-17.1"),
        "long94": Decimal("145.2"),
        "Location Accuracy (m)": 50,
        "Mine Status": "ABANDONED MINE",
        "Deposit Size": "VERY SMALL",
        "Main Commodity": "TIN",
        "All Commodities": "SN CU",
        "WORK_EXTENT": "12 LONG, 3 WIDE AND >5 DEEP",
    }
    return base | kw


def database_tables(
    mapping: dict[str, Any], location: list[dict[str, Any]], **others: list[dict[str, Any]]
) -> dict[str, pa.Table]:
    out = {"Location": database_table(mapping, "Location", location)}
    for name in mapping["tables"]:
        if name != "Location":
            out[name] = database_table(mapping, name, others.get(name.replace(" ", "_"), []))
    return out
