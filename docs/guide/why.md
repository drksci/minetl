# Why

Public records about one place are spread over many agencies, and share no format, no vocabulary and no identifiers. minetl makes them one
dataset, and keeps the evidence for every value. It does this without a data platform: one program, on one ordinary computer, that
leaves open files behind.

## Problem

Here is one real mine, Mary Kathleen in Queensland, Australia, in three official registers:

<!-- figure: problem -->

Nothing here is broken. Each register is reasonable by itself. Together they are **heterogeneous**: other names for the same column,
other words for the same state, numbers inside text, no shared identifier, and answers that differ.

It does not get better with more sources. In 522 source tables that minetl holds, there are about 5,000 different column names (capitals aside), and **78% of
them occur in one source only**. No schema written beforehand would have fitted them, and mapping them by hand does not keep up.

So a simple question ("how deep is this mine, and who says so?") turns into research, and the same question across a country is rarely
asked at all. The data is public. It is not usable together.

## Footprint

A data platform usually means services that stay up, and people who keep them up. minetl starts, works and exits.

<!-- figure: footprint -->

What it leaves behind is Parquet files, which DuckDB, pandas, Spark or a browser can read. Each response is stored once, under the hash of its
bytes. Each source has files of its own, so a change to one rewrites nothing else.

Being small has a price. One computer does the work, so there is no failover. Reading one record straight from the files takes seconds, which suits
an analyst and not a web page; that is what the [API](api/read.md) is for.

## Comparison

Three common ways to do this job, beside minetl:

<!-- figure: versus -->

FTE (full-time equivalent) is staff time, with 1 as one person. Those figures are our estimates for about ten sources in steady use, not measurements. The rest is from each product's own documentation, with links for the numbers and the terms, and for minetl from its runs in December 2026. *Planned* means designed and not built.

The others are far more mature, handle far more data, and come with support and access control. For a company's own databases, use them. minetl
is for many small public sources that nobody controls. It has not been run against them on the same data, so this compares designs, not results.

Next: [how](how.md) nine such problems are answered, each with a worked example; the
[examples](examples.md), to run yourself; or the [concepts](concepts.md).
