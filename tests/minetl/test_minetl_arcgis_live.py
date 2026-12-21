"""One tiny request against the real service. Marked `live`: not run by default (`pytest -m live`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minetl.connectors.arcgis import ArcgisConfig, ArcgisConnector
from minetl.services.http import Client
from minetl.sources.arcgis_table import build_table
from minetl.sources.catalogue import load_entry

CATALOG = Path(__file__).resolve().parents[2] / "catalog"


@pytest.mark.live
def test_a_tiny_page_of_the_real_service_reads_into_the_source_table() -> None:
    entry = load_entry(CATALOG, "au_qld_minocc")
    config = ArcgisConfig(url=entry.url, page_size=5, out_sr=entry.epsg)
    connector = ArcgisConnector(config, Client(retries=2))
    count = connector.count()
    assert count is not None and count > 10_000
    layer = connector.layer()
    first = next(connector.pages())
    assert len(json.loads(first.body)["features"]) == 5
    table = build_table(layer, [first.body])
    assert table.num_rows == 5 and entry.native_id in table.column_names and "geometry_x" in table.column_names
