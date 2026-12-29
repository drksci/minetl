# Nearest

Which mines are near this point? One question to a public file, with no spatial database.

<!-- figure: nearest -->

## Run

<!-- example: nearest -->

## Method

The file is on Hugging Face, and DuckDB reads only the parts it needs. The box in `WHERE` removes nearly every row by comparing two numbers. The
distance then only has to sort the few that are left. It treats the ground as flat, which is right to well under 1% over 25 km.

Mary Kathleen stands first, joined from five source records. Three more sites within 300 m are parts of the same mine, which a national list
keeps apart. Whether such records are one site is a question for [Match](../match.md).

## Next

- Pass your own place: `nearest.py 146.25 -20.08`. Longitude comes first.
- Files divided by map area, so that a query reads only its own region, are [designed](../write.md#partitions).
