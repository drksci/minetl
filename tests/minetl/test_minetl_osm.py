"""The `osm_pbf` format of the `file` connector, over an extract written here, and its once-a-period fetch."""

from __future__ import annotations

# pyosmium ships partial types: its objects are read as unknown here and nowhere else.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
# pyright: reportAttributeAccessIssue=false, reportUnknownParameterType=false
from pathlib import Path
from typing import Any, cast

import osmium
import pytest
import shapely

from minetl.connectors.file import FileConnector
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Page
from minetl.connectors.registry import build
from minetl.core.errors import ChangedShapeError

TABLES = {
    "places": {"match": {"place": ["town", "suburb"]}, "keep": ["place", "name", "population"], "geometry": "point"},
    "boundaries": {
        "match": {"boundary": ["administrative"], "admin_level": ["4"]},
        "keep": ["name", "admin_level"],
        "geometry": "area",
    },
}


def _connector() -> FileConnector:
    options = {"format": "osm_pbf", "refresh": "cadence", "tables": TABLES}
    spec = ConnectorSpec(source_id="xx_nat_osm", kind="file", url="https://x/y.osm.pbf", options=options)
    built = build(spec, ConnectorContext(http=cast("Any", None), staging=cast("Any", None)))
    assert isinstance(built, FileConnector)
    return built


def _extract(path: Path) -> bytes:
    corners = [(1, 140.0, -20.0), (2, 141.0, -20.0), (3, 141.0, -19.0), (4, 140.0, -19.0)]
    with osmium.SimpleWriter(str(path)) as out:
        for i, lon, lat in corners:
            out.add_node(osmium.osm.mutable.Node(id=i, location=(lon, lat)))
        out.add_node(osmium.osm.mutable.Node(id=5, location=(140.5, -19.5), tags={"place": "town", "name": "A"}))
        out.add_node(osmium.osm.mutable.Node(id=6, location=(140.6, -19.5), tags={"place": "farm", "name": "B"}))
        out.add_way(osmium.osm.mutable.Way(id=10, nodes=[1, 2, 3, 4, 1], tags={"place": "suburb", "name": "C"}))
        out.add_way(
            osmium.osm.mutable.Way(
                id=11, nodes=[1, 2, 3, 4, 1], tags={"boundary": "administrative", "admin_level": "4", "name": "S"}
            )
        )
    return path.read_bytes()


def test_tables_hold_the_matching_nodes_and_areas(tmp_path: Path) -> None:
    body = _extract(tmp_path / "x.osm.pbf")
    tables = _connector().decode([Page(index=0, body=body, media_type="application/vnd.openstreetmap.data+pbf")])
    places = tables["places"].to_pylist()
    assert [(r["osm_id"], r["name"], r["population"]) for r in places] == [("n5", "A", None), ("w10", "C", None)]
    assert 140 < places[1]["lon"] < 141 and -20 < places[1]["lat"] < -19
    (boundary,) = tables["boundaries"].to_pylist()
    assert (boundary["osm_id"], boundary["name"]) == ("w11", "S")
    assert shapely.from_wkb(boundary["geometry_wkb"]).area == pytest.approx(1.0)


def test_a_cadence_source_is_not_probed_and_a_broken_body_is_a_changed_shape() -> None:
    connector = _connector()
    probe = connector.probe()  # no HTTP client: a request would fail
    assert not probe.strong and probe.fingerprint == "url=https://x/y.osm.pbf"
    with pytest.raises(ChangedShapeError):
        connector.decode([Page(index=0, body=b"not an extract", media_type="application/octet-stream")])
