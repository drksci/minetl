"""Which ghosts does Cold Creek cut off when it rains?

Ghosts cannot cross running water. The ground comes from a lidar survey, the creek from
a map, the rain from a gauge and the houses from the Town Hall. Each is a source of its
own, and none of them knows the answer.
"""

import heapq

import acme
import duckdb
import numpy as np
from scipy.ndimage import label
from shapely import from_wkb, get_coordinates, segmentize

CELL = 15  # metres between two points of the survey
DEGREE = 111_320  # metres, at the equator, where Acme County lies
CURVE = 78  # the curve number: how much of the rain runs off a meadow
STORM = 3  # hours in which the rain of a day falls, evenly
STEP = 0.05  # hours in one burst of that rain
ROUGH = 0.05  # Manning's n: how much grassy banks slow the water
FORD = 0.15  # metres of water that close the ford
WET = 0.05  # metres: less water than this is more than the survey can tell


# %% Sources
# Three more sources, added as every source is: a file and one line. minetl fetches them,
# keeps them as they were served, and makes a table of each.
acme.OFFICES |= {"lidar_survey": "csv", "creek_map": "geojson", "rain_gauge": "csv"}


def rows(source: str, columns: str, rest: str = "") -> list[tuple]:
    files = f"{acme.WORK}/store/tables/xx_{source}/**/*.parquet"
    return duckdb.sql(f"SELECT {columns} FROM '{files}' {rest}").fetchall()


# %% Ground
# Water runs downhill, so the ground says where rain goes. First hollows are filled to
# the brim, from the lowest edge inwards (priority flood). Then every point drains to its
# steepest neighbour (D8), and knows how much land is above it.
class Ground:
    def __init__(self) -> None:
        points = rows("lidar_survey", "Z::DOUBLE", "ORDER BY N::DOUBLE, E::DOUBLE")
        wide = rows("lidar_survey", "count(DISTINCT E)")[0][0]
        self.height = np.array(points).reshape(-1, wide)
        self.shape, size = self.height.shape, self.height.size
        full = self.height.ravel().copy()
        seen = np.arange(size) >= size - wide
        heap = [(full[i], i) for i in np.flatnonzero(seen)]
        heapq.heapify(heap)
        while heap:
            level, here = heapq.heappop(heap)
            for near in self.around(here):
                if not seen[near]:
                    seen[near], full[near] = True, max(full[near], level + 1e-4)
                    heapq.heappush(heap, (full[near], near))
        self.order = np.argsort(full, kind="stable")
        self.to = np.array([self.steepest(full, here) for here in range(size)])
        self.above, self.length = np.ones(size), np.zeros(size)
        self.top = self.height.ravel().copy()
        for here in self.order[::-1]:
            if (down := self.to[here]) >= 0:
                self.above[down] += self.above[here]
                self.length[down] = max(self.length[down], self.length[here] + CELL)
                self.top[down] = max(self.top[down], self.top[here])

    def steepest(self, full: np.ndarray, here: int) -> int:
        """The neighbour that water runs to, or -1 at the edge where it leaves."""
        wide = self.shape[1]
        lower = [near for near in self.around(here) if full[near] < full[here]]
        falls = {
            n: (full[here] - full[n])
            / (1 if (n - here) in (1, -1, wide, -wide) else 2**0.5)
            for n in lower
        }
        return max(falls, key=falls.get, default=-1)

    def around(self, here: int) -> list[int]:
        (y, x), (high, wide) = divmod(here, self.shape[1]), self.shape
        ys, xs = (
            range(max(y - 1, 0), min(y + 2, high)),
            range(max(x - 1, 0), min(x + 2, wide)),
        )
        return [j * wide + i for j in ys for i in xs]

    def feeds(self, here: int) -> np.ndarray:
        """The land whose rain comes past this point."""
        land = np.zeros(self.to.size, bool)
        for point in self.order:
            down = self.to[point]
            land[point] = point == here or (down >= 0 and land[down])
        return land

    def at(self, lon: float, lat: float) -> int:
        return int(lat * DEGREE // CELL) * self.shape[1] + int(lon * DEGREE // CELL)


# %% Soil
# Much water on a steep slope carries soil away. This index of sediment transport is 1 on
# a field of 22 m at a slope of 9 per cent (Moore and Burch).
def sediment(ground: Ground) -> np.ndarray:
    slope = np.arctan(np.hypot(*np.gradient(ground.height, CELL))).ravel()
    return (ground.above * CELL / 22.13) ** 0.6 * (np.sin(slope) / 0.0896) ** 1.3


# %% Creek
# The map says which points are creek. Every other point then has a height above the
# creek that it drains to: the lower that is, the sooner it is wet (HAND).
class Creek:
    def __init__(self, ground: Ground) -> None:
        line, lon, lat = rows("creek_map", "geometry_wkb, FORD_LON, FORD_LAT")[0]
        self.line = get_coordinates(segmentize(from_wkb(line), CELL / 3 / DEGREE))
        self.points = sorted({ground.at(*p) for p in self.line})
        self.ford = ground.at(lon, lat)
        flat = ground.height.ravel()
        self.near = np.full(flat.size, -1)
        self.near[self.points] = self.points
        for here in ground.order:
            if self.near[here] < 0 and ground.to[here] >= 0:
                self.near[here] = self.near[ground.to[here]]
        self.rise = np.where(
            self.near < 0, np.inf, np.maximum(flat - flat[self.near], 0)
        )


# %% Storm
# Rain to runoff by the curve number, and runoff to flow by the unit hydrograph (both of
# the US Soil Conservation Service): each burst of rain makes a small wave, as late as the
# water has far to come (Kirpich), and the waves add up. Then flow to depth by Manning's
# formula, on the shape of this very valley.
class Storm:
    def __init__(self, ground: Ground, creek: Creek, rain: float) -> None:
        flat, keeps = ground.height.ravel(), 25400 / CURVE - 254
        hours = np.linspace(0, STORM, round(STORM / STEP) + 1)
        fallen = rain * hours / STORM
        ran = np.maximum(fallen - 0.2 * keeps, 0) ** 2 / (fallen + 0.8 * keeps)
        self.runoff = ran[-1]
        km2 = ground.above[creek.points] * CELL**2 / 1e6
        length = np.maximum(ground.length[creek.points], CELL)
        fall = np.maximum(ground.top - flat, 1)[creek.points] / length
        travel = 0.0195 * length**0.77 * fall**-0.385 / 60
        peak = STEP / 2 + 0.6 * travel
        since = np.arange(0, 2 * STORM, STEP)[:, None] - hours[:-1]
        wave = np.interp(since / peak[:, None, None], [0, 1, 2.67], [0, 1, 0])
        self.flow = np.zeros(flat.size)
        self.flow[creek.points] = 0.208 * km2 / peak * (wave @ np.diff(ran)).max(axis=1)
        reach = len(creek.line) * CELL / 3
        slope = (flat[creek.points].max() - flat[creek.points].min()) / reach
        stages, carried = np.arange(0, 6, 0.05), []
        for stage in stages:
            wet = np.maximum(stage - creek.rise, 0)
            area = wet.sum() * CELL**2 / reach
            width = max((wet > 0).sum() * CELL**2 / reach, 1)
            carried.append(area * (area / width) ** (2 / 3) * slope**0.5 / ROUGH)
        depth = np.interp(self.flow, carried, stages)
        self.stage = np.where(creek.near < 0, 0, depth[creek.near])
        self.water = np.maximum(self.stage - creek.rise, 0)
        # A ghost walks on dry ground only, and over the ford while the creek is low.
        dry = self.water < WET
        dry[creek.points] = False
        dry[ground.around(creek.ford)] |= self.water[creek.ford] < FORD
        lands = label(dry.reshape(ground.shape))[0].ravel()
        town = creek.ford // ground.shape[1] * ground.shape[1]
        self.free = (lands == lands[town]) & dry
        self.closed = self.water[creek.ford] >= FORD

    def why(self, here: int) -> str:
        if self.free[here]:
            return "a dry way to town"
        if self.water[here] >= WET:
            return "water at the door"
        return "the ford is closed" if self.closed else "water all round"


# %% Answer
# One row for each house that the rule picks. A house far from the creek is not worked
# out at all.
def houses(creek: Creek, within: float) -> list[tuple]:
    found = []
    for name, lon, lat in rows("town_hall", "HOUSE_NM, LON::DOUBLE, LAT::DOUBLE"):
        away = np.hypot(*(creek.line - (lon, lat)).T).min() * DEGREE
        if away <= within:
            found.append((name, lon, lat, away))
    return found


if __name__ == "__main__":
    acme.collect()
    ground = Ground()
    creek = Creek(ground)
    day, rain = rows("rain_gauge", "DAY, RAIN_MM::DOUBLE", "ORDER BY 2 DESC LIMIT 1")[0]
    storm = Storm(ground, creek, rain)
    soil = sediment(ground)
    print(f"{day}: {rain:g} mm of rain, and {storm.runoff:.0f} mm of it runs off")
    print("house | creek_m | flow_m3s | water_m | sediment | ghosts | why")
    for name, lon, lat, away in houses(creek, within=400):
        here = ground.at(lon, lat)
        beside = creek.near[here]
        flow, water = storm.flow[beside], storm.water[here]
        washed = soil[ground.feeds(beside)].mean()
        ghosts = "free to go" if storm.free[here] else "cut off"
        row = [f"{away:.0f}", f"{flow:.1f}", f"{water:.1f}", f"{washed:.1f}"]
        print(" | ".join([name, *row, ghosts, storm.why(here)]))
