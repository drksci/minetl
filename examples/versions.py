"""What did an office change, and when?

minetl keeps each version of a list as the office served it. This program reads the
versions of the Town Hall's list from the store, and prints every cell that differs.
"""

import csv
import json
from itertools import pairwise

import acme
import duckdb

SOURCE = "xx_town_hall"


# %% Versions
# A fetch that found something new left a snapshot: a small file that names its parent,
# the one before it. Following the parents gives the order.
def versions() -> list[str]:
    files = (acme.WORK / "store/snapshots" / SOURCE).glob("*.json")
    child = {}
    for file in files:
        snapshot = json.loads(file.read_text())
        child[snapshot["parent"]] = snapshot["snapshot_id"]
    order, last = [], None
    while last in child:
        last = child[last]
        order.append(last)
    return order


# %% Bytes
# The answer itself is beside it, byte for byte. This one is a CSV file.
def rows(version: str) -> dict[str, dict]:
    pack = f"{acme.WORK}/store/raw/{SOURCE}/{version}-*.parquet"
    ((body,),) = duckdb.sql(f"SELECT body FROM '{pack}'").fetchall()
    lines = csv.DictReader(body.decode().splitlines())
    return {row["HOUSE_NO"]: row for row in lines}


# %% Difference
# Two versions are compared by the office's own key, so a list in another order is no
# change.
if __name__ == "__main__":
    kept = versions()
    print(f"{len(kept)} versions")
    for before, after in pairwise(kept):
        old, new = rows(before), rows(after)
        for key in sorted(old.keys() | new.keys()):
            was, now = old.get(key, {}), new.get(key, {})
            for column in was | now:
                if was.get(column) != now.get(column):
                    name = (now or was)["HOUSE_NM"]
                    print(f"{name}, {column}: {was.get(column)} -> {now.get(column)}")
