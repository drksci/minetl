# Ripple

> **Draft.** A first version is published. This is the design that replaces it, and it is being built. What works today is under [State](#state).

Ripple is what an update sets off. When something changes, only what was made from it is made again, in the right order, and published all at once. Here the Town Hall corrects one number:

<!-- figure: change -->

## Reach

How far a change travels depends on what it is. It also stops at the edge of a map area, which is a country, or a cell of the [H3](https://h3geo.org)
grid in one, so a change in Acme does not redo the county next door. Here are four things that can happen to one list:

<!-- figure: ripple -->

| A change to | Is done again |
|---|---|
| a value, such as a number of ghosts | that list's statements, and the houses in the same map areas |
| a name, a position or a key | also the matching in those areas |
| what a column means | the statements of the lists that use the mapping, then as above |
| the rule that picks a value | the houses of every area that have the property |
| an erratum | the statements of the list it corrects, then as above |

## Order

Each step names what it reads. The order follows from that (a dependency graph), so nobody writes a schedule. There is no circle in it: what a [polyfill](polyfill.md) finds for a house becomes a statement like any other, and goes
the same way as a new row.

```mermaid
flowchart LR
    bytes[Bytes] --> table[Table]
    table --> say[Statements]
    map[Mapping] --> say
    err[Errata] --> say
    fill[Polyfill] --> say
    say --> house[Houses]
    house --> out[Published]
```

## Memoization

A step is remembered by a hash of everything it reads and of its own version. If the hash is the one of last time, the step does not run, and neither
does anything after it. So a change also **stops** early: an office that only reorders its list makes a new table, the same statements, and nothing
above them.

## Atomicity

Everything a run changed goes live in **one commit**. A reader sees the old tables or the new ones, never a mix. If one table fails, its last good
statements stay in use and the run says so.

## Rollback

A change of meaning is tested again whenever the data under it changes. One that no longer passes is taken back, and whatever was built on it is
tested too. The tables are made again from the source data without it, and the reason stays in a public list of changes.

## State

- **Source layer:** built. Only changed answers are stored, and only changed tables are made again and sent.
- **Statements:** built, one source at a time.
- **The joined table:** coarser. Any changed statement makes all of it again. Division by map area is designed.

## Examples

<!-- figure: at_ripple -->
