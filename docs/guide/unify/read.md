# Read

> **Draft.** Designed, being built. The first version, published today, reads each source with code written for it.

The unify layer never asks a publisher for anything. It reads the source layer's tables, and before it interprets a column it looks at
what is in it.

## Inputs

| It reads | For |
|---|---|
| source tables | the facts, in the publisher's own columns |
| what the publisher says of a column | its description, unit and list of codes, where the service gives them |
| the coordinate system of each table | putting every position on one map |
| mappings and errata | what is already known, and what is known to be wrong |
| open standards | words to compare with |

## Profile

A **profile** is a short description of one column, made by counting. This is a real one, of the column that held Mary Kathleen's depth:

| | `work_extent`, in Queensland's register |
|---|---|
| Type | text |
| Example | `300M LONG X 300M WIDE X 230M DEEP` |
| Description from the publisher | none |
| Reads as | a length, a width and a depth in one sentence |

A model is shown the profile and not the table. That keeps the question small, makes it repeatable, and means the question is asked again only
when the column itself has changed.

## Keys

To say "this row changed", a row needs something that names it. A publisher's own key is used when it is filled and unique. A table without one
is marked keyless: its rows are named by a hash of their content, so a corrected row counts as a new one.

## Unchanged

A table whose content hash is the one of last time is not read at all. What happens when it differs is on
[Cascade](../cascade.md).
