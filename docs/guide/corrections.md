# Corrections

A publisher's record is sometimes wrong: a depth in feet entered as metres, a point in the sea. minetl never changes the
publisher's data (D176). It keeps a public list of what it believes is wrong, with the reason and the evidence.

```mermaid
flowchart TB
    person["A person finds a wrong record"] --> draft["<b>errata draft</b><br/>fills in a row"]
    draft --> check["<b>errata --file</b><br/>checks the list"]
    check --> commit["Commit to errata/errata.csv<br/>on Hugging Face"]
    commit --> run["The next run<br/>reads and reports it"]
    run -.->|not built yet| apply["Applied to a copy, where<br/>the shared tables are made"]
```

No release is needed: the list is data, read as a source like any other.

Each row names one record and holds the publisher's value at the time. If the publisher has changed that value since, the
correction is out of date and is not used.

| Operation | Says |
|---|---|
| `replace` | use this value instead |
| `clear` | this value is wrong, and the right one is not known |
| `exclude` | leave this record out |
| `link`, `unlink` | these records are, or are not, the same site |
| `note` | worth knowing; changes nothing |

- The list is taken whole or not at all. One bad row, and the last good list stays in use.
- When two corrections disagree about one value, neither is used until a person settles it.

**Today** corrections are checked and reported. Applying them is part of the intermediate layer, which is being designed. The
steps, with commands, are in the [rebuild's README](../minetl/rebuild/README.md#writing-an-erratum), and the reasons are in
[ADR 0010](../minetl/rebuild/adr/0010-errata.md).

## CLI

```sh
python -m minetl.runner errata draft <source> <table> <key_column> <key> <column> --reason "…" --author "…" > errata.csv
python -m minetl.runner errata --file errata.csv     # what would become of each correction
```

`draft` prints a header and one row, with the publisher's value of today filled in. Both only read.
