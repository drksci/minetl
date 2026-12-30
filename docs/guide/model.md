# Model

> **Draft.** A first version is published. This is the design that replaces it, and it is being built. Today's tables are listed in
> [data](data.md#unify).

The model is the list of shared words that every office's columns are translated into. Each word is a **property**, described once:

```yml
ghosts:
  description: How many ghosts live in a house
  range: integer
  annotations: {choose: surest}
```

Nobody has to agree on this list first, which is where a data warehouse usually stalls. An AI reads each source as an analyst would and works out what its columns mean, and the model is what they have in common:

<!-- figure: vocabulary -->

Every change to it is tested, explained and versioned. A publisher's own data is never altered.

## Kinds

The model has **kinds** of thing, **properties** that describe them, and **terms**: the allowed values of a property such as a status. For mine sites the kinds are site, working, event, party, tenure, place and document,
and the tables that use the model today are under [data](data.md#unify).

<!-- figure: kinds -->

## Vocabulary

There is one property for each idea, whatever each office calls it and in whatever language, and each keeps its evidence. A new column then meets the model in one of three ways. Converting never replaces: the publisher's own value stays beside the converted one.

<!-- figure: evolution -->

## Standards

A model that nobody else uses would be one more format to convert. So each property is compared with open standards, and the result is published with
it. A name that looks the same is not a match.

<!-- figure: standards -->

- **For mine sites:** [INSPIRE Mineral Resources](https://inspire.ec.europa.eu/schemas/mr-core/4.0/MineralResourcesCore.xsd),
  [EarthResourceML](https://www.earthresourceml.org), [GeoSciML](https://www.geosciml.org) and the
  [CGI vocabularies](https://cgi.vocabs.ga.gov.au).
- **For the form:** [LinkML](https://linkml.io) for the schema, [SSSOM](https://mapping-commons.github.io/sssom/) for the mappings,
  [SKOS](https://www.w3.org/TR/skos-reference/) for how close a match is, and [UCUM](https://ucum.org) for units.

## Inference

A column name is a poor guide: `Geister` says nothing to a rule written in English. So an AI is shown the evidence, and has to reason from it.

<!-- figure: inference -->

- **A second look is taken without seeing the first answer.** If the two disagree, nothing is applied.
- **"Not understood" is an answer.** The column is shown as a gap, not guessed at.
- **Rules check the answer.** Types, units, ranges and the values themselves have to fit.
- **Each answer is stored** with the evidence and the name of the AI. It is asked again only when the column changes.
- **A column that only repeats another is not asked about.** A source's tables are joined first, and the repeat is set aside and named.
- **No row is shown**, and no value of a column that names people.
- **Who answers is a setting** in [`catalog/unify.yaml`](../../catalog/unify.yaml): a Claude Code session, at no API cost, or the Claude API, under spending caps. The [`ask`](cli.md#ask) command asks; so far it asks about columns and properties, and not yet about mappings.

In a first test on columns whose meaning people had written, matching by name alone was right for about one in four. How well the AI does is not
measured yet.

## Adaptation

A new source, a renamed column or an unknown code is a gap, and one loop closes it. Each kind of change has its own test, and a change that fails it waits, with the figures that show why.

<!-- figure: adaptation -->

<!-- figure: bounds -->

The AI applies changes by itself only while it is right 95 times in 100 on mappings that people wrote and it was not shown. **A person decides three
things only:** spending beyond a limit, any term about access or safety, and changes to anything a person has pinned.

## Versions

Every published version of the data carries the model it was built with. A table called `change` says what is different between two versions, on what
evidence, and which person or AI made it. A renamed property is renamed everywhere at the next build, because every table can be made again from the
source data.

<!-- figure: versions -->

## Building

The layer is built in five steps, each of which skips what has not changed. [CocoIndex](https://cocoindex.io) runs them and remembers their inputs. A run publishes
all of its files or none.

<!-- figure: building -->
