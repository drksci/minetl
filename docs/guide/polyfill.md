# Polyfill

> **Draft.** Rules and requests are designed, not built. The text of 1,289 reports of one publisher is already published; values are not yet
> taken from it.

Mine data has holes. Of the 142,061 sites published today, 13,125 have a depth, and most of those were read out of one publisher's free
text. Others may be in scanned reports. A **polyfill** gives a gap its value: from the next best evidence, for the records that are worth it, inside a budget.

The word comes from web development, where a polyfill supplies a feature that a browser lacks, behind the same name. Here an
application asks any mine for `depth_m`, and gets a value or the reason there is none. Whether a register stated it or a report was read for
it is recorded beside the value.
Data teams call this enrichment.

## Gaps

A gap says why it is one: not asked for, pending, failed, not valid, or cannot be filled ([all seven](match.md#values)). A value
says how it came to be, so the reader decides how strong the evidence must be. This works on the tables published today:

```sql
SELECT name, depth_m, depth_m__origin, depth_m__source_id
FROM 'hf://datasets/drksci/minetl-facets/facets/site/all/*.parquet'
WHERE depth_m IS NOT NULL
  AND depth_m__origin = 'source';  -- only what a publisher stated
```

The origin is `source` where a publisher stated it, `curated` where a person corrected it, `derived` where a rule worked it out from
what was stated, and `inferred` where a model read or judged it.

## Evidence

Coolum Reef is a gold mine in Queensland. The state's register says that it is 400 m long, and gives no depth. A report does. This is how the
gap would be filled, with the cheapest evidence tried first. Each step has a [budget](#budget): how much work it may use.

<!-- figure: polyfill -->

It stops at the first step that answers. What is found never replaces what a publisher states: that comes first in the
[order of values](match.md#values), so when a register does add a depth, the register's is shown and the other is kept.

## Rules

What costs only a little computer time is done for every record. Reading scanned plans or asking a model is too dear for that, so a
rule says which records get such work. It has four parts:

```yml
depth_of_known_mines:
  scope: >-
    SELECT id FROM site WHERE depth_m_missing IN ('not_asked', 'pending')
    ORDER BY len(sources) DESC LIMIT 25
  fields: [site.depth_m]
  mode: background
  budget: {most: 500, per: month}
```

The scope is a query, so it moves by itself: when a depth is found, or cannot be, that mine leaves it and the next one enters. The mode says when:

- `upfront`: before the build is published, for what every page needs;
- `background`: some runs later, for a long tail. Until then the gap says `pending`;
- `request`: after someone has asked, for what few will want.

Every run works out what the rules want, takes away what is there, and does the difference within the limits. A source's own limits
come first: a rule can ask for less than a publisher allows, and never for more.

## Requests

Writing and reading meet only in the published files.

<!-- figure: path -->

Someone opens the page of a site that no `background` rule covers. The page answers at once, with the reason for the gap. If a rule of
mode `request` covers the field, that read also leaves a request for the next run.

```mermaid
sequenceDiagram
    participant P as Reader
    participant A as Application
    participant L as Repository
    participant R as Run
    P->>A: open the site
    A->>L: read its row
    L-->>A: empty: not_asked
    A-->>P: "not known yet"
    A->>R: a request, where a rule allows one
    Note over L,R: next run: the rule accepts it,<br/>and there is budget left
    R->>L: value, or why not
```

Three limits keep this safe on a public website:

- **Only a rule can allow it.** A read of a field that no such rule covers leaves nothing.
- **Repeats are one request.** A thousand people who open the same page ask for one piece of work.
- **A reader without an account never draws on a budget.** Their request can start only work whose budget is 0. The rest needs a
  [grant](api/write.md#grants): a signed token with a budget of its own.

## Documents

A report, a plan or a map is handled in the same way, in three parts.

<!-- figure: document -->

A file that has been fetched stays in the source layer, known by its SHA-256; one that has not is an address. The unify layer holds the document as a thing of its own, with its
title, author, date and licence, and the pieces cut from it: a page, a passage, a table, a figure. What is read from a piece is
a statement like any other, with the page, the box on it and the words quoted.

- A document says things about the things it names. Those are records too, found by reading instead of by a column, and
  [matching](match.md) decides which site or working each one is.
- A file is read once, however many reports hold it, and the cheapest reader goes first: the publisher's own text, then
  the text inside a PDF, then OCR for the pages that need it.
- Reading costs time or money, so [rules](#rules) choose what is read. Report files stay with their publisher and are
  fetched where a rule selects them.
- Search works over the passages: by place first, then by words.

## Budget

A **budget** is one number: how much a piece of work may use. Each polyfill works out its own, from whatever it uses up. Nothing outside the
polyfill sees those parts, so a service underneath can change its prices, or be replaced, and no rule or application has to. For
example, for one file:

| Polyfill | Works it out from | Budget |
|---|---|---|
| text already held | nothing used | 0 |
| fetch the report and read its text | requests to the publisher | 1 |
| OCR of a scan | pages | 3 |
| a model reads the unclear pages | tokens | 6 |

For a model, what goes in can be [counted beforehand](https://platform.claude.com/docs/en/build-with-claude/token-counting), text and page
images alike, to within a small margin. How much it will answer cannot, so the most it is allowed to answer is counted instead. A file that has not been fetched yet counts as the
largest that the polyfill accepts.

A budget is worked out before the work starts, and from the same inputs it is always the same number. So a rule's budget is a sum:

<!-- figure: budget -->

A rule has a budget, a [grant](api/write.md#grants) has one, and a gap has one. They are the same number, so they can be compared. If the
work needed more than was left, the run would take what fits, in the order of the rule, and leave the rest `pending`. A step that turns out not
to be needed is given back.

## Repeats

A question is asked once, and the recorded answer is used from then on (memoisation). A model might answer differently the second time, so
it is not asked a second time. So one mine in three registers is one question, one report
in two portals is read once, and a run that was killed is made good by the next. There is no queue to lose: what is left to do is always
worked out again from what is there.
