# Acme

The program behind the three stories. It plays the three offices with a small web server on your own computer, and runs minetl against them.

```sh
git clone --depth 1 https://github.com/drksci/minetl
cd minetl
uv run examples/acme.py
```

<!-- output: acme -->

## Files

The offices' lists are plain files in [`examples/acme`](../../../examples/acme). Change them as you like, and run the program again.

| File | Is |
|---|---|
| `town_hall.csv` | a spreadsheet, with ghosts in a column and heights in feet |
| `tourist_board.geojson` | a map, with ghosts in a sentence |
| `ghost_society.csv` | a list of letters, with the address of each scan |

Everything minetl keeps goes into `examples/acme/out`. Delete that folder to start over.

## Program

<!-- example: acme -->

## Ideas

- **Add a house** to one list. One list is downloaded, and its table has one more row.
- **Add a column.** It appears in the table by itself: no schema has to be changed first.
- **Add an office.** Put a file in the folder, and its name and format in `OFFICES`.
