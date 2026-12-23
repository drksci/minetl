"""Every mapping in the catalogue can be read by the statement step for the source that names it. No store is needed:
each source is given one empty row in every table its entry reads, with the columns its mapping names."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest
import yaml

from minetl.producers.site import register_source
from minetl.producers.statement import statement_rows
from minetl.runner.catalogue import Catalogue, SourcePlan
from minetl.sources.features import table_spec
from minetl.sources.harmonise import harmonise, site_tables

CATALOGUE = Catalogue(Path(__file__).resolve().parents[3] / "catalog")


def _mapped() -> list[str]:
    found: list[str] = []
    for path in sorted((CATALOGUE.root / "sources").glob("*.yaml")):
        entries = cast("dict[str, dict[str, Any]]", yaml.load(path.read_text(), Loader=yaml.CSafeLoader) or {})
        for source, entry in entries.items():
            if (CATALOGUE.root / "mappings" / f"{entry.get('mapping') or source}.yaml").is_file():
                found.append(source)
    return found


def _tables(plan: SourcePlan) -> dict[str, pa.Table]:
    """A table for each layer the entry reads; every table of a product exported whole; else the one table, `data`."""
    declared = cast("dict[str, Any]", plan.mapping.get("tables") or {})
    layers = plan.entry.options.get("layers")
    names = [str(n) for n in layers] if layers else list(declared) if plan.mapping.get("complete") else ["data"]
    out: dict[str, pa.Table] = {}
    for name in names:
        own = name if name in declared else plan.entry.mapping_table(name)
        spec = table_spec(plan.mapping, own) if own in declared else {}
        columns = cast("dict[str, Any]", spec.get("columns") or {})
        out[name] = pa.table(
            {c: pa.array([None], pa.string()) for c in columns} or {"x": pa.array([None], pa.string())}
        )
    return out


@pytest.mark.parametrize("source", _mapped())
def test_a_mapping_is_read_for_every_table_of_its_source(source: str) -> None:
    plan = CATALOGUE.source(source)
    at = datetime(2026, 12, 23, tzinfo=UTC)
    out = statement_rows(_tables(plan), plan.entry, plan.mapping, retrieved_at=at, vocabs=CATALOGUE.vocabs)
    assert out["statement"].num_columns
    register_source(plan.entry, plan.mapping)


def test_a_coal_mine_has_its_place_status_and_commodity() -> None:
    plan = CATALOGUE.source("au_qld_coal")
    row = {"site_no": 7, "occur_name": "A", "latitude": -23.0, "longitude": 148.0, "loc_accuracy": 100}
    row |= {"mine_status": "OPERATING MINE", "main_commodity_code": "Ccok", "all_commodities": "Ccok(l)"}
    result = harmonise(
        {"2": pa.Table.from_pylist([row])},
        plan.mapping,
        source_id="au_qld_coal",
        retrieved_at=datetime(2026, 12, 23, tzinfo=UTC),
        vocabs=CATALOGUE.vocabs,
        crs=plan.entry.crs,
    )
    assert {"position", "status", "commodity", "primary_commodity_code"} <= set(
        result.statements["attribute"].to_pylist()
    )
    match = register_source(plan.entry, plan.mapping).match
    assert match is not None, "it joins a site that is there and never moves its id (D73)"
    assert not result.drift and "2" in site_tables(plan.mapping)
