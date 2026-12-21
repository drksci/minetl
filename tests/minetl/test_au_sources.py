"""The Australian sources outside Queensland: each catalogue entry builds its connector, and a recorded sample decodes
to rows its mapping can read (columns present, the key unique, positions in the country box, every status word mapped
to a term of the ontology). Fixtures are recorded from the live services (tests/fixtures/minetl/<source_id>/), at most
two rows for each distinct status word; the full-run drift report is made on the extracted data, not here."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false
# (shapely and pyarrow ship partial types)
import io
import json
import zipfile
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest
import shapely
import yaml

from minetl.connectors import registry
from minetl.connectors.arcgis_layer import LayerInfo
from minetl.connectors.arcgis_table import build_table as arcgis_table
from minetl.connectors.file import FileConnector
from minetl.connectors.ports import ConnectorContext, Page
from minetl.connectors.wfs import build_table as wfs_table
from minetl.sources.catalogue import country_bbox, load_entry

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "catalog"
FIXTURES = ROOT / "tests" / "fixtures" / "minetl"
SOURCES = sorted(p.parent.name for p in FIXTURES.glob("au_*/expect.json"))


def _yaml(path: Path) -> dict[str, Any]:
    return cast("dict[str, Any]", yaml.safe_load(path.read_text()))


def _table(source_id: str) -> pa.Table:
    entry, d = load_entry(CATALOG, source_id), FIXTURES / source_id
    if entry.kind == "wfs":
        return wfs_table(json.loads((d / "page.json").read_text())["features"])
    if entry.kind == "arcgis":
        layer = LayerInfo.parse((d / "layer.json").read_bytes(), None)
        return arcgis_table(layer, [(d / "page.json").read_bytes()])
    assert entry.kind == "file"
    body = (d / "sample.csv").read_bytes()
    if entry.options.get("archive"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(str(entry.options["member"]), body)
        body = buf.getvalue()
    connector = registry.build(entry.spec, ConnectorContext(http=cast("Any", None), staging=cast("Any", None)))
    assert isinstance(connector, FileConnector)
    return connector.decode([Page(index=0, body=body, media_type="text/csv")])["data"]


def test_the_set_covers_every_non_queensland_source_of_the_catalogue() -> None:
    ids = {k for k in _yaml(CATALOG / "sources" / "au.yaml") if k.startswith("au_") and not k.startswith("au_qld_")}
    wanted = ids - {"au_nat_geofabric_streams", "au_nat_geofabric_catchments", "au_nat_states"}
    assert wanted <= set(SOURCES), sorted(wanted - set(SOURCES))


@pytest.mark.parametrize("source_id", SOURCES)
def test_the_entry_builds_its_connector_and_the_sample_decodes(source_id: str) -> None:
    entry = load_entry(CATALOG, source_id)
    assert entry.kind in registry.kinds()
    expect = json.loads((FIXTURES / source_id / "expect.json").read_text())
    table = _table(source_id)
    assert table.num_rows == expect["rows"]
    keys = table[entry.native_id].to_pylist()
    assert None not in keys, "the publisher's key is present"
    assert len(set(keys)) == len(keys) or entry.admission.repeated_native_ids_reason, (
        "the key is unique, or says why not"
    )
    box = country_bbox(CATALOG, entry.country)
    assert box is not None and "geometry_wkb" in table.column_names
    inside = 0
    for blob in table["geometry_wkb"].to_pylist():
        assert blob is not None
        c = shapely.centroid(shapely.from_wkb(blob))
        inside += box[0] <= c.x <= box[2] and box[1] <= c.y <= box[3]
    assert inside / table.num_rows >= 0.5, (
        "positions are degrees, mostly inside the country box (the full run checks the share)"
    )


@pytest.mark.parametrize("source_id", SOURCES)
def test_the_mapping_reads_columns_the_source_has_and_maps_every_status_word_to_the_ontology(source_id: str) -> None:
    entry = load_entry(CATALOG, source_id)
    mapping = _yaml(CATALOG / "mappings" / f"{entry.mapping or source_id}.yaml")
    table = _table(source_id)
    for name, spec in cast("dict[str, dict[str, Any]]", mapping["fields"]).items():
        sources = spec["from"] if isinstance(spec["from"], list) else [spec["from"]]
        assert set(sources) <= set(table.column_names), f"{name} reads {sources}"
    terms = set(_yaml(CATALOG / "ontology" / "site_status.yaml")["terms"])
    maps = cast("dict[str, dict[str, Any]]", mapping.get("maps") or {})
    for word, code in (maps.get("status") or {}).items():
        assert code in terms, f"status {word!r} maps to {code!r}, which is not a site_status term"
    status = cast("dict[str, Any] | None", mapping["fields"].get("status"))
    if status is not None:
        unmapped = {
            v for v in table[status["from"]].to_pylist() if v is not None and v.strip() and v not in maps["status"]
        }
        assert not unmapped, f"unmapped status words in the sample: {sorted(unmapped)}"
