# Why

Public records about one place are spread over many agencies, and share no format, no vocabulary and no identifiers. minetl makes them one
dataset, and keeps the evidence for every value. It does this without a data platform: one program, on one ordinary computer, that
leaves open files behind.

## Problem

Here is one real mine, Mary Kathleen in Queensland, Australia, in three official registers:

<!-- figure: problem -->

Nothing here is broken. Each register is reasonable by itself. Together they are **heterogeneous**: other names for the same column,
other words for the same state, numbers inside text, no shared identifier, and answers that differ.

It does not get better with more sources. In 522 source tables that minetl holds, there are 4,991 different column names, and **78% of
them occur in one source only**. No schema written beforehand would have fitted them, and mapping them by hand does not keep up.

So a simple question ("how deep is this mine, and who says so?") turns into research, and the same question across a country is rarely
asked at all. The data is public. It is not usable together.

## Footprint

A data platform usually means services that stay up: a scheduler, a database, workers, a warehouse, and someone to look after them.
minetl has none of these. It starts, works and exits.

<!-- figure: footprint -->

What it leaves is Parquet files, which DuckDB, pandas, Spark or a browser can read. That is also what makes it portable:

- **Little state to protect.** What matters is in the published files. If the computer is lost, another one reads them back and makes the tables
  again; only the detailed run history is gone. *Built.*
- **Addressed by content.** Each response is stored once under the hash of its bytes, so the same file from two portals is one file.
  *Built.*
- **Divided by source.** Each source's tables are files of their own, so a change to one rewrites nothing else. *Built.* Division by
  map area, for reading one region, is *designed*.
- **Cached by version.** Every publish is a commit, and an answer from a named commit never changes, so it can be cached for good.
  *Designed*, with the [API](cache.md).

Being small has a price. One computer does the work, so there is no failover, and a source is limited by what one machine can decode. A few
sources need Chrome or a reader for Access databases beside it. To publish, it needs an account with Hugging Face, which hosts
public datasets for free; a folder or an S3 bucket in its place is being built.

Reading the state register's row above from the public repository, with no index and no service, moved 1.5 MB. The unified record moved 2.5 MB, and such questions took
between seven seconds and a minute. That is fine for an analyst and too slow for a web page, which is what the API is for.

## Comparison

Other tools solve parts of this well. Two things differ: who works out the meaning, and what has to be kept running.

| Approach | Does well | Leaves to you |
|---|---|---|
| Data lake | keeps any file cheaply, and applies a schema [when it is read](https://ar5iv.labs.arxiv.org/html/2107.11152) | what the columns mean, and which records are the same thing |
| Connector platform, such as [Airbyte](https://docs.airbyte.com/platform/using-airbyte/schema-change-management) or [Fivetran](https://fivetran.com/docs/using-fivetran/features/schema-migration) | copies many business systems, and carries schema changes across | one model over all the sources; and to host Airbyte yourself, [a Kubernetes cluster](https://docs.airbyte.com/platform/enterprise-setup/implementation-guide), or a small one inside Docker |
| Orchestrator, such as [Dagster](https://docs.dagster.io/concepts/assets/asset-auto-execution) | decides which tables or partitions to make again | the code that makes them, and [three services that stay up](https://docs.dagster.io/deployment/overview) |
| Ontology platform, such as [Palantir Foundry](https://palantir.com/docs/foundry/learning-application-appdev-02/02) | one model that applications share | mapping the columns to it |

All of them are more mature than minetl, handle far more data, and come with support and access control. For a company's own
databases, use them. minetl is for many small public sources that nobody controls, where the mapping is the work and the evidence
matters.

## Evidence

What has been measured, on 29 December 2026:

| Question | Result |
|---|---|
| Can settings replace code for each source? | 375 sources of 117 publishers are read by 14 kinds of connector |
| Are column names enough to map by? | no: matching on names alone proposed 168 of 358 columns, and 98 were right |
| Do sources disagree? | 40,666 sites are in more than one source; 9% differ on something other than the kind of site |
| What does it take to run? | one 4-core desktop of 2017 with 16 GB; half of the 413 successful loads took under 14 seconds, and memory never passed 6.2 GB |
| Are incomplete answers noticed? | yes: a server that counted 2,802 rows and sent 1,281, with no error, was caught |

What has **not** been measured is the claim that matters most: that a model maps such sources more accurately, and for less work, than
the alternatives. minetl has not been compared with another product on the same data. The test that would settle it:

1. Take ten sources that no mapping has seen, and have two people map them by hand. That is the answer sheet.
2. Map them by names alone, by a model asked once, by minetl, and by a data engineer with an ordinary toolset.
3. Compare the share of columns mapped rightly, the share mapped wrongly, the hours of a person, and the cost.
4. Change a column in one source, and see which of them notice.

Until it is run, read the comparison above as a difference of design, not of results.

Next: [how](how.md) nine of these problems are answered, each with a worked example; the [concepts](concepts.md); or
[read the data](data.md).
