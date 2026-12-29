# Gap

No list says how many ghosts the Old Mill has. Somebody counted them once, and wrote it in a letter.

<!-- figure: gap -->

## Lesson

- **A gap is not an error.** It says why it is empty, and what could fill it.
- **The work will be done when somebody wants the answer.** A thousand letters that nobody asks about will never be read.
- **The smallest budget is tried first.** Here that is a scan of the letter, so no AI model is asked.
- **The number brings its evidence:** the letter, the page and the words.

## Steps

The application sends one query, and the shape of its answer never changes. Follow it here, or read how a [polyfill](../polyfill.md) is chosen and how an application [asks for work](../api/write.md).

<!-- figure: fill -->

## Query

The Python works today, on the office's own tables, after [running](acme.md) the program. The GraphQL is what an application will send once the API is built.

<!-- tabs -->

```python "GHOST_CT IS NULL"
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

```graphql "how by with from at confidence"
query OldMill {
  node(id: "3") {
    ... on House {
      name
      ghosts
      budget
      cells { ghosts { value missing how by with from at confidence } }
      documents { title }
    }
  }
}
```

<!-- /tabs -->

Python prints:

```text title="Output" "letters/old-mill.pdf"
OLD MILL: no number, but see letters/old-mill.pdf
```
