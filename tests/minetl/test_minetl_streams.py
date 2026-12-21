"""The supporting streams' generic pieces: polygon and line geometry, study areas, reference harmonise, spatial joins,
the image-service connector and terrain derivatives. Synthetic inputs, no network."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import numpy as np
import pyarrow as pa
import pytest
import shapely

from minetl.connectors import registry
from minetl.connectors.arcgis import ArcgisOptions
from minetl.connectors.arcgis_image import ArcgisImageConnector, Window, window_bbox
from minetl.connectors.arcgis_table import polygon_wkb, polyline_wkb
from minetl.connectors.ports import ConnectorContext, ConnectorSpec
from minetl.core import spatial
from minetl.core.errors import ChangedShapeError
from minetl.core.http import HostStats, HttpResponse, Validators
from minetl.sources.catalogue import load_entry
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.features import harmonise_features
from minetl.sources.study import StudyArea, load_study_area

CATALOG = Path(__file__).resolve().parents[2] / "catalog"


def test_a_polygon_with_a_hole_keeps_its_hole() -> None:
    outer = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]  # clockwise: a shell
    hole = [[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]  # counter-clockwise: a hole
    wkb = polygon_wkb([outer, hole])
    assert wkb is not None
    shape = shapely.from_wkb(wkb)
    assert shape.geom_type == "Polygon" and shape.area == pytest.approx(96.0)


def test_a_polygon_layer_becomes_one_wkb_column() -> None:
    import copy

    from fakes import recorded_layer

    from minetl.connectors.arcgis_layer import LayerInfo
    from minetl.connectors.arcgis_table import GEOMETRY_WKB, build_table

    raw = copy.deepcopy(recorded_layer())
    raw["geometryType"] = "esriGeometryPolygon"
    layer = LayerInfo.parse(json.dumps(raw).encode(), None)
    oid = layer.object_id_field
    ring = [[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]
    page = {"features": [{"attributes": {oid: 1}, "geometry": {"rings": [ring]}}, {"attributes": {oid: 2}}]}
    table = build_table(layer, [json.dumps(page).encode()])
    assert table.column_names[-1] == GEOMETRY_WKB and table[GEOMETRY_WKB].null_count == 1


def test_a_polyline_with_two_paths_is_a_multiline() -> None:
    wkb = polyline_wkb([[[0, 0], [1, 1]], [[5, 5], [6, 6]]])
    assert wkb is not None and shapely.from_wkb(wkb).geom_type == "MultiLineString"
    assert polyline_wkb([]) is None


def test_a_study_area_is_boxes_around_its_points_and_its_own_envelopes() -> None:
    area = StudyArea(
        buffer_km=1.11, points={"b": (145.0, -17.0), "a": (146.0, -18.0)}, envelopes=((1.0, 2.0, 3.0, 4.0),)
    )
    boxes = area.boxes()
    assert boxes[0] == (1.0, 2.0, 3.0, 4.0) and len(boxes) == 3
    assert boxes[1][0] < 146.0 < boxes[1][2] and boxes[2][1] < -17.0 < boxes[2][3]  # sorted by name: a, then b


def test_the_committed_exemplar_study_area_has_fifteen_sites() -> None:
    assert len(load_study_area(CATALOG, "qld-exemplars").points) == 15
    assert load_study_area(CATALOG, "irvinebank-field").boxes()


def _reference_table() -> pa.Table:
    squares = [shapely.box(0, 0, 1, 1), shapely.box(2, 2, 3, 3)]
    return pa.table(
        {
            "objectid": [1, 2],
            "name": ["Alpha", None],
            "code": ["A", "B"],
            "zone": [54, 55],
            "geometry_wkb": [bytes(shapely.to_wkb(s)) for s in squares],
        }
    )


def _mapping() -> dict[str, Any]:
    return {
        "format": 2,
        "tables": {
            "data": {
                "row": {"kind": "place", "key": ["code"], "place_kind": "AREA", "constants": {"link_level": "region"}},
                "columns": {
                    "objectid": {"exclude": {"reason": "system_id"}},
                    "code": {"key": "native_id"},
                    "name": {"map": "place_name"},
                    "zone": {"map": "zone"},
                    "geometry_wkb": {"map": "place_geometry", "geometry": True, "represents": "OUTLINE"},
                },
            }
        },
    }


def _features() -> pa.Table:
    return harmonise_features(_mapping(), "xx_yy_test", {"data": _reference_table()}, Vocabularies(CATALOG)).features


def test_a_reference_layer_is_places_through_the_one_mapping_interpreter() -> None:
    row = _features().to_pylist()[0]
    assert (row["native_id"], row["place_name"], row["place_kind"], row["link_level"]) == (
        "A",
        "Alpha",
        "AREA",
        "region",
    )
    assert row["geometry_wkb"] and row["zone"] == "54"


def test_nearest_geometry_executor_measures_metres_to_a_stream() -> None:
    from minetl.facets.gis.nearest import nearest_geometry
    from minetl.facets.ports import RunContext

    line = bytes(shapely.to_wkb(shapely.LineString([(145.0, -17.0), (145.0, -18.0)])))
    sites = pa.table({"site_id": ["a", "b"], "lon": [145.01, 146.9], "lat": [-17.5, -17.5]})
    layer = pa.table({"geometry_wkb": [line], "hydroid": ["s1"], "name": ["Creek"]})
    params = {"subject": "sites", "target": "layer", "id_column": "hydroid", "name_column": "name", "max_km": 5}
    ctx = RunContext(facet="hydrology/x", catalog_dir=CATALOG, now=datetime.now(UTC), params=params)
    rows = nearest_geometry(ctx, {"sites": sites, "layer": layer}).to_pylist()
    assert [r["site_id"] for r in rows] == ["a"] and 1000 < rows[0]["distance_m"] < 1200


def test_terrain_summary_folds_windows_to_one_row_a_site() -> None:
    from minetl.facets.ports import RunContext
    from minetl.facets.terrain.summary import terrain_summary

    products = pa.table(
        {
            "point": ["7", "7", "9"],
            "status": ["ok", "ok", "no_data"],
            "ground_cell_m": [0.5, 30.0, None],
            "epoch_year": [2019, 2000, None],
            "lidar": [True, False, None],
            "relief_m": [12.0, 10.0, None],
            "slope_max_deg": [40.0, 20.0, None],
        }
    )
    sites = pa.table({"site_id": ["s7", "s9"], "site_key": ["au_qld_minocc:7", "au_qld_minocc:9"]})
    params = {"subject": "sites", "products": "products", "subject_key": "site_key"}
    ctx = RunContext(facet="terrain/x", catalog_dir=CATALOG, now=datetime.now(UTC), params=params)
    (row,) = terrain_summary(ctx, {"sites": sites, "products": products}).to_pylist()
    assert (row["site_id"], row["surfaces"], row["lidar_epochs"], row["finest_cell_m"], row["relief_m"]) == (
        "s7",
        2,
        1,
        0.5,
        12.0,
    )


def test_every_committed_facet_loads_with_its_executors_registered() -> None:
    from minetl.facets.spec import load_facets

    ids = set(load_facets(CATALOG / "minetl" / "facets"))
    wanted = {"geo/site_map_areas", "hydrology/nearest_geofabric_stream", "terrain/site_terrain"}
    assert wanted | {"hydrology/nearest_state_watercourse"} <= ids


def test_nearest_measures_metres_and_honours_the_cap() -> None:
    line = bytes(shapely.to_wkb(shapely.LineString([(145.0, -17.0), (145.0, -18.0)])))
    near = spatial.nearest([145.01, 146.9], [-17.5, -17.5], [line], source_crs="EPSG:4283", max_distance_m=5000)
    assert len(near) == 1 and near[0].point == 0 and 1000 < near[0].distance_m < 1200


def test_a_window_on_web_mercator_covers_the_ground_it_names() -> None:
    bbox, size = window_bbox(Window(lon=145.0, lat=-17.4, half_m=450, cell=0.5), 3857)
    assert size == 1886  # 2 x 450 m of ground, stretched by 1/cos(17.4 degrees), in 0.5 m cells
    assert bbox[2] - bbox[0] == pytest.approx(bbox[3] - bbox[1])


class FakeImageServer:
    """An image service with a catalogue: serves its metadata, one item at a point and a tiny GeoTIFF export."""

    def __init__(self, tiff: bytes, *, catalogue: bool = True) -> None:
        self.tiff, self.catalogue, self.calls = tiff, catalogue, []  # type: ignore[var-annotated]

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        retries: int | None = None,
    ) -> HttpResponse:
        p = dict(params or {})
        self.calls.append((url.rsplit("/", 1)[-1], p))
        if url.endswith("exportImage"):
            return HttpResponse(200, {}, self.tiff)
        if url.endswith("/query"):
            body: dict[str, Any] = {
                "features": [
                    {
                        "attributes": {
                            "objectid": 7,
                            "name": "T_2011",
                            "year": 2011,
                            "res_value": 1,
                            "capturestart": 1,
                            "captureend": 2,
                        }
                    }
                ]
            }
        else:
            body = {
                "pixelSizeX": 1.0, "pixelType": "F32", "noDataValue": -9999,
                "maxImageWidth": 4096, "maxImageHeight": 2048,
                "capabilities": "Image,Catalog" if self.catalogue else "Image",
                "extent": {"spatialReference": {"wkid": 102100, "latestWkid": 3857}},
            }  # fmt: skip
        return HttpResponse(200, {}, json.dumps(body).encode())

    def stats(self) -> Mapping[str, HostStats]:
        return {}


def _tiff(values: np.ndarray) -> bytes:
    pytest.importorskip("rasterio")
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin

    with MemoryFile() as mem:
        with mem.open(
            driver="GTiff",
            height=values.shape[0],
            width=values.shape[1],
            count=1,
            dtype="float32",
            crs="EPSG:3857",
            transform=from_origin(0, 100, 1.0, 1.0),
            nodata=-9999,
        ) as dst:
            dst.write(values.astype("float32"), 1)
        return mem.read()


def _image(url: str, http: Any) -> ArcgisImageConnector:
    context = ConnectorContext(http=http, staging=cast("Any", None))
    spec = ConnectorSpec(source_id="xx_yy_dem", kind="arcgis_image", url=url)
    return cast("ArcgisImageConnector", registry.build(spec, context))


def test_an_entry_naming_a_study_area_reads_its_boxes_and_hashes_them() -> None:
    entry = load_entry(CATALOG, "au_nat_geofabric_streams")
    assert len(entry.options["envelopes"]) == 15 and "study_area" not in entry.options
    assert (
        ArcgisOptions.model_validate(entry.options).envelopes[0][0]
        < ArcgisOptions.model_validate(entry.options).envelopes[0][2]
    )


def test_the_image_connector_reads_items_and_exports_a_locked_window() -> None:
    tiff = _tiff(np.zeros((8, 8)))
    http = FakeImageServer(tiff)
    connector = _image("https://x.test/Elevation/ImageServer", http)
    items = connector.items_at(145.0, -17.0)
    assert items is not None and items[0].res_m == 1 and items[0].year == 2011
    export = connector.export(Window(lon=145.0, lat=-17.0, half_m=20, cell=1.0), items[0])
    sent = http.calls[-1][1]
    assert (
        export.tiff == tiff
        and sent["interpolation"] == "RSP_NearestNeighbor"
        and "lockRasterIds" in str(sent["mosaicRule"])
    )
    assert _image("https://x.test/i/ImageServer", FakeImageServer(tiff, catalogue=False)).items_at(1, 1) is None


def test_the_image_connector_refuses_a_window_over_the_service_limit() -> None:
    connector = _image("https://x.test/Elevation/ImageServer", FakeImageServer(b""))
    with pytest.raises(ChangedShapeError, match="exceeds"):
        connector.export(Window(lon=145.0, lat=-17.0, half_m=5000, cell=1.0))


def test_terrain_derivatives_of_a_ramp_have_the_ramp_slope() -> None:
    pytest.importorskip("xrspatial")
    from minetl.facets.terrain.derive import derive_terrain

    ramp = np.tile(np.arange(40, dtype="float32") * 1.0, (40, 1))  # rises 1 m a metre eastwards: 45 degrees at lat 0
    derived = derive_terrain(_tiff(ramp), latitude=0.0, nodata=-9999)
    assert [p.name for p in derived.products] == ["native", "hillshade", "slope"]
    assert derived.measurements.slope_mean_deg == pytest.approx(45.0, abs=1.0)
    assert derived.measurements.nodata_share == 0.0 and derived.measurements.relief_m == 39.0
    from rasterio.io import MemoryFile

    with MemoryFile(derived.products[0].data) as m, m.open() as src:  # the native surface is a COG, unchanged
        assert src.profile["driver"] == "GTiff" and np.array_equal(src.read(1), ramp)


def test_resampled_coarse_surface_is_detected_and_slope_uses_effective_resolution() -> None:
    pytest.importorskip("xrspatial")
    from minetl.facets.terrain.derive import derive_terrain

    rng = np.random.default_rng(1)
    coarse = np.cumsum(rng.normal(0, 1.0, (8, 8)), axis=1).astype("float32")  # gentle 30 m cells
    stair = np.kron(coarse, np.ones((60, 60), dtype="float32"))  # the service's 0.5 m resample of them
    derived = derive_terrain(_tiff(stair), latitude=0.0, nodata=-9999, source_res_m=30.0)
    m = derived.measurements
    assert m.basis == "duplicated_cells" and m.effective_resolution_m == pytest.approx(60.0, rel=0.1)
    assert m.slope_max_deg is not None and m.slope_max_deg < 20  # at 0.5 m the steps read as near-vertical walls
    fine = derive_terrain(_tiff(np.tile(np.arange(40, dtype="float32") * 0.1, (40, 1))), latitude=0.0, nodata=-9999)
    assert fine.measurements.basis == "native" and fine.measurements.effective_resolution_m == 1.0
