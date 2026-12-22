"""Edition check of the site scenes: every adit and decline ends at a portal on the surface, recorded or projected, and
a shaft's top is on it. Read-only, warnings only: the scene already withholds the portal of what does not reach the
ground (it carries `surface_gap_m`), so one working never holds an edition."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
import json
from typing import Any, cast

import pyarrow as pa

from minetl.core.ids import Kind, Urn
from minetl.core.status import Finding, Level

SUBJECT = Urn(kind=Kind.TABLE, id="derived/terrain/site-scene")


def run_scene_checks(scenes: pa.Table) -> list[Finding]:
    """One finding each for adits and declines without a portal and for shaft tops off the ground."""
    counts = {"portals": [0, 0], "collars": [0, 0]}  # check -> [workings, sites]
    for text in scenes["scene"].to_pylist():
        if '"surface_gap_m"' not in text:
            continue
        gaps = [e["kind"] for e in cast("list[dict[str, Any]]", json.loads(text)["elements"]) if "surface_gap_m" in e]
        for check, n in (
            ("collars", gaps.count("shaft")),
            ("portals", len(gaps) - gaps.count("shaft")),
        ):
            counts[check][0] += n
            counts[check][1] += bool(n)
    said = {
        "portals": "adits or declines reach no portal on the surface",
        "collars": "shaft tops are off the surface",
    }
    return [
        Finding(
            check=Urn(kind=Kind.CHECK, id=f"scene/{check}"),
            subject=SUBJECT,
            level=Level.WARN if n else Level.PASS,
            message=f"{n} {said[check]}, at {sites} sites" if n else "",
        )
        for check, (n, sites) in counts.items()
    ]
