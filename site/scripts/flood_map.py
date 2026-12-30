"""Draws the map of the flood example: `flood.json`, from the example's own program and data.

    PYTHONPATH=src:examples python site/scripts/flood_map.py examples/acme

Run it after a change to the program or to the ground, the creek or the houses. A test compares the numbers.
"""

import json
from pathlib import Path

import flood
import numpy as np
from scipy.ndimage import gaussian_filter, zoom
from skimage.measure import approximate_polygon, find_contours

RAIN = range(0, 160, 10)
FINE = 4  # how much finer the map is drawn than the survey is
SCALE = 5  # units of the drawing for one point of the survey


def numbers(ground: flood.Ground, creek: flood.Creek) -> dict:
    """Every house, for every rain: what the program says."""
    soil, near = flood.sediment(ground), {row[0] for row in flood.houses(creek, 400)}
    out: dict = {"rain": list(RAIN), "runoff": [], "points": int(ground.height.size), "houses": []}
    storms = [flood.Storm(ground, creek, rain) for rain in RAIN]
    out["runoff"] = [round(float(s.runoff)) for s in storms]
    for name, lon, lat, away in flood.houses(creek, 10_000):
        here = ground.at(lon, lat)
        beside = creek.near[here]
        land = ground.feeds(beside)
        out["houses"].append(
            {
                "name": name.title(),
                "near": name in near,
                "away": round(float(away)),
                "km2": round(float(ground.above[beside]) * flood.CELL**2 / 1e6, 2),
                "points": int(land.sum()),
                "sediment": round(float(soil[land].mean()), 1),
                "flow": [round(float(s.flow[beside]), 1) for s in storms],
                "why": [reason(s, here) for s in storms],
                "free": [bool(s.free[here]) for s in storms],
            }
        )
    return out


def reason(storm: flood.Storm, here: int) -> str:
    """Why a ghost can or cannot leave, with the depth where it is wet."""
    deep = f"{storm.water[here]:.1f} m of " if storm.water[here] >= flood.WET else ""
    return deep + storm.why(here)


def arrows(line: np.ndarray, size: list[int]) -> list[list[float]]:
    """Which way the creek runs: a place and a turn, at three places."""
    out = []
    for part in (0.2, 0.5, 0.7):
        i = int(len(line) * part)
        (x0, y0), (x, y), (x1, y1) = line[i - 6], line[i], line[i + 6]
        out.append([round(x, 1), round(size[1] - y, 1), round(float(np.degrees(np.arctan2(x1 - x0, y1 - y0))), 1)])
    return out


class Paper:
    """The drawing: north is up, and one point of the survey is `SCALE` units."""

    def __init__(self, ground: flood.Ground) -> None:
        self.shape = ground.shape
        self.size = [self.shape[1] * SCALE, self.shape[0] * SCALE]

    def area(self, field: np.ndarray, level: float, smooth: float = 1.5, closed: bool = True) -> str:
        """The outline of all that is above a level, as one path."""
        fine = gaussian_filter(zoom(field.reshape(self.shape), FINE, order=1, grid_mode=True, mode="nearest"), smooth)
        if closed:
            fine = np.pad(fine, 1, constant_values=min(fine.min(), level) - 1e-6)
        paths = []
        for line in find_contours(fine, level):
            if len(line) < 14:
                continue
            line = approximate_polygon((line - closed) * SCALE / FINE, 0.35)
            points = [f"{x:.1f} {self.size[1] - y:.1f}" for y, x in line]
            paths.append("M" + "L".join(points) + ("Z" if closed else ""))
        return "".join(paths)

    def spot(self, here: int) -> list[float]:
        y, x = divmod(int(here), self.shape[1])
        return [round((x + 0.5) * SCALE, 1), round(self.size[1] - (y + 0.5) * SCALE, 1)]


def rills(ground: flood.Ground, creek: flood.Creek, paper: Paper) -> list[list]:
    """Where rain gathers on its way to the creek: lines, thicker with more land above them."""
    bed, done, out = set(creek.points), set[int](), []
    heads = np.flatnonzero((ground.above >= 90) & (creek.near >= 0))
    for head in heads[np.argsort(ground.length[heads])]:
        line, here = [], int(head)
        while here >= 0 and here not in done and here not in bed:
            done.add(here)
            line.append(here)
            here = int(ground.to[here])
        if len(line) > 3:
            points = [paper.spot(p) for p in [*line, here]]
            ends = np.array([points[0], *points[1:-1], points[-1]])
            soft = np.array([ends[max(i - 2, 0) : i + 3].mean(axis=0) for i in range(len(ends))])
            soft[-1] = ends[-1]
            path = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in approximate_polygon(soft, 0.4))
            out.append([round(float(min(ground.above[line[-1]] / 900, 1)), 2), path])
    return out


def drawing(ground: flood.Ground, creek: flood.Creek) -> dict:
    paper = Paper(ground)
    height = gaussian_filter(ground.height, 1)
    north, east = np.gradient(height, flood.CELL)
    light = (1 + 0.7 * 2.5 * east - 0.7 * 2.5 * north) / np.sqrt(1 + (2.5 * east) ** 2 + (2.5 * north) ** 2)
    line = (creek.line * flood.DEGREE / flood.CELL * SCALE)[::3]
    wet = []
    for rain in RAIN:
        storm = flood.Storm(ground, creek, rain)
        depth = np.where(creek.near < 0, -2, storm.stage - creek.rise)
        wet.append(paper.area(np.clip(depth, -0.6, 0.6), 0.0, 1.2) if rain >= 30 else "")
    soil = np.log(np.maximum(gaussian_filter(flood.sediment(ground).reshape(ground.shape), 0.8), 1e-3))
    return {
        "size": paper.size,
        "shade": [paper.area(-light, -level, 3) for level in (0.95, 0.84, 0.72, 0.6, 0.45)],
        "lines": [paper.area(height, level, 3, closed=False) for level in range(20, 80, 10)],
        "soil": [paper.area(soil, np.log(level), 2) for level in (6, 14)],
        "rills": rills(ground, creek, paper),
        "creek": "M" + "L".join(f"{x:.1f} {paper.size[1] - y:.1f}" for x, y in approximate_polygon(line, 0.3)),
        "arrows": arrows(line, paper.size),
        "ford": paper.spot(creek.ford),
        "wet": wet,
        "spots": [paper.spot(ground.at(lon, lat)) for _, lon, lat, _ in flood.houses(creek, 10_000)],
        "land": [
            paper.area(ground.feeds(creek.near[ground.at(lon, lat)]).astype(float), 0.5, 2.5)
            for _, lon, lat, _ in flood.houses(creek, 10_000)
        ],
    }


if __name__ == "__main__":
    flood.acme.collect()
    ground = flood.Ground()
    creek = flood.Creek(ground)
    out = {"numbers": numbers(ground, creek), "drawing": drawing(ground, creek)}
    file = Path(__file__).with_name("flood.json")
    file.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{file.name}: {file.stat().st_size // 1000} kB")
