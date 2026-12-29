# Typo

On Monday Gloom Cottage has 13 ghosts. On Tuesday the Town Hall's list says 1,300.

<!-- figure: typo -->

## Lesson

- **Only one list of three is fetched**, because only one changed.
- **Monday's version is still there**, so anyone can see what changed and when.
- **The Town Hall's list is never edited.** Our correction will be a note beside it, with a reason and a name. If the Town Hall fixes its list, the note is
  dropped automatically.
- **Only what the change can touch will be worked out again:** one list, and the houses of one map area. The county next door will be left alone.

## Query

The Python works today, on the office's own tables, after the [change](https://drksci.github.io/minetl/#change). The GraphQL is what an application will send once the API is built.

<!-- tabs -->

```python "GHOST_CT::INT > 100"
import duckdb

TABLES = "examples/acme/out/store/tables"
crowds = duckdb.sql(f"""
    SELECT HOUSE_NM, GHOST_CT
    FROM '{TABLES}/xx_town_hall/**/*.parquet' WHERE GHOST_CT::INT > 100
""")
for house, ghosts in crowds.fetchall():
    print(f"{house}: {ghosts} ghosts?")
```

```graphql "how by from said"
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

```text title="Output" "1300 ghosts?"
GLOOM COTTAGE: 1300 ghosts?
```

## Try

Pull, read, write and store are built, and so is drafting a correction. The [front page](https://drksci.github.io/minetl/#change) makes this very change. How it is noticed, corrected and passed on is explained in [changes](../read.md#changes), [errata](../errata.md) and
[ripple](../ripple.md).
