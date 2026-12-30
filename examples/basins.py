"""Which rivers do Queensland's abandoned mines drain to?

One list has the mines, another has the outlines of the river basins, and neither
mentions the other. Both are read from the published datasets, over the web.
"""

from collections import Counter

import duckdb
from shapely import STRtree, from_wkb, points

DATA = "hf://datasets/drksci"
MINES = f"{DATA}/minetl-facets/facets/site/all/*.parquet"
BASINS = f"{DATA}/minetl-source/tables/au_qld_drainage_basins/data/*.parquet"


# %% Mines
# From the joined table: every site that Queensland's own register calls an abandoned
# mine. Those are the publisher's words, kept as they are.
def mines() -> list[tuple[float, float]]:
    return duckdb.sql(f"""
        SELECT lon, lat FROM '{MINES}'
        WHERE status_raw = 'ABANDONED MINE' AND lon IS NOT NULL
    """).fetchall()


# %% Basins
# From the source table: the outlines, as the state's water map serves them.
def basins() -> list[tuple]:
    rows = duckdb.sql(f"SELECT basin_name, geometry_wkb FROM '{BASINS}'").fetchall()
    return [(name, from_wkb(shape)) for name, shape in rows]


# %% Join
# A point belongs to the basin it lies in. The tree finds the few outlines near a
# point, so 15,000 points take a second or two. One basin is on the state's map twice,
# for its own part and for the whole, so a mine is counted once for each name.
def drained(places: list[tuple], outlines: list[tuple]) -> Counter:
    tree = STRtree([shape for _, shape in outlines])
    found = zip(*tree.query(points(places), predicate="within"), strict=True)
    return Counter(name for _, name in {(mine, outlines[at][0]) for mine, at in found})


if __name__ == "__main__":
    places, outlines = mines(), basins()
    found = drained(places, outlines)
    print(f"{len(places)} mines, {len(dict(outlines))} basins")
    for name, count in found.most_common(6):
        print(f"{name} | {count}")
    print(f"in no basin | {len(places) - found.total()}")
