# Versions

Public lists are corrected and overwritten without a word, and the old one is gone. minetl keeps each version as it was served. This example asks the store what the Town Hall changed. It takes a minute, after the [first run](https://drksci.github.io/minetl/#run) and the [change](https://drksci.github.io/minetl/#change) on the front page, which gives Gloom Cottage 1,300 ghosts.

```sh "examples/versions.py"
uv run examples/versions.py
```

<!-- output: versions -->

Nothing was set up for this. The first version was kept because every version is, and the second is there because its bytes were different.

## Program

<!-- example: versions -->

## Changes

- **Add a house** to `town_hall.csv`, run `examples/acme.py`, then this program: each cell of the new row is printed, from `None` to its value.
- **Change the order of the rows.** A third version is kept, because the bytes differ, and no cell is printed, because no record does.

The published datasets keep their versions in the same way: see `raw` and `snapshots` in [data](../data.md#source).
