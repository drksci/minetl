# Concepts

Why minetl exists, what it does differently from the usual data pipeline, and what that is worth to someone who uses the result.

## Problem

Governments keep records of mines, and many now publish them. But a record of one mine is rarely in
one place. A geological survey lists it as a mineral occurrence, a mining agency as a lease, and
its depth may only be stated in a scanned report. Each agency has its own server, format, coordinate system, column names and language.
Their records disagree, and all of them have gaps.

So a simple question ("how deep is this mine, and who says so?") turns into a research project, and the same question across a country
is rarely asked at all. The data is public. It is not usable together.

## Uses

minetl makes one dataset of these records and publishes it as open files. What that makes possible:

| Reader | Can |
|---|---|
| A map or search application | show one record for each site, with the publisher of every value beside it |
| An analyst | ask one question of every publisher at once, in SQL, with no account and no server |
| A team comparing official records with what else is known, such as satellite imagery | start from one clean layer of sites, and still reach the original record when the two differ |
| A researcher, or an auditor | name a commit, and get the same answer next year |
| A team building AI on public records | use values that carry their evidence: the page, the quote, the model that read it |

One thing the data is never for: deciding whether a place can be visited. Old mine workings are dangerous, and a record says nothing
about access.

## Approach

Most pipelines for this kind of problem are built the same way, and fail the same way. minetl makes five choices differently.

<!-- figure: difference -->

**A connector for each protocol, not a script for each source.** Hundreds of sources are served by a handful of protocols, such as
ArcGIS REST, WFS and CKAN. The code knows protocols. A source is a few lines of settings, so adding one needs no release, and a fix
to one connector mends every source that uses it.

**The bytes, exactly as served.** A cleaned copy is only as good as the cleaning, and cannot be checked once the original is gone.
minetl stores every response unchanged, named by its hash (content addressing), and makes every table from that copy. A better parser
or a changed schema means making the tables again, not asking the publisher again. Nothing is migrated.

**Only what changed.** Publishers' servers are slow and shared. Each step is remembered by a hash of its inputs and runs again only
when they differ (incremental processing), so where a publisher
says when its data last changed, a quiet week costs one small request. A run that is killed goes on where it stopped.

**A vocabulary worked out from the data.** A schema written first reflects what its author expected, and every source that does not
fit loses something. Here the shared vocabulary is derived from the columns that exist, laid beside the open standards. An AI model
proposes what a column means, and a measured trial, not the model's confidence, decides whether the proposal goes live. *Designed,
being built.*

**Every answer, and one stated order.** When two publishers disagree, merging them into one value destroys the evidence. minetl keeps
each statement, shows one value by a rule that can be read, and lets every value be followed back to its publisher (lineage).
*A first version is published; the full design is being built.*

## Layers

The choices lead to two layers. The lower one holds facts as they were published, and never changes them. The upper one holds
everything minetl adds, in tables of its own that point back.

| | Source | Unify |
|---|---|---|
| Holds | what each publisher served, and tables of it | the same facts in one vocabulary |
| Words and units | the publisher's own | shared by all |
| One mine in three registers | three rows, in three tables | one site, with what each register said |
| Changes a value | never | converts it, in a table of its own, and names the source |
| Dataset | [`minetl-source`](https://huggingface.co/datasets/drksci/minetl-source) | [`minetl-facets`](https://huggingface.co/datasets/drksci/minetl-facets) |
| State | built | a first version is published; the [design](unify.md) is being built |

Use the source layer for one publisher's data as it is, and the unify layer to ask one question of them all.

A third layer is designed and not built: [serve](serve.md) would answer a question about one site or one area over HTTP, from
those same tables, for applications that cannot scan a table for every view. Until it exists, the files are read directly.

In the unify layer, a **mapping** says what each publisher's column means in the shared vocabulary. This is schema mapping, kept as
rows of data and not as code:

<!-- figure: mapping -->

Records of the same mine then become one **site** (entity resolution). Where sources disagree, each answer is kept:

<!-- figure: unify -->

## Trace

Because nothing is overwritten on the way up, any unified value can be followed down again: to the statement, the mapping, the
publisher's row, and the bytes they sent.

<!-- figure: trace -->

Next: the nine [problems](cases.md) this answers, each with a worked example; how to [read the data](data.md); or the
[architecture](architecture.md).
