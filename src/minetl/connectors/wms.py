"""The `wms` connector kind: a Web Map Service, listed by its capabilities (`capabilities.py`), versions 1.1.1 and
1.3.0.

Beside the shared columns, `layers` has `crs`, the coordinate systems a layer is drawn in, and its addresses are the
service's `GetMap` addresses. Only layers with a name are listed: the others only group them.
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (OWSLib ships no types)
import xml.etree.ElementTree as ET

import pyarrow as pa

from minetl.connectors.capabilities import TEXTS, CapabilitiesKind, Read, columns, footprint
from minetl.connectors.kind import PointsAt, Traits
from minetl.connectors.mirrored import Storage
from minetl.connectors.registry import connector
from minetl.core.errors import ChangedShapeError

VERSION = "1.3.0"  # asked for; a server that has only the older one answers with it
VERSIONS = ("1.1.1", VERSION)


@connector("wms")
class WmsConnector(CapabilitiesKind):
    """The layers of a Web Map Service, from its capabilities."""

    traits = Traits(
        storage=(Storage.REFERENCE, Storage.NEVER),
        is_listing=True,
        layers_option="layers",
        layer_path="#{}",
        points_at=PointsAt.LISTING,
        layer_in_query=("layers",),
        address=r"(?i)service=wms(?![a-z])|/wms/?(?=$|\?)|WMSServer",
        answers=lambda answer: b"wms_capabilities" in answer.head or b"wmt_ms_capabilities" in answer.head,
    )
    schema = columns(pa.field("crs", TEXTS))

    def capabilities_url(self) -> str:
        from owslib.map.common import WMSCapabilitiesReader

        return WMSCapabilitiesReader(VERSION).capabilities_url(self.spec.url)

    def read(self, body: bytes) -> Read:
        from owslib.wms import WebMapService

        version = ET.fromstring(body).get("version")
        if version not in VERSIONS:
            raise ChangedShapeError(f"the document is no WMS capabilities of version {' or '.join(VERSIONS)}")
        service = WebMapService(self.spec.url, version=version, xml=body)
        said = service.identification
        draw = service.getOperationByName("GetMap")
        addresses = [str(m["url"]) for m in draw.methods if str(m["type"]).lower() == "get"]
        layers = {
            name: {
                "name": name,
                "title": layer.title,
                "abstract": layer.abstract,
                "styles": list(layer.styles),
                "formats": draw.formatOptions,
                "addresses": addresses,
                "crs": sorted(layer.crsOptions),  # OWSLib gives them in no order
                "geometry_wkb": footprint(layer.boundingBoxWGS84),
                "fees": said.fees,
                "access_constraints": said.accessconstraints,
            }
            for name, layer in service.contents.items()
        }
        return Read(layers, {})
