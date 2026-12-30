# Polyfill

> **Draft.** Designed, not built.

A polyfill finds a value that no list has, when somebody needs it. No office says how many ghosts the Old Mill has, but a scanned letter does. The same question, first without a budget and then with one:

```graphql "budget: 3"
{ house(id: 3) { name ghosts } }             # ghosts: null, not asked
{ house(id: 3, budget: 3) { name ghosts } }  # ghosts: 7, read in a letter of 1987
```

The value goes where the application already looks, and stays there for the next caller, who needs no budget. The name comes from web development, where a polyfill is code that supplies what a browser lacks, behind the same name.

<!-- figure: fill -->

## Evidence

The place with the smallest budget is tried first, and the first that answers is used. What is found never replaces what a publisher states: if a list
gives the number one day, the list's is shown and this one is kept.

## Provenance

Every value says how it was made, by whom, from what, and how certain it is. What a polyfill fills in is marked as read, or as AI. An application gets these as fields beside the value, and can [refuse what it does not
trust](api/read.md#provenance). Where there is no value, it gets the reason instead, such as “not asked” ([all seven](match.md#values)).

<!-- figure: provenance -->

Where two values disagree, the order of trust is fixed. The published [tables](data.md#lineage) use a broader word, the origin:

| Trust | How | Origin | Made by |
|---|---|---|---|
| 1 | corrected | `curated` | a named person |
| 2 | stated | `source` | the publisher, in a column of its own |
| 3 | formula, read | `derived` | a rule, from what a publisher stated or wrote |
| 4 | AI (`model`) | `inferred` | an AI model |

## Loading

A polyfill can also make a whole table out of documents. Here an AI model reads a visitors' book into rows. The query is the same each time. Its `budget` and two
keywords of [GraphQL](https://graphql.org) decide when the work is done. If the caller disconnects, the work still finishes, and the next caller gets
the result.

<!-- figure: book -->

| | Query | Work | Answer |
|---|---|---|---|
| **Lazy** | as it is | none | at once, with the gaps and what could fill them |
| **Sync** | with a `budget` | now | when all is done |
| **Async** | with a `budget`, and `@defer` or `@stream` | now | at once, and the rest as it is found |

## Budget

A **budget** is one number: how much a piece of work may use. Each polyfill works out its number before it starts, and the same work always gets the
same number.

| Polyfill | Works it out from | Budget here |
|---|---|---|
| read text that is already here | nothing | 0 |
| fetch a letter that has its text | requests | 1 |
| fetch a scanned letter, and read it (OCR) | requests and pages | 3 |
| ask an AI model about a page | tokens | 6 |

The numbers are made up. How they are worked out stays inside the polyfill, so when a service changes its prices, no rule or application has to change.
Gaps, rules and [grants](api/write.md#grants) all use the same number, so they can be compared. This is the rule below, before it starts:

<!-- figure: budget -->

## Rules

Work that uses almost nothing is done for every record. For the rest, a rule says which records get it:

```yml "budget: {most: 500, per: month}"
ghosts_of_known_houses:
  scope: >-
    SELECT id FROM house WHERE ghosts_missing IN ('not_asked', 'pending')
    ORDER BY len(sources) DESC LIMIT 25
  fields: [house.ghosts]
  mode: background
  budget: {most: 500, per: month}
```

The scope is a query, so it is always up to date: once a number is found, that house drops out and the next one comes in. The mode says when:

- `upfront`: before the build is published, for what every page needs;
- `background`: some runs later. Until then the gap says `pending`;
- `request`: when a query asks for it.

A source's own limits come first: a rule can ask for less than a publisher allows, and never for more.

## Limits

- **Only a rule can allow work.** A budget in a query does nothing for a field that no rule covers.
- **Repeats are one piece of work.** A thousand people who ask for the same gap share one answer.
- **Anything above 0 needs a [grant](api/write.md#grants)**, a signed token with a budget of its own.

## Documents

A document is a thing of its own, with a title, an author, a date and a licence. What is read from it is a statement like any other, with the page and the words quoted, and [matching](match.md) decides which house it is about. A file is read
once, however many places it is listed in, and a question is asked once: the recorded answer is used again (memoization). There is no queue to lose, because what is left to do is always worked out from what is already there.

<!-- figure: document -->

## Examples

<!-- figure: at_polyfill -->
