# Twins

Two offices list the same house, under two names and with two numbers of ghosts. Choose a stage to follow them.

<!-- figure: twins -->

## Lesson

- **Nobody's list is changed.** Each office's table stays in its own words. The shared words are in a table of their own.
- **Two records become one house for a reason**, and the reason is kept: 11 metres apart, and the same name.
- **One answer is shown, by a fixed order.** A number that an office wrote in a column comes before one that a rule read out of a sentence. So the
  answer is 3, and 13 is kept as what the Tourist Board said.

## Query

In GraphQL, the question an application will ask, once the API is built. In Python, what can be asked of the office's own tables today, after [running](acme.md) the program.

<!-- tabs -->

```graphql
query RavenHall {
  node(id: "1") {
    ... on House {
      name
      ghosts
      cells { ghosts { value origin source said } }
    }
  }
}
```

```python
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

<!-- /tabs -->

Python prints:

```text title="Output"
Town Hall: RAVEN HALL, 3
Tourist Board: Raven Hall (Haunted!), 13 ghosts, best seen at midnight
```

## Try

The first three stages are built. [Run them](acme.md), then change the name or the position of Raven Hall in one of the lists.

Read more: [map](../map.md), [match](../match.md), and the [order](../match.md#values) that picks the answer.
