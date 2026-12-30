# Unify

> **Agreed on 28 December 2026, and built in part.** What is built is the start of [Answers](#answers): the questions about
> columns and properties, and who answers them. The rest of this page describes how the unify layer will work. The design
> behind it, with every earlier request it answers and the review it has been through, is in the change
> [`unify-layer`](../../openspec/changes/unify-layer/design.md). What is published today is in the
> [schema](schema.md#unify).

The unify layer turns each publisher's tables into one vocabulary and one record a site.

**What makes it worth having:** the vocabulary is not a list somebody wrote. It is worked out from all the sources
and the open standards together, it keeps itself up to date as sources are added and changed, and it explains every
change it makes.

```mermaid
flowchart LR
    tables["<b>Source tables</b><br/>each publisher's own"] --> mapping["<b>Mapping</b><br/>what a column means"]
    mapping --> statement["<b>Statements</b><br/>what each record says"]
    statement --> link["<b>Links</b><br/>which records are one"]
    link --> site["<b>Site</b><br/>one row, best values"]
```

| Step | Answers | Kept as |
|---|---|---|
| [Vocabulary](#vocabulary) | which properties and terms exist, and on what evidence? | `property`, `term` |
| [Mapping](#mapping) | what does this column, or this code, mean? | `mapping` |
| Statements | what does this record say? | `statement` |
| [Links](#matching) | are these two records the same thing, or related? | `link` |
| [Choice](#values) | which value is shown, and why? | `site` and the other kinds, `cell` |
| [Change](#adaptation) | what changed, and why? | `change` |

Everything the layer knows is a row that says one thing, who says it and how sure they are. An answer can come from
the publisher, a person, a rule or an AI model, and says which. Answers that disagree are all kept. One stated order
picks the one that is shown.

## Example

A made-up mine, Lady Jane, is recorded by two made-up publishers.

| Publisher | Fetched | Their row |
|---|---|---|
| Example Geological Survey | 2 November | `OCC_ID 4417`, `OCC_NAME LADY JANE`, `STATUS ABANDONED MINE`, `DEPTH_FT 120`, a point |
| Example Mines Register | 10 December | `mine_no M-0093`, `title Lady Jane Mine`, `state closed`, `max_depth_m 45`, a point 40 m away |

**1. Mapping.** Each column gets a meaning. `DEPTH_FT` means the property `depth_m`, given in feet. `STATUS` means
`status`, and its code `ABANDONED MINE` means the term `ABANDONED`.

**2. Statements.** Each record now says things in the shared words. A name is kept as the publisher wrote it.

| Record | Property | Value | As the publisher wrote it |
|---|---|---|---|
| survey 4417 | `name` | LADY JANE | LADY JANE |
| survey 4417 | `status` | `ABANDONED` | ABANDONED MINE |
| survey 4417 | `depth_m` | 36.6 | 120, in feet |
| register M-0093 | `name` | Lady Jane Mine | Lady Jane Mine |
| register M-0093 | `status` | `CLOSED` | closed |
| register M-0093 | `depth_m` | 45 | 45 |

**3. Links.** The two records share no number. They are 40 m apart, and their names are the same once capitals and
the word "mine" are set aside. That makes one link: *same site*, by place and name, confidence 0.9. Had the register
written "Lady Jane Gold Mine", the names would differ: a commodity is part of a name.

**4. Choice.** One site. Its id is the survey's record, because the survey joined the catalogue first.

| Property | Shown | Why | Also said |
|---|---|---|---|
| `name` | Lady Jane Mine | both publishers state one; the newer is shown | LADY JANE |
| `status` | `CLOSED` | the same | `ABANDONED` |
| `depth_m` | 45 | `depth_m` takes the largest | 36.6 |
| `year_opened` | | a gap: no source says, and no rule asks for it | |

Every value leads back: from the site to its statement, to the mapping row that made it, to the publisher's record and
column.

## Kinds

The layer starts from seven kinds of thing. Everything else is a value, or a consumer's business.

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

**Where it comes from.** Before anything is mapped, a step called `derive` reads a profile of every column of every
source (its name, the publisher's own description, its unit, how full it is, its commonest values) and the open
standards for this field: INSPIRE, EarthResourceML, GeoSciML and the CGI vocabularies. It puts columns that mean the
same thing in one group, whatever the publisher called them and in whatever language, and each group becomes a
property. The lists that exist today are one input, not the answer.

| For each property and term | Held |
|---|---|
| its evidence | how many columns, sources and countries state it, and how full they are |
| the same idea in a standard | `exact`, `close`, `broad` or `none`, with the standard's own definition quoted beside it |
| a unit | a [UCUM](https://ucum.org) code; values are converted on the way in, and the publisher's own number is kept |
| which value wins, and when it applies | `choose` and `applies`, on the property |

```yml
depth_m:
  description: The greatest depth of a working below the surface
  range: decimal
  unit: {ucum_code: m}
  annotations: {choose: largest, tolerance: 0.5}
# published beside it, in the tables `property` and `mapping`:
  evidence: {columns: 41, sources: 17, countries: 4}     # made-up figures, to show the form
  matches:
    - {to: "INSPIRE EarthResourceDimension.depth", match: none, why: "that is the depth of the deposit, not of a working"}
```

**How good it is** is measured with every build and shown on the schema page: how much of each source has a meaning;
how many properties have a checked match to a standard; that no two properties mean the same thing and none mixes
two; and how nearly the same vocabulary comes out when a tenth of the sources are left out.

The file keeps the shape of [LinkML](https://linkml.io), an open way to describe a schema. We read it as plain YAML
with a check of our own. The columns, the checks, the cards and this guide's
schema page are made from the file by our own code, not by LinkML.

## Mapping

A table's mapping is one or more blocks of rows. Each row says that one column means one property, and the few facts needed to
read it: its unit, the text that means "nothing", the term a count is about. A second kind of row says that one code
means one term. A row holds no formula.

```yml
xx_egs_occurrences:
  data:
    aside: {OBJECTID: system}
    blocks:
      - record: {kind: site, key: OCC_ID}
        columns:
          OCC_NAME: name
          STATUS: status
          DEPTH_FT: {is: depth_m, unit: "[ft_i]"}
          SHAFTS: {is: working_count, of: SHAFT}
```

- Every column of every table has a row: a meaning, set aside with a reason, or **not understood**. Nothing is dropped
  in silence, and a card shows the count of each.
- A block is the record its rows are about, the rows, and sometimes a short SQL query that reshapes the table first
  (one text cut across many rows, or a list in one cell). The block's rows then say what the query's columns mean.
  Most tables have one block. A table with plain columns and a list in a cell has two.
- A statement names the row that made it, and who wrote that row.
- Codes are mapped in [SSSOM](https://mapping-commons.github.io/sssom/) tables, as today. The mapping of columns is
  published in the same form.

Tried on all 36 mappings we have (71 tables): 31 tables need a query, 13 of them among the 19 tables of the hardest
source. So queries are not rare: most tables of an old database with notes in its cells, few or none of a flat
register. Rows and queries together gave the values we publish today: of 2,425,309 statements, 788 came only from
the rows and 387 only from today's code, and each difference was traced to a fault in today's code.

## Adaptation

The vocabulary and the mappings keep themselves up to date. A new source, a new column, a word nobody has mapped, or
two properties that turn out to be one, is a gap, and one loop closes it.

```mermaid
flowchart LR
    notice["<b>Notice</b><br/>something with<br/>no meaning"] --> propose["<b>Propose</b><br/>an AI model,<br/>shown the evidence"]
    propose --> trial["<b>Trial</b><br/>build it aside,<br/>count what differs"]
    trial -->|passes| apply["<b>Apply</b><br/>and write down why"]
    trial -->|fails| waits["<b>Waits</b><br/>with its figures"]
    apply -->|a later check fails| undo["<b>Undo</b><br/>by itself"]
```

| Step | What happens |
|---|---|
| Notice | every run counts what has no meaning. For a new source that starts with the table itself: what kind of thing a row is, and which column is its key. There is no queue |
| Propose | an AI model does, with the evidence laid before it: the publisher's own description, a standard, the same column elsewhere, and the values |
| Trial | the tables the change touches are built to one side and compared: statements lost, values shown that differ, sites joined or split, and the measures of the vocabulary |
| Apply | all changes of a run go live together with their tables, or none does. Each is a row of `change`: what, before and after, the reason, the evidence, the figures of its trial, and who or which model made it |
| Undo | a change that fails the same trial on a later build is taken back, with the reason. Changes built on it are tried again at once, and those that fail wait |

| The loop may | By itself when |
|---|---|
| give a column a meaning, or a code a term | 98% of values fit the property's type and range, and shown values change on at most 1 site in 1,000 of that source |
| add a property or a term | only values that had no meaning are touched |
| rename | the rebuilt tables are equal but for the name |
| merge two into one | units agree, no record states different values for the two, and a second, blind look agrees |
| split one into two, or move a property | a written condition puts every statement on one side, and none is lost |

- A proposer's changes are applied only while it is right 95 times in 100 on mappings that people wrote and it was not
  shown. The only one measured so far, a rule that compares column names, was right for 98 of the 168 it proposed out
  of 358. So names alone are never applied.
- **A person is asked for three things only:** money beyond a limit; a term that says something about access or safety;
  a change to anything a person has marked `pinned`.
- Each week a digest is written from `change`: what changed and why, what was undone, what waits. It informs. Nothing
  waits for it.
- A model's answer is stored once, with what was asked. A rebuild reads the stored answer, asks nothing and pays
  nothing. A question is asked again only when its column changes.
- No old name is kept. A renamed property is renamed everywhere in the next build, and `change` says so.

**With no model at hand** what was answered before still holds, because the answers are kept and a build only reads them.
A new column waits as *not understood* until a model has been asked.

## Answers

A model works out the vocabulary and the mappings, by answering typed questions. The questions about columns and
properties are built. Those that make a mapping are not.

```mermaid
flowchart LR
    stored["<b>Tables</b><br/>as stored"] --> profile["<b>Profile</b><br/>each column, measured"]
    stored --> relations["<b>Relations</b><br/>columns that repeat another"]
    profile --> open["<b>Questions</b><br/>what is open"]
    relations --> open
    open --> who["<b>Provider</b><br/>a session, or the API"]
    who --> checks["<b>Checks</b><br/>schema, then evidence"]
    checks --> kept["<b>calls.jsonl</b><br/>kept, never asked again"]
```

| Question | Asks | Opens when |
|---|---|---|
| `vocabulary` | which property each column means, or which column decides it; new properties, defined | a column has no answer |
| `change` | which new properties are one, and which are two; which of two answers is right | all of those are answered |
| `standard` | how near a property is to an open standard | not built |
| `table` | what a row is, its key, and how each column is read | not built |
| `code` | the term that each coded value means | not built |

**A column that only repeats another is not asked about.** The tables of a source are joined first. A column that says on
every row what a column of another table says is set aside and named. So is a code beside its label, where the publisher
declares the codes or names the column as the code of the other (`STATUS_CODE` of `STATUS`). One row that differs, or a
blank where the other is filled, is enough to ask. Numbers that only count rows join nothing.

- Each is asked twice. The second look is shown the same evidence and not the first answer. Two that agree are no proof: the
  trial decides.
- A publisher's text is shown as data, apart from the instructions. No row is shown, and no value of a column that names people.
- Where a new property belongs is settled when both looks put it in one place. Else it is counted as disputed, and is not used.
- An answer that breaks its schema, or rests on what it was not shown, is refused with the reason.

Who answers is set in [`catalog/unify.yaml`](../../catalog/unify.yaml): the provider, the model and effort of each question and look, the
caps on spending, and the name of the variable that holds the key. Changing the provider or a model asks no answered question again.

**The caps hold for the machine, whatever the store.** What was spent is in a ledger outside every store, by default in the
user's state folder, and is written before a call is sent. Without it a store that has paid asks nothing more. Another
machine, or another use of the key, is not in it: set a spend limit in the Anthropic Console before the first paid run.

| Provider | Answers come from | Costs |
|---|---|---|
| `session` | Claude in a Claude Code session, through a folder of files | nothing on the API |
| `anthropic` | the Claude API | each call is checked against the caps, at the most it can cost, before it is sent |

### CLI

```sh
python -m minetl.runner ask --dry-run              # what is open, in counts
python -m minetl.runner ask <source> --pack <dir>  # write the open questions, or take their answers in
```

Run it again after each round: it takes in what was answered and writes what that opens. With the provider `session`, `README.txt` in
the folder tells an agent what to do.

## Matching

Records are joined into one site by rules that give the same answer every time and can be read row by row.

| In this order | Joins two records when | Confidence |
|---|---|---|
| a correction | a person says they are, or are not, the same | decides |
| one key | two tables of a publisher use the same numbering | 1.0 |
| a stated link | a publisher's column names the other record | as mapped |
| place and name | they are within a set distance and their names agree; the nearest first | lower, and measured |

- Each join is a row of `link`, with its method, confidence and evidence. A join that was considered and not used is
  kept too, with the reason.
- Two records in one list (one numbering) are never joined by place and name. A correction can join them.
- Names are compared in their own script. The words set aside are words for a kind of place ("mine", "shaft"), a list
  for each language. A commodity is never one of them.
- **A site's id is the id of its first record:** the record from the list that joined the catalogue earliest. Adding a
  source ends no id. An id ends only when two sites are truly joined, or the publisher withdraws the record.
- `member` says which site each record belongs to today. So a link to any record still finds its site after a join or
  a split, with no table of old ids.

Tried by the review on 163,682 real records from 14 lists: 145,234 sites, the largest of 3 records, none wider than
1 km. How good the matching is gets measured on pairs that people have checked, and is published with each build.

## Values

A site row shows one value for each property. Which one is decided by one order, the same for every kind:

1. a person's correction;
2. what a publisher states in a column a person mapped, then in a column the loop mapped; then what a rule reads from
   a publisher's text; then what a model infers;
3. the property's own rule, where it has one: the largest depth, the earliest year, or every value for a list;
4. the higher confidence, then the newer source.

`cell` holds, for each shown value, the statement it came from, how many sources spoke and how many values they gave.
Numbers within the property's tolerance are one value. "At least 5 m" keeps its "at least". A property with no value
says why:

| Reason | Means |
|---|---|
| `unknown` | the publisher says that it is not known |
| `not_applicable` | the property does not apply to this record |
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
| the bytes, and each place a publisher offers them | source | stored once by SHA-256, or only pointed to |
| the document | unify | a thing of kind `document`, mapped from the publisher's record: title, author, date, type, licence |
| pieces | unify | what is cut out of a file: a page, a passage of text, a table, a figure. Each names its file, page and box |
| what is read out | unify | statements. "Shaft, 45 m deep" on page 12 is a statement like any other, with the page, the box and the words quoted |

- A document says things about the things it names. Those are records too, found by reading instead of by a column, and
  [matching](#matching) decides which site or working each one is.
- A file is read once, however many reports hold it, and the cheapest reader goes first: the publisher's own text, then
  the text inside a PDF, then OCR for the pages that need it.
- Reading costs time or money, so [rules](#rules) choose what is read. Report files stay with their publisher and are
  fetched where a rule selects them.
- Search works over the passages: by place first, then by words.

## Rules

A rule says which records get work that is too dear for all of them. This is the [record level of the policies](policies.md#rules).

It has a scope (a query over our own tables), the fields to fill, a mode and a limit: for example, the text of the
reports about the 25 deepest sites, in the background, for at most 5 dollars a month.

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
    choose --> lake["<b>Publish</b><br/>all or nothing"]
```

- CocoIndex runs each box and skips what has not changed.
- A change to one mapping row redoes its own table and the areas its records are in. A change to a name or a position
  also redoes the matching there, which for a national source is the country.
- A run publishes all of its files or none of them.
- The join was timed at 19 seconds for 10 million made-up records and 5.1 million pairs.
- A very dense area is chosen in slices of about 250,000 things, so memory stays under a set limit. Its files are the
  same as if it had been chosen at once.

## Proof

| Shown by | What |
|---|---|
| facts kept as tests | "this column of this record says a shaft 36.6 m deep", written by a person with no property name in it, so it holds through any rename |
| checked pairs | records that are, and are not, the same site; columns that do, and do not, mean the same thing |
| checks on every build | each term is in its vocabulary, each link has both ends, no statement is without a record |
| measures, published | how much of each source is mapped, how good the vocabulary is, how often proposals were right, how often sources disagree |
| the current edition | the same sites and values, with a list of every difference that is wanted |

## Decisions

Agreed with the owner on 28 December 2026.

| Decision | |
|---|---|
| AI | an AI model works out the vocabulary and the mappings, in all of the layer. Rules give it evidence and check what it says. Its first answers are made by Claude in a working session; the same questions can go to a provider's API, by settings |
| Money for a model | nothing for the session. Through an API: a small test and one cheap run, up to 25 US dollars. Anything more is asked for again, with the figures |
| A small part of our own | the rows of a mapping are checked and turned into queries by about 440 lines of ours, so that every column says who gave it its meaning |
| Rules | four parts: scope, fields, mode, limit |
| The vocabulary | worked out afresh. The lists of today are one input |
| Changes | the loop may merge, split and restructure by itself, inside the bounds above. A weekly digest informs, and nothing waits for it |
| Ids | every site id changes form once, at the cutover, with no table of old ids |
