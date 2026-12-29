# Polyfill

> **Draft.** Designed, not built.

Some answers are in no list, only in a scanned letter. A **polyfill** finds the missing value when somebody needs it, and puts it where the
application already looks.

<!-- figure: fill -->

The name comes from web development: code that supplies what a browser lacks, behind the same name.

## Evidence

The cheapest place is tried first, and the first that answers is used:

<!-- figure: at_polyfill -->

What is found never replaces what a publisher states. If a list gives the number one day, the list's is shown and this one is kept.

## Provenance

Every value says how it was made, by whom, from what, and how sure that is. A polyfill is no exception: what it fills in is marked as read or as AI.

<!-- figure: provenance -->

An application gets these as fields beside the value, and can [refuse what it does not trust](api/read.md#provenance).

Where two values disagree, the order of trust is fixed: corrected, stated, formula or read, and AI last.

## Gaps

Where there is no value there is a reason instead, such as “not asked” ([all seven](match.md#values)).

## Loading

A polyfill can also make a whole table out of documents. Here an AI model reads a visitors' book into rows. The query is the same each time, and two words of
[GraphQL](https://graphql.org) say when the work is done:

<!-- figure: book -->

| | Query | Work | Answer |
|---|---|---|---|
| **Lazy** | as it is | none | at once, with the gaps and what could fill them |
| **Sync** | with a `budget` | now | when all is done |
| **Async** | with a `budget`, and `@defer` or `@stream` | now | at once, and the rest as it is found |

If the caller hangs up, the work goes on, and the next one to ask finds it done.

## Budget

A **budget** is one number: how much a piece of work may use. Each polyfill works out its own before it starts, and the same work always has the same
number.

| Polyfill | Works it out from | Budget here |
|---|---|---|
| read text we already hold | nothing used | 0 |
| fetch a letter that has its text | requests | 1 |
| fetch a scanned letter, and read it (OCR) | requests and pages | 3 |
| ask an AI model about a page | tokens | 6 |

The figures are made up. What is behind them stays inside the polyfill, so a service underneath can change its prices and no rule or application has to. A
gap has a budget, a rule has one, and so does a [grant](api/write.md#grants), so they can be compared:

<!-- figure: budget -->

## Rules

What costs next to nothing is done for every record. For the rest, a rule says which records get the work:

```yml
ghosts_of_known_houses:
  scope: >-
    SELECT id FROM house WHERE ghosts_missing IN ('not_asked', 'pending')
    ORDER BY len(sources) DESC LIMIT 25
  fields: [house.ghosts]
  mode: background
  budget: {most: 500, per: month}
```

The scope is a query, so it moves by itself: when a number is found, that house leaves it and the next one enters. The mode says when:

- `upfront`: before the build is published, for what every page needs;
- `background`: some runs later. Until then the gap says `pending`;
- `request`: when a query asks for it.

A source's own limits come first: a rule can ask for less than a publisher allows, and never for more.

## Limits

- **Only a rule can allow work.** A budget in a query does nothing for a field that no rule covers.
- **Repeats are one piece of work.** A thousand people who ask for the same gap share one answer.
- **Anything above 0 needs a [grant](api/write.md#grants)**, a signed token with a budget of its own.

## Documents

<!-- figure: document -->

- A document is a thing of its own, with a title, an author, a date and a licence. What is read from it is a statement like any other, with
  the page and the words quoted.
- [Matching](match.md) decides which house the letter is about.
- A file is read once, however many places it is listed in.

## Repeats

A question is asked once, and the recorded answer is used from then on (memoization). There is no queue to lose: what is left to do is always worked
out again from what is there.
