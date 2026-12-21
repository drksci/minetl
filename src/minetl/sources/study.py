"""Study areas: the named places a bounded source or a per-site capture is limited to.

They are declared in `catalog/minetl/study_areas.yaml`.

A source such as a national stream network is too large to take whole while only a few places need it. A catalogue
entry names a study area, and a connector reads only inside the area's longitude/latitude envelopes. An area is points
with a buffer (the exemplar sites) or explicit envelopes (a mining field). Widening the area is an edit to this file and
the next run fetches the difference; nothing else in the code names a place.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from minetl.core.errors import ChangedShapeError

BBox = tuple[float, float, float, float]  # lon_min, lat_min, lon_max, lat_max
KM_PER_DEGREE = 111.32


class StudyArea(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = ""
    buffer_km: float = 0.0
    points: dict[str, tuple[float, float]] = {}  # name -> (lon, lat)
    envelopes: tuple[BBox, ...] = ()

    def boxes(self) -> tuple[BBox, ...]:
        """Every envelope of the area: the explicit ones, then one box per point, sorted by name for a stable order."""
        out = list(self.envelopes)
        for name in sorted(self.points):
            lon, lat = self.points[name]
            dlat = self.buffer_km / KM_PER_DEGREE
            dlon = self.buffer_km / (KM_PER_DEGREE * max(math.cos(math.radians(lat)), 0.01))
            out.append((round(lon - dlon, 6), round(lat - dlat, 6), round(lon + dlon, 6), round(lat + dlat, 6)))
        return tuple(out)


def load_study_area(catalog_dir: Path, name: str) -> StudyArea:
    path = catalog_dir / "minetl" / "study_areas.yaml"
    data = cast("object", yaml.safe_load(path.read_text()))
    raw = cast("dict[str, Any]", data).get(name) if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        raise ChangedShapeError(f"no study area {name!r} in {path}")
    try:
        return StudyArea.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ChangedShapeError(f"study area {name}: {first['loc']}: {first['msg']}") from None
