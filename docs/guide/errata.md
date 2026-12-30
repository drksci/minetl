# Errata

> **Draft.** Applying a correction is designed, not built. What works today is under [State](#state).

An erratum is a note that says an office's record is wrong, and what is right. The list itself is never changed. The Town Hall gives Gloom Cottage 1,300 ghosts, and one command writes the note:

```sh
python -m minetl.runner errata draft xx_town_hall data HOUSE_NO 2 GHOST_CT \
  --value 13 --reason "two zeros too many" --author "A. Clerk" > errata.csv
python -m minetl.runner errata --file errata.csv
```

```text title="Output" "records=1"
applied    f96661bfc5a6  records=1
applied 1
```

That was a trial: it says that the note fits one record. Once applying is built, the note is laid over a copy:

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

`errata draft` writes such a row, with the publisher's value of today, and `errata` says what would become of each. Both only read. A bad row is refused when it is added, with the reason. When two corrections disagree about one value, neither is used until a person settles it.

## State

Today all corrections are in one list, the source `xx_minetl_errata`. It is checked and reported, and changes no value yet.

## Examples

<!-- figure: at_errata -->
