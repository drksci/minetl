"""A site's group members as every dossier stage reads them (PLATFORM 3.13).

A reviewer folds other sites into a site's dossier with `members` in `catalog/dossier/sites/<site id>.yaml` (kind
`member` of `dossier/site_overrides`). The request runs the lead site only, so a member's registry row is read from
the whole registry (a facet binds `registry/sites` a second time, under a name other than the subject's `sites`) and
placed relative to the lead: metres east and north of the lead's recorded position, distance and bearing.

The stages use this one reading: a model work item gives the members' records as a `members` context
(`work_item`, param `members`), placement offers `site_point:<member>` and the members' openings as tie targets, the
surface chips draw the members' positions, and the dossier lists the group. A site with no members reads nothing here
and every stage is as it was without it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc

from minetl.facets.dossier.overrides import by_site

M_PER_DEG = 111_320.0


@dataclass(frozen=True)
class Member:
    """One member of a lead site's group: its registry row (None when the registry has no such site) and where it
    lies from the lead's recorded position."""

    site_id: str
    reason: str
    row: dict[str, Any] | None
    east_m: float | None
    north_m: float | None

    @property
    def name(self) -> str | None:
        return None if self.row is None else cast("str | None", self.row.get("name"))

    @property
    def distance_m(self) -> float | None:
        return None if self.east_m is None or self.north_m is None else round(math.hypot(self.east_m, self.north_m), 1)

    @property
    def bearing_deg(self) -> float | None:
        if self.east_m is None or self.north_m is None:
            return None
        return round(math.degrees(math.atan2(self.east_m, self.north_m)) % 360.0, 1)

    def tag(self) -> dict[str, Any]:
        """What every row read for this member carries: its id, its distance and bearing from the lead."""
        return {"member_site_id": self.site_id, "distance_m": self.distance_m, "bearing_deg": self.bearing_deg}

    def entry(self) -> dict[str, Any]:
        """The member as the group lists it."""
        return {**self.tag(), "name": self.name, "reason": self.reason, "east_m": self.east_m, "north_m": self.north_m}


def offset(lon: float, lat: float, lon0: float, lat0: float) -> tuple[float, float]:
    """Metres east and north of (lon0, lat0): equirectangular, good to centimetres inside a few kilometres."""
    return (lon - lon0) * M_PER_DEG * math.cos(math.radians(lat0)), (lat - lat0) * M_PER_DEG


def _plain(row: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if not isinstance(v, bytes) and not (isinstance(v, float) and v != v)}


def members_of(
    overrides: pa.Table | None, registry: pa.Table | None, leads: Mapping[str, Mapping[str, Any]]
) -> dict[str, list[Member]]:
    """The members of each lead site in `leads` (site id -> its registry row), in the order of the site's file. Only
    the members' registry rows are read; a lead with no members is not in the result."""
    wanted = {s: o.members for s, o in by_site(overrides).items() if s in leads and o.members}
    if not wanted:
        return {}
    ids = sorted({m for ms in wanted.values() for m in ms})
    rows: dict[str, dict[str, Any]] = {}
    if registry is not None and registry.num_rows and "site_id" in registry.column_names:
        picked = registry.filter(pc.is_in(registry["site_id"], pa.array(ids)))  # pyright: ignore[reportUnknownMemberType]
        rows = {str(r["site_id"]): _plain(r) for r in picked.to_pylist()}
    out: dict[str, list[Member]] = {}
    for lead_id, ms in wanted.items():
        lead = leads[lead_id]
        for mid, reason in ms.items():
            row = rows.get(mid)
            east = north = None
            if row is not None and None not in (row.get("lon"), row.get("lat"), lead.get("lon"), lead.get("lat")):
                e, n = offset(float(row["lon"]), float(row["lat"]), float(lead["lon"]), float(lead["lat"]))
                east, north = round(e, 1), round(n, 1)
            out.setdefault(lead_id, []).append(Member(mid, reason, row, east, north))
    return out
