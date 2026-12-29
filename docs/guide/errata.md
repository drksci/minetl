# Errata

> **Draft.** Applying a correction is designed, not built. What works today is under [State](#state).

Sometimes an office's list is wrong. minetl never changes the list. It keeps a note beside it that says what is wrong and why, called an
**erratum**.

<!-- figure: correction -->

## Shadows

Every source can have a **shadow**: a second source, named after the first with `_errata` at the end, that holds only corrections to it. It is
an ordinary source, so there is nothing new to learn or run:

- **It is kept like any other**, with a table, a history and a card.
- **It is created automatically**, with the first correction.
- **It touches little.** A new correction makes only its parent's statements again, and what [follows](ripple.md) from them.
- **It is laid over a copy** of the parent's table, when the unify layer [maps](map.md) it.

## Rows

Each row names one record and holds the publisher's value at the time. If the publisher has changed that value since, the correction is out of
date and is not used.

| Operation | Says |
|---|---|
| `replace` | use this value instead |
| `clear` | this value is wrong, and the right one is not known |
| `exclude` | leave this record out |
| `link`, `unlink` | these records are, or are not, the same thing |
| `note` | worth knowing; changes nothing |

A bad row is refused when it is added, with the reason. When two corrections disagree about one value, neither is used until a person settles it.

## CLI

One command drafts a correction, and one says what would become of each. Both only read.

```sh
# a header and one row, with the publisher's value of today
python -m minetl.runner errata draft <source> <table> <key_column> <key> <column> \
  --value 13 --reason "two zeros too many" --author "…" > errata.csv
# what would become of each correction
python -m minetl.runner errata --file errata.csv
```

## State

Today all corrections are in one list, the source `xx_minetl_errata`. It is checked and reported, and changes no value yet.

## Examples

<!-- figure: at_errata -->
