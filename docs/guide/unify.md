# Unify

> **A proposal for review. Nothing on this page is built.** It describes how the unify layer is meant to work, so that
> it can be corrected before any code is written. The design behind it, with every earlier request it answers, is in
> the change [`unify-layer`](../../openspec/changes/unify-layer/design.md). What is published today is in the
> [schema](schema.md#unify).

The unify layer turns each publisher's tables into one vocabulary and one record a site. Everything it knows is a row
that says one thing, who says it and how sure they are. The tables people read are chosen from those rows by rules that
are written down once.

```mermaid
flowchart LR
    tables["<b>Source tables</b><br/>each publisher's own"] --> mapping["<b>Mapping</b><br/>what a column means"]
    mapping --> statement["<b>Statements</b><br/>what each record says"]
    statement --> link["<b>Links</b><br/>which records are one"]
    link --> site["<b>Site</b><br/>one row, best values"]
```

| Step | Answers | Kept as |
|---|---|---|
| [Mapping](#mapping) | what does this column, or this code, mean? | `mapping` |
| Statements | what does this record say? | `statement` |
| [Links](#matching) | are these two records the same thing, or related? | `link` |
| [Choice](#values) | which value is shown, and why? | `site` and the other kinds, `cell` |

The same three things hold at every step. An answer can come from the publisher, a person, a rule or a model, and says
which. Answers that disagree are all kept. One stated rule picks the one that is used.

## Example

A made-up mine, Lady Jane, is recorded by two made-up publishers.

| Publisher | Their row |
|---|---|
| Example Geological Survey | `OCC_ID 4417`, `OCC_NAME LADY JANE`, `STATUS ABANDONED MINE`, `DEPTH_FT 120`, a point |
| Example Mines Register | `mine_no M-0093`, `title Lady Jane Gold Mine`, `state closed`, `max_depth_m 45`, a point 40 m away |

**1. Mapping.** Each column gets a meaning. `DEPTH_FT` means the property `depth_m`, given in feet. `STATUS` means
`status`, and its code `ABANDONED MINE` means the term `ABANDONED`.

**2. Statements.** Each record now says things in the shared words.

| Record | Property | Value | As the publisher wrote it |
|---|---|---|---|
| survey 4417 | `name` | Lady Jane | LADY JANE |
| survey 4417 | `status` | `ABANDONED` | ABANDONED MINE |
| survey 4417 | `depth_m` | 36.6 | 120, in feet |
| register M-0093 | `name` | Lady Jane Gold Mine | Lady Jane Gold Mine |
| register M-0093 | `status` | `CLOSED` | closed |
| register M-0093 | `depth_m` | 45 | 45 |

**3. Links.** The two records share no number. They are 40 m apart, and their names are the same once the words every
mine has ("gold mine") are left out. That makes one link: *same site*, by place and name, confidence 0.9.

**4. Choice.** One site, with the id of its first record.

| Property | Shown | Why | Also said |
|---|---|---|---|
| `name` | Lady Jane | first in the [order](#values) | Lady Jane Gold Mine |
| `status` | `ABANDONED` | first in the order | `CLOSED` |
| `depth_m` | 45 | `depth_m` takes the largest | 36.6 |
| `year_opened` | | a gap: no source says, and no rule asks for it | |

Every value leads back: from the site to its statement, to the mapping row that made it, to the publisher's record and
column.

## Kinds

The layer is about seven kinds of thing. Everything else is a value, or a consumer's business.

```mermaid
erDiagram
    SITE ||--o{ WORKING : has
    SITE ||--o{ EVENT : saw
    DOCUMENT }o--o{ SITE : about
    SITE }o--o{ PLACE : within
    SITE }o--o{ TENURE : under
    PARTY }o--o{ TENURE : holds
```

| Kind | Is | For example |
|---|---|---|
| `site` | a mine, a prospect or a mineral occurrence | Lady Jane |
| `working` | one physical feature of mining | a shaft, an adit, a pit, a dump |
| `document` | something written or drawn about them, with its files | a report, a plan, a map |
| `place` | a named area or point that is not a mine | a town, a mining field, a map sheet |
| `party` | a person or body with a role | an operator, an author |
| `tenure` | a title to mine or explore | a mining lease |
| `event` | something dated that happened or was measured | a year's production, a resource estimate |

A commodity, a status or a type is not a thing. It is a **term** of a vocabulary. A file is not a thing either: it is
bytes, known by their SHA-256.

Not covered: geology beyond a term, rasters and imagery (they stay in the source layer and are pointed to), a
judgement about access or safety, and what a page or a map looks like.

## Vocabulary

One file says which kinds, properties and terms exist. It is written in [LinkML](https://linkml.io), an open way to
describe a schema in YAML. The columns, types, checks, cards and the schema page are generated from it, so there is
no second list to fall out of step.

```yml
depth_m:
  description: The greatest depth of the workings below the surface
  range: decimal
  unit: {ucum_code: m}
  minimum_value: 0
  maximum_value: 4000
  exact_mappings: [erml:EarthResourceDimension.depth]
  annotations: {choose: largest}
```

| Held | How |
|---|---|
| a unit | a [UCUM](https://ucum.org) code; values are converted on the way in, and the publisher's own number is kept |
| a list of terms | an enumeration, each term with labels in the languages we meet |
| the same idea elsewhere | a link to the term of INSPIRE, EarthResourceML or the CGI vocabularies |
| which value wins | `choose`, on the property |

A change to the vocabulary changes no stored data by hand. The tables are built again from the stored originals, and
the commit is the version. The vocabulary of a commit is published with it, as tables and as the file.

## Mapping

A mapping is a list of rows. Each says that one column of one table means one property, and anything needed to read
it: its unit, the text that means "nothing", a condition. A second kind of row says that one code means one term.

```yml
xx_egs_occurrences:
  data:
    is: site
    key: OCC_ID
    columns:
      OCC_NAME: name
      STATUS: status
      DEPTH_FT: {is: depth_m, unit: "[ft_i]"}
      LENGTH_OR_DEPTH: {is: depth_m, when: "KIND = 'SHAFT'"}
      OBJECTID: {aside: the server's own row number}
```

- Every column of every table has a row: a meaning, set aside with a reason, or **not understood**. Nothing is dropped
  in silence, and a card shows the count of each.
- Each row becomes one query that the database runs. A statement names the row that made it.
- Codes are mapped in [SSSOM](https://mapping-commons.github.io/sssom/) tables, as today. The mapping of columns is
  published in the same form.

## Adaptation

Mappings and vocabulary are meant to grow by themselves. A new source, a new column or a word nobody has mapped is a
gap like any other gap, and the same loop closes it.

```mermaid
flowchart LR
    notice["<b>Notice</b><br/>a column or word<br/>with no meaning"] --> propose["<b>Propose</b><br/>rules, then a model"]
    propose --> trial["<b>Trial</b><br/>build it aside,<br/>run the checks"]
    trial -->|passes| apply["<b>Apply</b><br/>a row like any other"]
    trial -->|fails| listed["<b>Listed</b><br/>not understood"]
    apply -->|a later check fails| listed
```

| Step | What happens |
|---|---|
| Notice | every run counts the columns and words with no meaning. There is no queue |
| Propose | rules first: the publisher's own description, a standard schema, the same column elsewhere, the values themselves. Then an AI model, which is shown the column's description and a sample and names a property, with its reason |
| Trial | the proposal is built to one side. It passes when types, units and ranges fit, the examples kept as tests still pass, no site id moves, no shown value changes, and a second, separate look agrees |
| Apply | the row is used from the next run. It is marked `inferred`, and names the model and the recorded answer it rests on |

- A model may **add**: a meaning for a column, a term, another label for a term. It never changes or removes what is there.
- A model's answer is stored once, with what was asked. A rebuild reads the stored answer and asks nothing, so nothing
  is paid twice and the result can be repeated.
- With no model at hand, everything already learned still works, and new columns wait as *not understood*.
- A wrong row is put right by a [correction](corrections.md) that names the column. The correction becomes a test, and
  an example for later proposals.

A person is asked in three cases only: money beyond the limit, a change to what an existing term or property means, and
a term that would say something about access or safety.

Tried on what exists: a rule that only compares column names proposed a meaning for 168 of 358 mapped columns and was
right for 98. That is why names alone are never applied, and why every proposal has to pass the trial.

## Matching

Records are joined into one site by rules that give the same answer every time and can be read row by row.

| In this order | Joins two records when | Confidence |
|---|---|---|
| a correction | a person says they are, or are not, the same | decides |
| one key | two tables of a publisher use the same numbering | 1.0 |
| a stated link | a publisher's column names the other record | as mapped |
| place and name | they are within a set distance and their names agree | lower, and measured |

- Each join is a row of `link`, with its method, confidence and evidence. A join that was considered and not used is
  kept too, with the reason.
- Two records that one publisher lists apart are never joined by place and name.
- Names are compared in their own script. The words every mine has are a list for each language, not code.
- **A site's id is the id of one of its records.** `member` says which site each record belongs to today. So a link to
  any record still finds its site after a merge or a split, with no table of old ids.

How good the matching is gets measured on pairs that people have checked, and is published with each build.

## Values

A site row shows one value for each property. Which one is decided by one order, the same for every kind:

1. a person's correction;
2. what a publisher states, then what a rule reads from a publisher's text, then what a model infers;
3. the property's own rule, where it has one: the largest depth, the earliest year, or every value for a list;
4. the higher confidence, then the newer source.

`cell` holds, for each shown value, the statement it came from, how many sources spoke and how many values they gave.
A property with no value says why:

| Reason | Means |
|---|---|
| `unknown` | the publisher says that it is not known |
| `not_asked` | it could be filled, and no rule asks for it |
| `pending`, `error` | a rule asks for it: not done yet, or it failed |
| `invalid` | it was stated and failed a check; the statement is kept |
| `not_fillable` | nothing we have could give it |

## Documents

A report, a plan or a map is handled in the same way, in three parts.

```mermaid
flowchart LR
    record["<b>Record</b><br/>title, author, date"] --> document["<b>Document</b><br/>a thing, like a site"]
    bytes["<b>Files</b><br/>bytes, by SHA-256"] --> piece["<b>Pieces</b><br/>pages, text, figures"]
    piece --> statement["<b>Statements</b><br/>with page and box"]
    document --> piece
```

| Part | Layer | What it is |
|---|---|---|
| the bytes, and the publisher's record of them | source | stored once by SHA-256, or only pointed to; the record is a table like any other |
| the document | unify | a thing of kind `document`, mapped from that record: title, author, date, type, licence |
| pieces | unify | what is cut out of a file: a page, a passage of text, a table, a figure. Each names its file, page and box |
| what is read out | unify | statements. "Shaft, 45 m deep" on page 12 is a statement like any other, with the page, the box and the words quoted |

- A document says things about the things it names. Those are records too, found by reading instead of by a column, and
  [matching](#matching) decides which site or working each one is.
- A file is read once, however many reports hold it, and the cheapest reader goes first: the publisher's own text, then
  the text inside a PDF, then OCR for the pages that need it.
- Reading costs time or money, so [rules](#rules) choose what is read.
- Search works over the passages: by place first, then by words. Search by meaning needs vectors, which are one more
  piece that a rule can ask for.

## Rules

A rule says which records get work that is too dear for all of them. This is the [record level of the policies](policies.md#rules).

```yml
deep_site_reports:
  scope: "site_id IN (SELECT id FROM site ORDER BY depth_m DESC LIMIT 25)"
  fields: [document.text, working.depth_m]
  mode: background
  limit: {usd: 5, by: month}
```

Each run works out what the rules want, takes away what is there, and does the difference within the limits. There is
no queue, so nothing can be lost and a killed run is made good by the next. Reading never starts work: a reader gets
the value or the reason for the gap.

## Running

```mermaid
flowchart TB
    table["One source table"] --> map["<b>Map</b><br/>one part at a time"]
    map --> links["<b>Match</b><br/>by key, then by area"]
    links --> join["<b>Join</b><br/>all pairs, once"]
    join --> choose["<b>Choose</b><br/>one area at a time"]
    choose --> lake["<b>Publish</b><br/>one commit"]
```

- CocoIndex runs each box and skips what has not changed: an unchanged table is not mapped again, and a part whose
  result is the same stops the work below it.
- A change to one mapping row redoes the tables that use it, and no others.
- Each part writes whole files. A run publishes them in one commit, or publishes nothing.
- Tried at 10 million records and 6 million pairs: the join takes about three seconds on one machine.

## Proof

| Shown by | What |
|---|---|
| a kept example for every mapping | one real record and the statements it has to give, checked in seconds |
| checked pairs | records that are, and are not, the same site |
| checks on every build | each term is in its vocabulary, each link has both ends, no statement is without a record |
| measures, published | how much of each source is mapped, how often proposals were right, how often sources disagree |
| the current edition | the same sites and values, with a list of every difference that is wanted |

## Questions

These are the owner's. Each has a recommendation.

1. **May the mapping keep a small part of our own?** The rows above are turned into queries by about 200 lines of ours.
   The other way is a hand-written SQL query for each table, which needs none. *Recommended: the rows.* Only rows can
   be proposed one at a time, carry a confidence each, and be shown on a card.
2. **May a model be paid to propose mappings?** For all 589 sources, once: about 6,700 calls and 115 to 160 US dollars
   at today's prices, on the assumptions in the design. *Recommended: yes, capped at 200 dollars once and 5 a month
   after, and only when the free rules have been measured.*
3. **May a rule lose its `trigger`?** A run looks at every rule every time, so a trigger decides nothing. *Recommended:
   four parts: scope, fields, mode, limit.*
4. **Where do report files live?** All of one portal's files are about 2.4 TB, more than a dataset on Hugging Face
   takes as single files. *Recommended: point to the publisher's copy, keep only what a rule selects, and decide on
   paid storage when that is not enough.*
