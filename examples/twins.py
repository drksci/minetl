"""One table of houses from two lists, in which every number says who said it.

The unify layer will do this from settings, for any source. Here it is written out by
hand, for one county, so that you can see and change each step.
"""

import re
from math import dist

import acme
import duckdb
from shapely import from_wkb

NEAR = 50  # metres: two records further apart than this are two houses
DEGREE = 111_320  # metres, at the equator, where Acme County lies


def rows(source: str, columns: str) -> list[tuple]:
    files = f"{acme.WORK}/store/tables/xx_{source}/**/*.parquet"
    return duckdb.sql(f"SELECT {columns} FROM '{files}'").fetchall()


# %% Map
# Both lists are put into the same words: a name, a place and a number of ghosts. The
# Town Hall has a column for ghosts. The Tourist Board has them in a sentence.
def town_hall() -> list[dict]:
    columns = "HOUSE_NM, LON::DOUBLE, LAT::DOUBLE, GHOST_CT"
    return [
        {"name": name, "at": (lon, lat), "ghosts": ghosts, "by": "Town Hall"}
        for name, lon, lat, ghosts in rows("town_hall", columns)
    ]


def tourist_board() -> list[dict]:
    found = []
    for title, about, place in rows("tourist_board", "title, about, geometry_wkb"):
        point, said = from_wkb(place), re.search(r"(\d+) ghosts", about)
        ghosts = said[1] if said else None
        at = (point.x, point.y)
        found.append({"name": title, "at": at, "ghosts": ghosts, "by": "Tourist Board"})
    return found


# %% Match
# Two records are one house if they are near each other and their names agree, once
# capitals and what stands in brackets are set aside.
def plain(name: str) -> str:
    return re.sub(r"\(.*?\)", "", name).strip().lower()


def apart(one: dict, other: dict) -> float:
    return dist(one["at"], other["at"]) * DEGREE


def same(one: dict, other: dict) -> bool:
    return apart(one, other) <= NEAR and plain(one["name"]) == plain(other["name"])


# %% Choose
# A number from a column comes before one from a sentence, so the Town Hall is asked
# first. The other answer is kept beside it.
if __name__ == "__main__":
    acme.collect()
    print("house | records | metres apart | ghosts | said by | also said")
    for house in town_hall():
        twins = [other for other in tourist_board() if same(house, other)]
        said = [record for record in [house, *twins] if record["ghosts"]]
        first = said[0] if said else {"ghosts": "-", "by": "-"}
        others = [f"{record['ghosts']}, by the {record['by']}" for record in said[1:]]
        metres = f"{apart(house, twins[0]):.0f}" if twins else "-"
        row = [house["name"], str(1 + len(twins)), metres, first["ghosts"], first["by"]]
        print(" | ".join([*row, "; ".join(others) or "-"]))
