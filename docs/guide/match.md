# Match

> **Draft.** This page describes a design that is being built. What is published of this layer today is a first version, named in
> [data](data.md#unify).

Records are joined into one site by rules that give the same answer every time and can be read row by row. The field calls this
entity resolution or record linkage, and for features on a map, conflation.

<!-- figure: matching -->

## Evidence

The strongest evidence is used first:

1. **a person's correction**, which decides;
2. **a shared number**, when two tables use one numbering;
3. **a stated link**, when a publisher's column names the other record;
4. **place and name**, when they are near enough and their names agree;
5. **place alone**, when they are almost on the same spot;
6. **a mention**, when a report names the site.

In the version published today, "near enough" is the same name within 1,000 m, and "almost" is within 10 m. A link to a report has a confidence, set by hand for
each method; a join of two records has none yet. Both will be measured on pairs that people have checked.

- Each join is a row of `link`, with its method, confidence and evidence. A join that was considered and not used is
  kept too, with the reason.
- Two records in one list (one numbering) are never joined by place and name. A correction can join them.
- Names are compared in their own script. The words set aside are words for a kind of place ("mine", "shaft"), a list
  for each language. A commodity is never one of them.

## Identity

- **A site's id is the id of its first record:** the record from the list that joined the catalogue earliest. Adding a
  source ends no id. An id ends when two sites are truly joined, when the publisher withdraws the record,
  or when a row changes in a table that has [no key](unify/read.md#keys).
- `member` says which site each record belongs to today. So a link to any record still finds its site after a join or
  a split, with no table of old ids.

## Values

Sources disagree. One order says which answer is shown, and the others are kept. This is data fusion, and the order is its
survivorship rule.

<!-- figure: choice -->

A site row shows one value for each property, or a list where many are true at once, such as its commodities. Which one is decided by one order, the same for every kind:

1. a person's correction;
2. what a publisher states in a column, those mapped by a person first;
3. what a rule reads from a publisher's text;
4. what a model infers.

Within one of these, the property's own rule decides: the largest depth, or the earliest year. After that it is the higher
confidence, then the newer source.

`cell` holds, for each shown value, the statement it came from, how many statements were made and how many different values they gave.
Two files of one publisher count as two statements, so the number is not a count of independent witnesses.
Numbers within the property's tolerance are one value. "At least 5 m" keeps its "at least". A property with no value
says why:

| Reason | Means |
|---|---|
| `unknown` | the publisher says that it is not known |
| `not_applicable` | the property does not apply to this record |
| `not_asked` | it could be filled, and nobody has asked yet; a rule may allow it |

| `pending`, `error` | it was asked for: not done yet, or it failed |

| `invalid` | it was stated and failed a check; the statement is kept |
| `not_fillable` | nothing we have could give it |

## Trial

Tried on 163,682 real records from 14 Australian sources: 145,234 sites, none wider than 1 km. A record that several sources serve under one
number counts once, so the largest site has 3. How good the matching is gets measured on pairs that people have checked, and is published with each build.

**A join it misses.** The national register has a copper mine called Daintree. Queensland has Maitland, 334 m away, and says in its notes that this is
the Daintree deposit. The names differ, so today they are two sites, and only one has the depth of 35 m. Position and name cannot settle this.
Reading the notes can, and so can a person's [link](errata.md#rows).

## Proof

Every build has to pass the same checks before it is published.

- **Facts that must stay true.** "This column of this record says a shaft 36.6 m deep" is written by a person without a
  property name in it, so it holds through any rename.
- **Pairs that people have checked:** records that are and are not the same site, and columns that do and do not mean the same
  thing.
- **Nothing left over:** each term is in its vocabulary, each link has both ends, and each statement has its record.

The figures are published with the data: how much of each source has a meaning, how much of the ontology has a checked match to
a standard, how often the models were right, and how often sources disagree.
