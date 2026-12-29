# Gap

No list says how many ghosts the Old Mill has. Somebody counted them once, and wrote it in a letter.

<!-- figure: gap -->

## Lesson

- **A gap is not an error.** It says why it is empty, and what could fill it.
- **The work is done when somebody wants the answer.** A thousand letters that nobody asks about are never read.
- **The cheapest place is tried first.** Here that is a scan of the letter, so no AI model is asked.
- **The number brings its evidence:** the letter, the page and the words.

## Steps

This is what an application sees meanwhile. It sends one query, and the shape of the answer never changes. Choose a step:

<!-- figure: fill -->

A gap is an outline, and what is on its way shimmers.

## Query

In GraphQL, the question an application will ask, once the API is built. In Python, what can be asked of the office's own tables today, after [running](acme.md) the program.

<!-- tabs -->

```graphql
query OldMill {
  node(id: "3") {
    ... on House {
      name
      ghosts
      budget
      cells { ghosts { value missing origin source } }
      documents { title }
    }
  }
}
```

```python
import duckdb

TABLES = "examples/acme/out/store/tables"
gaps = duckdb.sql(f"""
    SELECT HOUSE_NM, letter
    FROM '{TABLES}/xx_town_hall/**/*.parquet'
    JOIN '{TABLES}/xx_ghost_society/**/*.parquet' ON house ILIKE '%' || HOUSE_NM
    WHERE GHOST_CT IS NULL
""")
for house, letter in gaps.fetchall():
    print(f"{house}: no number, but see {letter}")
```

<!-- /tabs -->

Python prints:

```text title="Output"
OLD MILL: no number, but see letters/old-mill.pdf
```

Read more: [polyfill](../polyfill.md), and [asking for work](../api/write.md) over the API.
