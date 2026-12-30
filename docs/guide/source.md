# Source

The source layer copies public data from the offices that publish it, and changes nothing. You write an entry for each source and run one command:

```sh
python -m minetl.runner run xx_town_hall
```

It leaves three things for each source, each made from the one before it:

```text title="The store"
raw/xx_town_hall/…-00000.parquet          the bytes, as they were served
snapshots/xx_town_hall/….json             what was fetched, when, and its SHA-256
tables/xx_town_hall/data/part-00000.parquet   the rows, in the office's own columns
```

Offices replace their records, and few keep the old ones. So the bytes are kept first and understood later: nothing here is corrected, renamed or joined. That is the work of the
[unify layer](unify.md).

| Page | Answers |
|---|---|
| [Pull](pull.md) | What is taken, when, and how much of it? |
| [Read](read.md) | How is a public server asked politely, and what if it answers badly? |
| [Write](write.md) | How is it stored, split into files, checked and made public? |
| [Store](store.md) | Where is it published, and could it be somewhere else? *Draft* |
| [Errata](errata.md) | What if an office's record is wrong? *Draft* |

What the tables look like is under [data](data.md#source). To add a source, see [extend](extend.md).

## Examples

<!-- figure: in_source -->
