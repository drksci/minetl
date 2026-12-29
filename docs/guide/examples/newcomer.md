# Newcomer

A fourth office starts to publish: the police station keeps a list of what people report. Add it to the county, then ask a question that takes two offices to answer. This follows the [first run](https://drksci.github.io/minetl/#run), and takes five minutes.

<!-- figure: newcomer -->

## File

Save the station's list beside the others, as `examples/acme/police_station.csv`:

```text title="examples/acme/police_station.csv" "HOUSE_NO"
CASE,HOUSE_NO,SEEN,NOTE
P-101,1,2026-10-31,White figure at the window
P-102,1,2026-11-02,Chains heard on the stairs
P-103,2,2026-11-13,It was the cat
```

## Line

Add the office to `OFFICES` in `examples/acme.py`:

```python title="examples/acme.py" ins={5}
OFFICES = {
    "town_hall": "csv",
    "tourist_board": "geojson",
    "ghost_society": "csv",
    "police_station": "csv",
}
```

From that line the program writes these settings, and they are all that minetl gets:

```yaml "kind: file"
xx_police_station:
  title: Haunted houses, by the Police Station
  publisher: "Police Station, Acme County"
  country: XX
  url: "http://127.0.0.1:8765/police_station.csv"
  kind: file
  options: {format: csv}
  cadence: always
  licence: CC-BY-4.0
  redistribute: yes
  role: primary
  status: active
```

`kind` names the [connector](../connectors.md) that reads it. A map server or a register with pages would have another `kind`, and still no code.

## Run

```sh
uv run examples/acme.py
```

Only the new list is downloaded. The tables of the other offices are left out here:

```text title="Output" "police_station: downloaded, 1 kept"
town_hall: not changed, 1 kept
tourist_board: not changed, 1 kept
ghost_society: not changed, 1 kept
police_station: downloaded, 1 kept
    CASE | HOUSE_NO | SEEN | NOTE
    P-101 | 1 | 2026-10-31 | White figure at the window
    P-102 | 1 | 2026-11-02 | Chains heard on the stairs
    P-103 | 2 | 2026-11-13 | It was the cat
```

## Query

Where are ghosts reported most? The station writes the Town Hall's house numbers, so the two tables join on them. Any program that reads Parquet can
do this. Here it is [DuckDB](https://duckdb.org), from Python:

```python title="sightings.py" "USING (HOUSE_NO)"
import duckdb

TABLES = "examples/acme/out/store/tables"
houses = duckdb.sql(f"""
    SELECT HOUSE_NM, GHOST_CT, count(*) AS reports, max(SEEN) AS latest
    FROM '{TABLES}/xx_police_station/**/*.parquet'
    JOIN '{TABLES}/xx_town_hall/**/*.parquet' USING (HOUSE_NO)
    GROUP BY ALL
    ORDER BY reports DESC
""")
for house, ghosts, reports, latest in houses.fetchall():
    print(f"{house}: {ghosts} ghosts, {reports} reported, last on {latest}")
```

Save it as `sightings.py`, and run it with `uv run sightings.py`:

```text title="Output"
RAVEN HALL: 3 ghosts, 2 reported, last on 2026-11-02
GLOOM COTTAGE: 13 ghosts, 1 reported, last on 2026-11-13
```

## Lesson

- **A new source is settings, not code.** It gets everything the others have: change checks, versions, and holds when an answer looks wrong.
- **Nothing was done twice.** The other three offices were asked, and none was downloaded again.
- **You joined these two tables yourself**, because they share a number. Most offices share none. That is what [match](../match.md) is for.

To undo it, delete the file and the line. To go further, see [every setting of an entry](../catalogue.md#entry) and [every
connector](../connectors.md#reference).
