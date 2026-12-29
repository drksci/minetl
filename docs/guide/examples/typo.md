# Typo

On Monday Gloom Cottage has 13 ghosts. On Tuesday the Town Hall's list says 1,300.

<!-- figure: typo -->

## Lesson

- **Only one list of three is fetched**, because only one changed.
- **Monday's version is still there**, so anyone can see what changed and when.
- **The Town Hall's list is never edited.** Our correction is a note beside it, with a reason and a name. If the Town Hall fixes its list, the note no longer
  applies.
- **Only what the change can touch is worked out again:** one list, and the houses of one map area. The county next door is left alone.

## Query

In Python, what can be asked of the office's own tables today, after the [change](../quickstart.md#change). In GraphQL, the question an application will ask once the API is built.

<!-- tabs -->

```python
import duckdb

TABLES = "examples/acme/out/store/tables"
crowds = duckdb.sql(f"""
    SELECT HOUSE_NM, GHOST_CT
    FROM '{TABLES}/xx_town_hall/**/*.parquet' WHERE GHOST_CT::INT > 100
""")
for house, ghosts in crowds.fetchall():
    print(f"{house}: {ghosts} ghosts?")
```

```graphql
query GloomCottage {
  node(id: "2") {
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

```text title="Output"
GLOOM COTTAGE: 1300 ghosts?
```

## Try

The first two stages are built. The [quickstart](../quickstart.md#change) makes this very change.

Read more: [changes](../read.md#changes), [errata](../errata.md) and [ripple](../ripple.md).
