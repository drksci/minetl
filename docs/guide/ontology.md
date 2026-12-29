# Ontology

> **Draft.** This page describes a design that is being built. What is published of this layer today is a first version, named in
> [data](data.md#unify).

Unify is the part of minetl that works out what the data means. AI models read the source data as an analyst would, and infer
what each table, column and code stands for. From that they build one shared model of mines, and map every source to it.

**The model grows with the data.** It is to be compared with the standards that geologists and mapping agencies already use, and
extended where they have no word for something. No match to a standard has been checked and published yet. Every change is tested, explained and versioned.

<!-- figure: unify -->

[Mary Kathleen](why.md#problem) is a real mine and these are its real records. It is used on all the pages of Unify. Figures for a part
that is not built yet are illustrations.

A publisher's own data is never altered. Everything on this page is kept beside it, and says whether it came from the
publisher, a person, a rule or a model. Answers that disagree are all kept, and one stated order picks the one that is shown.

## Example

A value on a map can be followed back, one step at a time, to the agency that said it.

<!-- figure: trace -->

## Model

The shared model is a small ontology of mining. It has **kinds** of thing, **properties** and **relations** that describe
them, and **terms**: controlled vocabularies for values such as a status or a commodity.

It starts from seven kinds.

<!-- figure: kinds -->

Outside its scope: geology in any depth, imagery, and any judgement about access or safety.

The [live page](https://drksci.com/dossier/minetl/ontology) shows the model in use before this one, written from the data. This one replaces
it when it is built.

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

- **For the field:** [INSPIRE Mineral Resources](https://inspire.ec.europa.eu/schemas/mr-core/4.0/MineralResourcesCore.xsd),
  [EarthResourceML](https://www.earthresourceml.org), [GeoSciML](https://www.geosciml.org) and the
  [CGI vocabularies](https://cgi.vocabs.ga.gov.au).
- **For the form:** [LinkML](https://linkml.io) for the schema, [SSSOM](https://mapping-commons.github.io/sssom/) for the
  mappings and [UCUM](https://ucum.org) for units.

A match is `exact`, `close`, `broad`, `narrow` or `related` (the relations of [SKOS](https://www.w3.org/TR/skos-reference/)), read from our term to
the standard's, or it is recorded that there is none. It is published with the standard's own definition quoted beside it. A name that looks the
same is not a match.

What a source says then meets the model in one of three ways.

<!-- figure: evolution -->

Converting never replaces: the publisher's own value stays beside the converted one.

## Inference

A column name is a poor guide. `DEPTH` can be the depth of a shaft or of an orebody, and `TIEFE_M` says nothing to a rule
written in English. So a model is shown the evidence, and has to reason from it.

<!-- figure: inference -->

It works from a **profile** of each column: its name, the publisher's own description, its unit, how full it is and its
commonest values. It also sees how like columns were read elsewhere, and what the standards say. Then:

- **A second look is taken without seeing the first answer.** If the two disagree, nothing is applied. In the cheapest setting both
  looks are the same model, so an error it makes twice can pass; the trial on known columns is what catches that.
- **"Not understood" is an answer.** The column is counted and shown as a gap, not guessed at.
- **Rules check the model.** Types, units, ranges and the values themselves have to fit.
- **Each answer is stored** with the evidence and the model's name and version. A rebuild reads it back, and asks again only
  when the column changes.

The same inference reads [documents](polyfill.md#documents), where the evidence is a sentence on a page.

*Measured so far:* of 358 columns whose meaning people had written, matching by name alone proposed one for 168 and was right for 98
(precision 0.58, recall 0.27). That is why names are never enough. How well the models do is not yet measured.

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

## Building

The layer is built in five steps, each of which skips what has not changed.

<!-- figure: building -->

- [CocoIndex](https://cocoindex.io) runs each step and remembers its inputs.
- A change to one mapping row redoes its own table and the areas its records are in. A change to a name or a position
  also redoes the matching there, which for a national source is the country.
- A run publishes all of its files or none of them.
- The join was timed at 19 seconds for 10 million made-up records and 5.1 million pairs.
- A very dense area is chosen in slices of about 250,000 things, so memory stays under a set limit. Its files are the
  same as if it had been chosen at once.
