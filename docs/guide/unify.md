# Unify

> **Draft.** This page describes a design that is being built. What is published of this layer today is a first version, named in
> [data](data.md#unify).

Unify is the part of minetl that works out what the data means. AI models read the source data as an analyst would, and infer
what each table, column and code stands for. From that they build one shared model of mines, and map every source to it.

**The model grows with the data.** It is aligned with the standards that geologists and mapping agencies already use. It is
extended where they have no word for something. Every change is tested, explained and versioned.

<!-- figure: unify -->

Oak Hill is made up, and so are its publishers. The same mine is used all through this page.

A publisher's own data is never altered. Everything on this page is kept beside it, and says whether it came from the
publisher, a person, a rule or a model. Answers that disagree are all kept, and one stated order picks the one that is shown.

## Example

A value on a map can be followed back, one step at a time, to the agency that said it.

<!-- figure: trace -->

## Inference

A column name is a poor guide. `DEPTH` can be the depth of a shaft or of an orebody, and `TIEFE_M` says nothing to a rule
written in English. So a model is shown the evidence, and has to reason from it.

<!-- figure: inference -->

It works from a **profile** of each column: its name, the publisher's own description, its unit, how full it is and its
commonest values. It also sees how like columns were read elsewhere, and what the standards say. Then:

- **A second model looks without seeing the first answer.** If they disagree, nothing is applied.
- **"Not understood" is an answer.** The column is counted and shown as a gap, not guessed at.
- **Rules check the model.** Types, units, ranges and the values themselves have to fit.
- **Each answer is stored** with the evidence and the model's name and version. A rebuild reads it back, and asks again only
  when the column changes.

The same inference reads [documents](#documents), where the evidence is a sentence on a page.

*Measured so far:* matching by column name alone was right for 98 of the 168 columns it proposed. That is why names are never
enough. How well the models do is not yet measured.

## Ontology

The shared model is a small ontology of mining. It has **kinds** of thing, **properties** and **relations** that describe
them, and **terms**: controlled vocabularies for values such as a status or a commodity.

It starts from seven kinds.

<!-- figure: kinds -->

Outside its scope: geology in any depth, imagery, and any judgement about access or safety.

## Vocabulary

Publishers use many words for one idea. The vocabulary has one property for each idea, whatever each publisher calls it and
in whatever language.

<!-- figure: vocabulary -->

Nobody writes this list first. It is worked out from every source together, and each property keeps its evidence: how many
columns, sources and countries state it, and how full they are.

```yml
depth_m:
  description: The greatest depth of a working below the surface
  range: decimal
  unit: {ucum_code: m}
  annotations: {choose: largest, tolerance: 0.5}
```

## Standards

A model that only we understand would be one more format to convert. So each property and term is compared with the open
standards of the field, and the result is published with it.

<!-- figure: standards -->

- **For the field:** [INSPIRE Mineral Resources](https://inspire.ec.europa.eu/Themes/144/2892),
  [EarthResourceML](https://www.earthresourceml.org), [GeoSciML](https://www.geosciml.org) and the
  [CGI vocabularies](https://cgi.vocabs.ga.gov.au).
- **For the form:** [LinkML](https://linkml.io) for the schema, [SSSOM](https://mapping-commons.github.io/sssom/) for the
  mappings and [UCUM](https://ucum.org) for units.

A match is `exact`, `close`, `broad` or `none`, with the standard's own definition quoted beside it. A name that looks the
same is not a match.

What a source says then meets the model in one of three ways.

<!-- figure: evolution -->

Converting never replaces: the publisher's own value stays beside the converted one.

## Mapping

A mapping says what each column means, and what has to be done to read it (schema mapping).

<!-- figure: mapping -->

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

Tried on all 36 mappings we have (71 tables): 31 tables need a query, 13 of them among the 19 tables of the hardest
source. So queries are not rare: most tables of an old database with notes in its cells, few or none of a flat
register. Rows and queries together gave the values we publish today: of 2,425,309 statements, 788 came only from
the rows and 387 only from today's code, and each difference was traced to a fault in today's code.

## Adaptation

The ontology is never finished. A new source, a renamed column or an unknown code is a gap, and one loop closes it.

<!-- figure: adaptation -->

The loop can also add, rename, merge and split what is already in the model. Each kind of change has its own test.

<!-- figure: bounds -->

All the changes of a run go live together with the tables they affect, or none does. A change that fails its test waits, with the
figures that show why. Models apply changes by themselves only while they are right 95 times in 100 on mappings that people
wrote and they were not shown.

**A person decides three things only:** spending beyond a limit, any term about access or safety, and changes to anything a
person has pinned.

## Versions

Every published version of the data carries the ontology it was built with. Pin a version, and both stay as they were.

<!-- figure: versions -->

Between two versions, a table called `change` says what is different, on what evidence, what it did to the data, and which
person or model made it. The changelog of each dataset and a weekly digest are written from it.

A renamed property is renamed everywhere at the next build. There are no old names to support, because every table can be
made again from the source data.

## Matching

Records are joined into one site by rules that give the same answer every time and can be read row by row. The field calls this
entity resolution or record linkage, and for features on a map, conflation.

<!-- figure: matching -->

The strongest evidence is used first:

1. **a person's correction**, which decides;
2. **a shared number**, when two tables use one numbering;
3. **a stated link**, when a publisher's column names the other record;
4. **place and name**, when they are near enough and their names agree. The confidence is lower, and measured.

- Each join is a row of `link`, with its method, confidence and evidence. A join that was considered and not used is
  kept too, with the reason.
- Two records in one list (one numbering) are never joined by place and name. A correction can join them.
- Names are compared in their own script. The words set aside are words for a kind of place ("mine", "shaft"), a list
  for each language. A commodity is never one of them.
- **A site's id is the id of its first record:** the record from the list that joined the catalogue earliest. Adding a
  source ends no id. An id ends only when two sites are truly joined, or the publisher withdraws the record.
- `member` says which site each record belongs to today. So a link to any record still finds its site after a join or
  a split, with no table of old ids.

Tried on 163,682 real records from 14 lists: 145,234 sites, the largest of 3 records, none wider than
1 km. How good the matching is gets measured on pairs that people have checked, and is published with each build.

## Values

Sources disagree. One order says which answer is shown, and the others are kept. This is data fusion, and the order is its
survivorship rule.

<!-- figure: choice -->

A site row shows one value for each property. Which one is decided by one order, the same for every kind:

1. a person's correction;
2. what a publisher states in a column, those mapped by a person first;
3. what a rule reads from a publisher's text;
4. what a model infers.

Within one of these, the property's own rule decides: the largest depth, or the earliest year. After that it is the higher
confidence, then the newer source.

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

<!-- figure: document -->

The file stays in the source layer, known by its SHA-256. The unify layer holds the document as a thing of its own, with its
title, author, date and licence, and the pieces cut from it: a page, a passage, a table, a figure. What is read from a piece is
a statement like any other, with the page, the box on it and the words quoted.

- A document says things about the things it names. Those are records too, found by reading instead of by a column, and
  [matching](#matching) decides which site or working each one is.
- A file is read once, however many reports hold it, and the cheapest reader goes first: the publisher's own text, then
  the text inside a PDF, then OCR for the pages that need it.
- Reading costs time or money, so [rules](#rules) choose what is read. Report files stay with their publisher and are
  fetched where a rule selects them.
- Search works over the passages: by place first, then by words.

## Rules

A rule says which records get work that is too dear for all of them. [Loading](loading.md#rules) shows one by example.

It has a scope (a query over our own tables), the fields to fill, a mode and a limit: for example, the text of the
reports about the 25 deepest sites, in the background, for at most 5 dollars a month.

Each run works out what the rules want, takes away what is there, and does the difference within the limits. There is
no queue, so nothing can be lost and a killed run is made good by the next. Reading never starts work: a reader gets
the value or the reason for the gap.

## Running

The layer is built in five steps, each of which skips what has not changed.

<!-- figure: building -->

- [CocoIndex](https://cocoindex.io) runs each step and remembers its inputs.
- A change to one mapping row redoes its own table and the areas its records are in. A change to a name or a position
  also redoes the matching there, which for a national source is the country.
- A run publishes all of its files or none of them.
- The join was timed at 19 seconds for 10 million made-up records and 5.1 million pairs.
- A very dense area is chosen in slices of about 250,000 things, so memory stays under a set limit. Its files are the
  same as if it had been chosen at once.

## Proof

Every build has to pass the same checks before it is published.

- **Facts that must stay true.** "This column of this record says a shaft 36.6 m deep" is written by a person without a
  property name in it, so it holds through any rename.
- **Pairs that people have checked:** records that are and are not the same site, and columns that do and do not mean the same
  thing.
- **Nothing left over:** each term is in its vocabulary, each link has both ends, and each statement has its record.

The figures are published with the data: how much of each source has a meaning, how much of the ontology has a checked match to
a standard, how often the models were right, and how often sources disagree.
