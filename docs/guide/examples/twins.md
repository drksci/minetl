# Twins

Two offices list the same house, under two names and with two numbers of ghosts. Choose a stage to follow them.

<!-- figure: twins -->

## Lesson

- **Nobody's list is changed.** Each office's table stays in its own words. The shared words are in a table of their own.
- **Two records will become one house for a reason**, and the reason is kept: 11 metres apart, and the same name.
- **One answer is shown, by a fixed order.** A number that an office wrote in a column comes before one that a rule read out of a sentence. So the
  answer is 3, and 13 is kept as what the Tourist Board said.

## Query

The Python works today, on the office's own tables, after [running](acme.md) the program. The GraphQL is what an application will send once the API is built.

<!-- tabs -->

```python "ILIKE 'raven%'"
import duckdb

TABLES = "examples/acme/out/store/tables"
lists = duckdb.sql(f"""
    SELECT 'Town Hall', HOUSE_NM, GHOST_CT
    FROM '{TABLES}/xx_town_hall/**/*.parquet' WHERE HOUSE_NM ILIKE 'raven%'
    UNION ALL
    SELECT 'Tourist Board', title, about
    FROM '{TABLES}/xx_tourist_board/**/*.parquet' WHERE title ILIKE 'raven%'
""")
for office, house, ghosts in lists.fetchall():
    print(f"{office}: {house}, {ghosts}")
```

```graphql "how by from said"
query RavenHall {
  node(id: "1") {
    ... on House {
      name
      ghosts
      cells { ghosts { value how by from said } }
    }
  }
}
```

<!-- /tabs -->

Python prints:

```text title="Output" "3" "13 ghosts"
Town Hall: RAVEN HALL, 3
Tourist Board: Raven Hall (Haunted!), 13 ghosts, best seen at midnight
```

## Try

The first three stages are built. [Run them](acme.md), then change the name or the position of Raven Hall in one of the lists. How the records become one is explained in [map](../map.md) and [match](../match.md), with the
[order](../match.md#values) that picks the answer.
