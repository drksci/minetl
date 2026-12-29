# Errata

A publisher's record is sometimes wrong: a depth in feet entered as metres, a point that falls in the sea. minetl never changes the
publisher's data. It keeps a public list of what it believes is wrong, with the reason and the evidence. Such a note is called an
**erratum**.

<!-- figure: erratum -->

Keeping corrections apart from the data means the publisher's record stays checkable, every correction has an author and a reason,
and a correction that turns out to be wrong can be removed without the source tables ever having changed. No release is needed either: the list is
data, read as a source like any other.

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

- The list is taken whole or not at all. One bad row, and the last good list stays in use.
- When two corrections disagree about one value, neither is used until a person settles it.

## State

Corrections are checked and reported today. Applying them is part of the [unify layer](match.md#values), where a person's correction
comes first in the order that chooses a value.

> **Draft.** Applying a correction to the unified tables is designed, not built.

## CLI

```sh
python -m minetl.runner errata draft <source> <table> <key_column> <key> <column> --reason "…" --author "…" > errata.csv
python -m minetl.runner errata --file errata.csv     # what would become of each correction
```

`draft` prints a header and one row, with the publisher's value of today filled in. Both commands only read.
