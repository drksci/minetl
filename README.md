<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="site/src/assets/mark-dark.svg">
    <img src="site/src/assets/mark-light.svg" alt="" width="96">
  </picture>
</p>

<h1 align="center">minetl</h1>

<p align="center">
  <strong>Open government data about mine sites, in one place.</strong><br>
  Kept exactly as each publisher served it, with the source of every value.
</p>

<p align="center">
  <a href="https://drksci.github.io/minetl/"><strong>Documentation</strong></a> ·
  <a href="https://drksci.github.io/minetl/guide/quickstart/">Quickstart</a> ·
  <a href="https://drksci.github.io/minetl/guide/why/">Why</a> ·
  <a href="https://drksci.github.io/minetl/guide/how/">How</a> ·
  <a href="https://drksci.github.io/minetl/guide/examples/">Examples</a> ·
  <a href="https://drksci.github.io/minetl/guide/data/">Data</a> ·
  <a href="https://drksci.com/dossier/minetl">Live</a> ·
  <a href="https://drksci.github.io/minetl/guide/architecture/">Architecture</a> ·
  <a href="https://drksci.github.io/minetl/guide/roadmap/">Roadmap</a>
</p>

<p align="center">
  <a href="https://huggingface.co/datasets/drksci/minetl-source"><img src="https://img.shields.io/badge/data-Hugging%20Face-f2b600?labelColor=0c0c0b&style=flat-square" alt="Data on Hugging Face"></a>
  <a href="https://github.com/drksci/minetl/actions/workflows/docs.yml"><img src="https://img.shields.io/github/actions/workflow/status/drksci/minetl/docs.yml?branch=main&label=docs&color=f2b600&labelColor=0c0c0b&style=flat-square" alt="Documentation checks"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/code-MIT-f2b600?labelColor=0c0c0b&style=flat-square" alt="Code: MIT"></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="site/src/assets/flow-dark.svg">
    <img src="site/src/assets/flow-light.svg" alt="Publishers are read into the source layer, one table each and unchanged; the unify layer joins them into one table in one vocabulary" width="900">
  </picture>
</p>

minetl keeps two layers:

- **Source** is what each publisher said, unchanged. It is built.
- **Unify** is the same facts in one vocabulary, one record a site. It has a first version and is being redesigned.

Runs are started by hand, so the data is as fresh as the last one.

## Query

No account, and nothing to install but [DuckDB](https://duckdb.org):

```sql
SELECT "OCCURRENCE_NAME", "COMMODITY_NAMES", "ACCURACY_M"
FROM 'hf://datasets/drksci/minetl-source/tables/au_act_minocc/data/part-*.parquet'
LIMIT 10;
```

## Features

- **Reads many kinds of publisher.** One [connector](https://drksci.github.io/minetl/guide/connectors/) for each protocol. A new source is an entry of settings, not code.
- **Changes nothing.** Every answer is kept byte for byte. What minetl adds is in tables of its own.
- **Shows its sources.** Any value can be followed back to the record, and the bytes, that said it.
- **Asks politely.** One request at a time to a host, with pauses, and never past a login or a CAPTCHA.
- **Admits its gaps.** A source it cannot read is [listed](catalog/sources), with the [reason](https://drksci.github.io/minetl/guide/catalogue/#reasons).

## Data

| Dataset | Holds |
|---|---|
| [`drksci/minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) | the **source** layer: each source as served, and its tables in the publisher's own columns |
| [`drksci/minetl-facets`](https://huggingface.co/datasets/drksci/minetl-facets) | the **unify** layer, made from it: sites, values, documents and the catalogue |

Old mine workings are dangerous and recorded positions can be wrong. This data is not for navigation or safety decisions, and
a record says nothing about whether a site may be entered.

## Contribute

[Suggest a source](https://github.com/drksci/minetl/issues/new?template=source.yml), [report a wrong
record](https://github.com/drksci/minetl/issues/new?template=record.yml), or, if the data is yours, [tell us what should
change](https://github.com/drksci/minetl/issues/new?template=publisher.yml). To work on the code, start with
[contributing](https://drksci.github.io/minetl/guide/contributing/).

## Licence

Code is [MIT](LICENSE). Schemas, mappings and documentation are [CC BY 4.0](LICENSE-DATA). Data stays under its publisher's
licence, named with each source. [NOTICE](NOTICE) has the credits, and [CITATION.cff](CITATION.cff) says how to cite.
