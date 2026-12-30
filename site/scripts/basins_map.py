"""Draws the map of the page Basins: the outlines, simplified, and the mines counted in each."""

import json
from pathlib import Path

import basins

WIDE = 420
outlines = basins.basins()
found = basins.drained(basins.mines(), outlines)
west, south = min(s.bounds[0] for _, s in outlines), min(s.bounds[1] for _, s in outlines)
east, north = max(s.bounds[2] for _, s in outlines), max(s.bounds[3] for _, s in outlines)
scale = WIDE / ((east - west) * 0.93)  # a degree of longitude is shorter, by the cosine of 21 degrees


def spot(x: float, y: float) -> str:
    return f"{(x - west) * 0.93 * scale:.0f} {(north - y) * scale:.0f}"


def path(shape) -> str:
    small = shape.simplify(0.04)
    parts = [p for p in getattr(small, "geoms", [small]) if p.area > 0.01]
    return "".join("M" + "L".join(spot(x, y) for x, y, *_ in p.exterior.coords[:-1]) + "Z" for p in parts)


def middle(shape) -> list[int]:
    at = shape.representative_point()
    return [round((at.x - west) * 0.93 * scale), round((north - at.y) * scale)]


drawn = [
    {"name": name, "mines": found[name], "at": middle(shape), "path": path(shape)}
    for name, shape in dict(outlines).items()
]
size = [WIDE, round((north - south) * scale)]
Path(__file__).with_name("basins.json").write_text(
    json.dumps({"size": size, "basins": drawn}, separators=(",", ":")) + "\n"
)
