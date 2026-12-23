"""The `wmts` connector kind: a Web Map Tile Service, listed by its capabilities (`capabilities.py`).

Beside the shared columns, `layers` has `tile_matrix_sets`, and its addresses are the layer's tile templates, or, of a
service that states none, its `GetTile` address. A second table, `tile_matrices`, has a row for each zoom level of each
tile matrix set, so that a template and a row say which tile covers a place.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (OWSLib ships no types)
import pyarrow as pa

from minetl.connectors.capabilities import TEXTS, CapabilitiesKind, Read, columns, footprint
from minetl.connectors.kind import PointsAt, Traits
from minetl.connectors.mirrored import Storage
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError

VERSION = "1.0.0"
TILE_MATRICES = "tile_matrices"
MATRICES = pa.schema(
    [
        ("tile_matrix_set", pa.string()),
        ("tile_matrix", pa.string()),
        ("crs", pa.string()),
        ("scale_denominator", pa.float64()),
        ("top_left_corner", pa.list_(pa.float64())),  # in the order served, which follows the CRS
        ("tile_width", pa.int32()),
        ("tile_height", pa.int32()),
        ("matrix_width", pa.int64()),
        ("matrix_height", pa.int64()),
    ]
)


@connector("wmts")
class WmtsConnector(CapabilitiesKind):
    """The layers and tile matrix sets of a Web Map Tile Service, from its capabilities."""

    traits = Traits(
        storage=(Storage.REFERENCE, Storage.NEVER),
        is_listing=True,
        layers_option="layers",
        layer_path="#{}",
        points_at=PointsAt.LISTING,
        layer_in_query=("layer",),
        address=r"(?i)service=wmts|/wmts/?(?=$|\?)|/WMTS/1\.0\.0|/WMTSCapabilities\.xml",
        answers=lambda answer: b"opengis.net/wmts/1.0" in answer.head,
    )
    schema = columns(pa.field("tile_matrix_sets", TEXTS))

    def capabilities_url(self) -> str:
        from owslib.wmts import WMTSCapabilitiesReader

        return WMTSCapabilitiesReader(VERSION).capabilities_url(self.spec.url)

    def read(self, body: bytes) -> Read:
        from owslib.wmts import WebMapTileService

        service = WebMapTileService(self.spec.url, version=VERSION, xml=body)
        if not service.contents and not service.tilematrixsets:
            raise ChangedShapeError("the document lists no layer and no tile matrix set")
        said = getattr(service, "identification", None)
        get_tile = [
            str(method["url"])
            for operation in service.operations
            if operation.name == "GetTile"
            for method in operation.methods
            if str(method["type"]).lower() == "get"
        ]
        layers = {
            name: {
                "name": name,
                "title": layer.title,
                "abstract": layer.abstract,
                "styles": list(layer.styles),
                "formats": layer.formats,
                "addresses": [u["template"] for u in layer.resourceURLs if u["resourceType"] == "tile"] or get_tile,
                "tile_matrix_sets": list(layer.tilematrixsetlinks),
                "geometry_wkb": footprint(getattr(layer, "boundingBoxWGS84", None)),
                "fees": getattr(said, "fees", None),
                "access_constraints": getattr(said, "accessconstraints", None),
            }
            for name, layer in service.contents.items()
        }
        matrices = [
            {
                "tile_matrix_set": name,
                "tile_matrix": level,
                "crs": one.crs,
                "scale_denominator": matrix.scaledenominator,
                "top_left_corner": list(matrix.topleftcorner),
                "tile_width": matrix.tilewidth,
                "tile_height": matrix.tileheight,
                "matrix_width": matrix.matrixwidth,
                "matrix_height": matrix.matrixheight,
            }
            for name, one in service.tilematrixsets.items()
            for level, matrix in one.tilematrix.items()
        ]
        return Read(layers, {TILE_MATRICES: pa.Table.from_pylist(matrices, schema=MATRICES)})
