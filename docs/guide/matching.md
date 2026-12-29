# Matching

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
4. **place and name**, when they are near enough and their names agree. The confidence is lower, and measured.

- Each join is a row of `link`, with its method, confidence and evidence. A join that was considered and not used is
  kept too, with the reason.
- Two records in one list (one numbering) are never joined by place and name. A correction can join them.
- Names are compared in their own script. The words set aside are words for a kind of place ("mine", "shaft"), a list
  for each language. A commodity is never one of them.
## Identity

- **A site's id is the id of its first record:** the record from the list that joined the catalogue earliest. Adding a
  source ends no id. An id ends only when two sites are truly joined, or the publisher withdraws the record.
- `member` says which site each record belongs to today. So a link to any record still finds its site after a join or
  a split, with no table of old ids.

## Trial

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

## Proof

Every build has to pass the same checks before it is published.

- **Facts that must stay true.** "This column of this record says a shaft 36.6 m deep" is written by a person without a
  property name in it, so it holds through any rename.
- **Pairs that people have checked:** records that are and are not the same site, and columns that do and do not mean the same
  thing.
- **Nothing left over:** each term is in its vocabulary, each link has both ends, and each statement has its record.

The figures are published with the data: how much of each source has a meaning, how much of the ontology has a checked match to
a standard, how often the models were right, and how often sources disagree.
