"""The source-layer table: typed from the layer's own field list, sorted, lossless, byte-deterministic."""

from __future__ import annotations

import copy
import io
import json
from datetime import UTC, datetime
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fakes import recorded_features, recorded_layer
from shapely import wkb

from minetl.connectors.arcgis import LayerInfo
from minetl.connectors.arcgis_table import build_table
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import ChangedShapeError

META = {"minetl.source_id": "au_qld_minocc", "minetl.crs": "EPSG:4283"}


def layer() -> LayerInfo:
    return LayerInfo.parse(json.dumps(recorded_layer()).encode(), None)


def page(features: list[dict[str, Any]]) -> bytes:
    return json.dumps({"features": features}).encode()


def test_columns_are_the_layers_fields_typed_by_the_layer_plus_the_point() -> None:
    table = build_table(layer(), [page(recorded_features())])
    types = {f.name: f.type for f in table.schema}
    assert types["objectid"] == pa.int64() and types["site_no"] == pa.int32() and types["sheet_100_no"] == pa.int16()
    assert types["occur_name"] == pa.string() and types["latitude"] == pa.float64()
    assert types["date_current"] == pa.timestamp("ms", tz="UTC")
    assert types["geometry_wkb"] == pa.binary() and "shape" not in types
    assert table.num_rows == 6


def test_a_date_keeps_its_instant_and_values_are_not_rounded() -> None:
    table = build_table(layer(), [page(recorded_features())])
    first = table.slice(0, 1).to_pylist()[0]
    assert first["date_current"] == datetime.fromtimestamp(1527638400, tz=UTC)
    point: Any = wkb.loads(first["geometry_wkb"])
    assert (point.x, point.y) == (147.57211533332898, -22.63991877782202), "coordinates are kept as served"


def test_rows_are_sorted_by_object_id_whatever_the_page_order() -> None:
    features = recorded_features()
    forward = build_table(layer(), [page(features)])
    shuffled = build_table(layer(), [page(features[3:]), page(features[:3][::-1])])
    assert forward.equals(shuffled)


def test_a_missing_geometry_and_a_nan_geometry_are_null() -> None:
    features = copy.deepcopy(recorded_features())
    features[0].pop("geometry")
    features[1]["geometry"] = {"x": "NaN", "y": "NaN"}
    table = build_table(layer(), [page(features)])
    assert table["geometry_wkb"].to_pylist()[:2] == [None, None]


def test_bytes_are_identical_for_identical_input_and_carry_no_clock() -> None:
    a = parquet_bytes(build_table(layer(), [page(recorded_features())]), META)
    b = parquet_bytes(build_table(layer(), [page(recorded_features()[::-1])]), META)
    assert a == b
    meta = pq.ParquetFile(io.BytesIO(a)).schema_arrow.metadata
    assert meta is not None and meta[b"minetl.source_id"] == b"au_qld_minocc"
    assert b"2026" not in a, "no timestamp of the run in the file"


def test_an_attribute_the_layer_does_not_list_is_a_changed_shape() -> None:
    features = copy.deepcopy(recorded_features())
    features[0]["attributes"]["surprise"] = 1
    with pytest.raises(ChangedShapeError):
        build_table(layer(), [page(features)])


def test_a_value_of_the_wrong_type_is_a_changed_shape() -> None:
    features = copy.deepcopy(recorded_features())
    features[0]["attributes"]["site_no"] = "25560"
    with pytest.raises(ChangedShapeError):
        build_table(layer(), [page(features)])


def test_an_integer_out_of_range_for_its_column_is_a_changed_shape() -> None:
    features = copy.deepcopy(recorded_features())
    features[0]["attributes"]["sheet_100_no"] = 10**9
    with pytest.raises(ChangedShapeError):
        build_table(layer(), [page(features)])


def test_a_multipoint_layer_is_not_supported_yet() -> None:
    raw = copy.deepcopy(recorded_layer())
    raw["geometryType"] = "esriGeometryMultipoint"
    with pytest.raises(ChangedShapeError):
        build_table(LayerInfo.parse(json.dumps(raw).encode(), None), [page([])])


def test_esri_rings_become_polygons_with_holes_by_their_winding() -> None:
    from minetl.connectors.arcgis_table import polygon_wkb

    shell = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]  # clockwise: a shell
    hole = [[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]  # counter-clockwise: a hole
    other = [[20, 0], [20, 5], [25, 5], [25, 0], [20, 0]]
    one: Any = wkb.loads(cast("bytes", polygon_wkb([shell, hole])))
    assert one.geom_type == "Polygon" and one.area == 96 and len(one.interiors) == 1
    two: Any = wkb.loads(cast("bytes", polygon_wkb([shell, other, hole])))
    assert two.geom_type == "MultiPolygon" and two.area == 96 + 25
    assert polygon_wkb([]) is None and polygon_wkb(None) is None


def test_a_polygon_layer_keeps_its_geometry_as_wkb_and_a_blob_as_bytes() -> None:
    raw = copy.deepcopy(recorded_layer())
    raw["geometryType"] = "esriGeometryPolygon"
    raw["fields"].append({"name": "note", "type": "esriFieldTypeBlob"})
    info = LayerInfo.parse(json.dumps(raw).encode(), None)
    ring = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]
    feature = {"attributes": {"objectid": 1, "note": "aGk="}, "geometry": {"rings": [ring]}}
    table = build_table(info, [json.dumps({"features": [feature]}).encode()])
    assert table["geometry_wkb"][0].as_py() is not None and table["note"][0].as_py() == b"hi"


def test_esri_paths_become_a_line_or_a_multi_line() -> None:
    from minetl.connectors.arcgis_table import polyline_wkb

    one: Any = wkb.loads(cast("bytes", polyline_wkb([[[0, 0], [3, 4]]])))
    assert one.geom_type == "LineString" and one.length == 5
    two: Any = wkb.loads(cast("bytes", polyline_wkb([[[0, 0], [3, 4]], [[1, 1], [1, 2]]])))
    assert two.geom_type == "MultiLineString" and len(two.geoms) == 2
    assert polyline_wkb([]) is None and polyline_wkb(None) is None
    with pytest.raises(ChangedShapeError):
        polyline_wkb([[[0, 0]]])


def test_date_only_and_the_other_iso_8601_types_are_kept_as_served() -> None:
    raw = copy.deepcopy(recorded_layer())
    kinds = {"day": "DateOnly", "hour": "TimeOnly", "at": "TimestampOffset"}
    raw["fields"] += [{"name": n, "type": f"esriFieldType{k}"} for n, k in kinds.items()]
    served = {"day": "2024-02-29", "hour": "13:05:00", "at": "2024-02-29T13:05:00+10:00"}
    table = build_table(
        LayerInfo.parse(json.dumps(raw).encode(), None), [page([{"attributes": {"objectid": 1, **served}}])]
    )
    assert {n: table[n][0].as_py() for n in kinds} == served


def test_a_self_crossing_ring_that_is_clockwise_by_area_is_an_outer_ring() -> None:
    import shapely

    from minetl.connectors.arcgis_table import polygon_wkb

    # a clockwise square with a tiny loop on its top edge, which makes the orientation test call it counter-clockwise
    ring = [[0, 0], [0, 10], [5, 10], [5.01, 10.01], [4.99, 10.01], [5, 10], [10, 10], [10, 0], [0, 0]]
    assert shapely.LinearRing(ring).is_ccw
    kept: Any = wkb.loads(cast("bytes", polygon_wkb([ring])))
    assert [list(p) for p in kept.exterior.coords] == ring, "the ring is kept as published, not repaired"
    with pytest.raises(ChangedShapeError):
        polygon_wkb([[[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]])  # truly counter-clockwise: still refused


def test_a_ring_too_short_to_be_one_leaves_that_rows_geometry_empty_with_the_reason() -> None:
    raw = copy.deepcopy(recorded_layer())
    raw["geometryType"] = "esriGeometryPolygon"
    ring = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]
    rows = [
        {"attributes": {"objectid": 1}, "geometry": {"rings": [ring]}},
        {"attributes": {"objectid": 2}, "geometry": {"rings": [ring, [[0, 0], [1, 1], [0, 0]]]}},
    ]
    info = LayerInfo.parse(json.dumps(raw).encode(), None)
    table = build_table(info, [page(rows)])
    assert table["geometry_wkb"][0].as_py() is not None and table["geometry_wkb"][1].as_py() is None
    assert table["geometry_error"].to_pylist() == [None, "a polygon ring has fewer than four points"]
    assert "geometry_error" not in build_table(info, [page(rows[:1])]).column_names


def test_a_single_field_holding_a_large_integer_is_kept_exactly_as_a_double() -> None:
    raw = copy.deepcopy(recorded_layer())
    raw["fields"] += [{"name": n, "type": "esriFieldTypeSingle"} for n in ("tonnes", "grade")]
    info = LayerInfo.parse(json.dumps(raw).encode(), None)
    table = build_table(info, [page([{"attributes": {"objectid": 1, "tonnes": 123456789, "grade": 1.5}}])])
    assert table.schema.field("tonnes").type == pa.float64() and table["tonnes"][0].as_py() == 123456789
    assert table.schema.field("grade").type == pa.float32()
