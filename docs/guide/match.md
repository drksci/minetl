# Match

> **Draft.** Designed, being built. A first version is published, and joins records by position and name.

When are two records the same thing? Rules decide, so the answer is the same every time and can be checked. The field calls this entity
resolution, or conflation for things on a map.

<!-- figure: at_match -->

## Evidence

The strongest evidence is used first:

1. **a person's correction**, which decides;
2. **a shared number**, when two lists use one numbering;
3. **a stated link**, when a column names the other record;
4. **place and name**, when they are near enough and their names agree;
5. **place alone**, when they are almost on the same spot;
6. **a mention**, when a document names the thing.

How near is near enough is a setting for each kind of thing.

- Each join is kept with its method and its evidence. One that was considered and not made is kept too, with the reason.
- Two records of one list are never joined by place and name: the office that wrote them knows that they are two.
- Names are compared without the words that say what kind of place it is, such as "house" or "haunted".

## Identity

- **A house's id is the id of its first record**, from the list that joined the catalogue earliest. Adding a source ends no id.
- An id ends when two things are truly joined, when the publisher withdraws the record, or when a row changes in a table that has
  [no key](unify/read.md#keys).
- `member` says which thing each record belongs to today, so a link to any record still finds it.

## Values

Two offices say two numbers. One order decides which is shown, and the others are kept (data fusion).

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

How often the matching is right is measured on those pairs, and published with each build.
