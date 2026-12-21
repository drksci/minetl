"""One tiny request against the real service. Marked `live`: not run by default (`pytest -m live`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minetl.connectors.arcgis import ArcgisConnector, ArcgisOptions
from minetl.connectors.ports import ConnectorContext
from minetl.publish.stores import LocalObjectStore
from minetl.services.http import Client
from minetl.sources.catalogue import load_entry

CATALOG = Path(__file__).resolve().parents[2] / "catalog"


@pytest.mark.live
def test_a_tiny_page_of_the_real_service_reads_into_the_source_table() -> None:
    entry = load_entry(CATALOG, "au_qld_minocc")
    spec = entry.spec.model_copy(update={"options": {"page_size": 5}})
    connector = ArcgisConnector(
        spec,
        ArcgisOptions(page_size=5),
        ConnectorContext(http=Client(retries=2), staging=LocalObjectStore(Path("/nonexistent"))),
    )
    count = connector.count()
    assert count is not None and count > 10_000
    first = next(connector.pages())
    assert len(json.loads(first.body)["features"]) == 5
    table = connector.decode([first])["data"]
    assert table.num_rows == 5 and entry.native_id in table.column_names and "geometry_wkb" in table.column_names
