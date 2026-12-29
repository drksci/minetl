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

## Gaps

An application gets a value, or the reason there is none ([all seven](match.md#values)). A value says how it came to be. This is its **origin**:

| Origin | Means |
|---|---|
| `source` | a publisher stated it |
| `curated` | a person corrected it |
| `derived` | a rule worked it out |
| `inferred` | an AI model read or judged it |

## Budget

A **budget** is one number: how much a piece of work may use. Each polyfill works out its own before it starts, and the same work always has the same
number.

| Polyfill | Works it out from | Budget here |
|---|---|---|
| read text we already hold | nothing used | 0 |
| fetch a letter and read its text | requests | 1 |
| read a scanned letter (OCR) | pages | 3 |
| ask an AI model | tokens | 6 |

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
- `request`: after someone has asked.

A source's own limits come first: a rule can ask for less than a publisher allows, and never for more.

## Requests

A read never waits for work. Where a rule of mode `request` covers the gap, the read leaves a request, and the next run takes it.

- **Only a rule can allow it.** A read of a field that no such rule covers leaves nothing.
- **Repeats are one request.** A thousand people who open the same page ask for one piece of work.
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
