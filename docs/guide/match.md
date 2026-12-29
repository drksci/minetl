# Match

> **Draft.** A first version is published. This is the design that replaces it, and it is being built.

Match decides when two records describe the same thing. Fixed rules do it, so the answer is the same every time and can be checked. This is known as entity resolution, or conflation for things on a map.

<!-- figure: pair -->

## Today

The published table of 142,061 mine sites is joined by the first version, with four rules, used in this order. The table [`site_member`](data.md#unify) says for every record which rule it was, and how far away. On 29 December 2026:

| Rule | Records joined | Median distance |
|---|---:|---:|
| Two lists use the same number for it | 24,800 | |
| A publisher states that two of its records are one | 13,811 | |
| The names agree, within the distance set for that list, usually 1 km | 6,435 | 24 m |
| The points are almost the same, usually within 10 m, whatever the names | 4,736 | 4 m |

The last two are used only for lists that are compiled from others, and never join two sites that a register keeps apart. How often they are right has not been measured, so treat a join by name or by place as likely, not certain. [One mine on five lists](examples/mine.md) shows them at work. The rest of this page is the design that replaces them.

## Evidence

The strongest evidence is used first:

1. **a person's correction**, which decides;
2. **a shared number**, when two lists use one numbering;
3. **a stated link**, when a column names the other record;
4. **place and name**, when they are near enough and their names agree;
5. **place alone**, when they are almost on the same spot;
6. **a mention**, when a document names the thing.

How close is close enough is a setting for each kind of thing. Names are compared without the words that say what kind of place it is, such as "house"
or "haunted". Two records of one list are never joined by place and name, because the office that wrote them knows that they are two. Each join is
kept with its method and its evidence, and so is one that was considered and not made, with the reason.

## Identity

- **A house's id is the id of its first record**, from the list that joined the catalogue earliest. So a new source does not rename the houses that are
  there.
- **An id can end** in three cases: new evidence shows that two houses are one, and the later id gives way; the publisher withdraws the record; or a row
  changes in a table that has [no key](unify/read.md#keys).
- **A link still works.** `member` says which house each record belongs to today.

## Values

When two offices give two numbers, a fixed order decides which one is shown. The others are kept (data fusion).

<!-- figure: choice -->

Within one step, the property's own rule decides, such as the largest height or the earliest year. After that it is the higher confidence, then the newer
source. Numbers that are nearly the same count as one.

A property with no value says why:

| Reason | Means |
|---|---|
| `unknown` | the publisher says that it is not known |
| `not_applicable` | the property does not apply to this record |
| `not_asked` | it could be filled, and nobody has asked yet |
| `pending` | it was asked for, and is not done yet |
| `error` | it was asked for, and failed |
| `invalid` | it was stated and failed a check; the statement is kept |
| `not_fillable` | nothing we have could give it |

## Proof

Every build has to pass the same checks before it is published:

- **Facts that must stay true**, written by a person, such as "this row of this list says a house 9.1 m high".
- **Pairs that people have checked**, of records that are and are not the same thing.
- **Nothing left over:** each term is in its vocabulary, each link has both ends, and each statement has its record.

How often the matching is right will be measured on those pairs, and published with each build.

## Examples

<!-- figure: at_match -->
