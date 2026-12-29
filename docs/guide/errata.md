# Errata

> **Draft.** Shadows, adding to one by a command, and applying corrections to the unified tables are designed, not built. What works today is
> under [State](#state).

A publisher's record is sometimes wrong. Queensland's register gives the size of a mine called Albion as `115M LONG X 15M WIDE X 2015M DEEP`. That would
be nearly twice as deep as any other site in the table, so it looks like a slip of the pen. minetl never changes the
publisher's data. It says beside it what it believes is wrong, with the reason and the evidence. Such a note is called an **erratum**.

## Place

Every source can have a **shadow**: a second source, named after the first with `_errata` at the end, that holds only corrections to it.

<!-- figure: errata -->

A shadow is an ordinary source, so nothing new has to be learned or run:

- **It is kept like any other.** It has snapshots, a table, a history and a dataset card. The publisher's own tables never change.
- **It appears by itself.** The first correction makes it. It takes its country and place in the catalogue from its parent.
- **It touches little.** A new correction makes only its parent's statements again, and what [follows](ripple.md) from them.
- **It is laid over a copy** of the parent's table, when the unify layer [maps](map.md) it.

A correction that links records of two sources is kept in the shadow of the first.

## Rows

Each row names one record and holds the publisher's value at the time. If the publisher has changed that value since, the correction
is out of date and is not used.

| Operation | Says |
|---|---|
| `replace` | use this value instead |
| `clear` | this value is wrong, and the right one is not known |
| `exclude` | leave this record out |
| `link`, `unlink` | these records are, or are not, the same site, part of one another, or a report and its site |
| `note` | worth knowing; changes nothing |

- A bad row is refused when it is added, with the reason.
- When two corrections disagree about one value, neither is used until a person settles it.

## CLI

```sh
# a header and one row, with the publisher's value of today
python -m minetl.runner errata draft <source> <table> <key_column> <key> <column> \
  --value 120.4 --reason "…" --author "…" > errata.csv
# what would become of each correction
python -m minetl.runner errata --file errata.csv
```

Both commands only read.

## State

Today all corrections are in one list, the source `xx_minetl_errata`. It is checked and reported, and changes no value yet.
