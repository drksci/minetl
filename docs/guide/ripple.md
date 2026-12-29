# Ripple

> **Draft.** Designed. What works today is under [Today](#today).

What happens in the unified tables when something beneath them changes. The aim: do again only what the change touches, in the right
order, and publish it all at once.

## Example

Four things that can happen to one table of Queensland's register, 21,380 rows in 12 pages. Choose one:

<!-- figure: ripple -->

## Order

Each step names what it reads. The order follows from that (a dependency graph), so nobody writes a schedule:

```mermaid
flowchart LR
    bytes[Bytes] --> table[Source table]
    table --> say[Statements]
    map[Mapping] --> say
    err[Errata] --> say
    say --> pairs[Pairs]
    pairs --> member[Sites]
    say --> choose[Values]
    member --> choose
    rule[Rules] --> fill[Polyfill]
    choose --> fill
    fill -.->|next run| say
```

There is no circle inside a run. A value found by a [polyfill](polyfill.md) becomes a statement like any other, and the next run takes it
from there.

## Memoization

A step is remembered by a hash of everything it reads and of its own version (memoisation). If the hash is the one of last time, the step
does not run, and neither does anything after it. So a change also **stops** early: a publisher who only reorders a page makes a new source table,
and if its statements come out the same, nothing above is touched.

## Scope

How far a change travels depends on what it is:

| A change to | Is done again |
|---|---|
| a value, such as a depth | that table's statements, and the sites of the map areas its records are in |
| a name, a position or a key | also the matching in those areas, and every area where a site gained or lost a record |
| what a column means | the statements of the tables that use the mapping, then as above |
| the rule that picks a value | the sites of every area that have the property |
| the name of a property | every table that holds it |
| an erratum | the statements of the table it corrects, then as above |
| the version of a program step | whatever that step made |

A map area is a country, or a cell of the [H3](https://h3geo.org) grid in one. It is what keeps a change in Queensland from redoing
Sweden.

## Dependents

A value worked out from others names them, so it is worked out again when they change. For a sum or a ratio that is free. For one that a
model worked out, it is not: its [budget](polyfill.md#budget) is added up first, and it waits if that is more than is left. Until then the
old value stays, and says which version made it.

## Atomicity

Everything a run changed goes live in **one commit**. A reader sees the old tables or the new ones, and never a new depth beside an old site.
If one table fails, its last good statements stay in use and the run says so.

## Rollback

A change of meaning is tested again whenever the data under it changes. One that no longer passes is taken back, and whatever was
built on it is tested too. Nothing has to be reversed by hand: the tables are made again from the source data without that change.
The reason stays in a public list of changes.

## Today

- **Source layer:** built. Only changed responses are stored, and only changed tables are made again and sent.
- **Statements:** built, one source at a time.
- **Sites:** coarser. Any changed statement makes all the site tables again, because they are one step. Division by map area is designed.
- **Undo, and the budget of a ripple:** designed.
