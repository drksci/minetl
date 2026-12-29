# Cases

Nine problems that turn up wherever data from many publishers meets maps and AI, and how minetl answers each.

The subject here is old mines. It could be tree cover, land parcels, bridges or air quality: many agencies, each with its own words, its own map
and its own gaps. Oak Hill, the mine in the examples, is made up, and so are its figures. Measured results are marked as measured.

| Case | Also known as | State |
|---|---|---|
| [Vocabulary](#vocabulary) | schema matching, controlled vocabulary | designed, being built |
| [Identity](#identity) | entity resolution, record linkage, conflation | a first version; the new one is designed |
| [Conflict](#conflict) | data fusion, survivorship | a first version; the new one is designed |
| [Gaps](#gaps) | enrichment, structured extraction, OCR | designed |
| [Trust](#trust) | evaluation, guardrails, human in the loop | designed, being built |
| [Change](#change) | incremental processing, memoisation | built |
| [Cost](#cost) | cost control, model cascade | designed |
| [Silence](#silence) | completeness checks, silent data loss | built |
| [Lineage](#lineage) | data lineage, provenance, reproducibility | built for sources; designed for unified values |

## Vocabulary

**Five agencies record the depth of a mine, in five columns and four languages.** A sixth column has the same word in its name and means something
else.

<!-- figure: vocabulary -->

An AI model reads a profile of every column (its name, the publisher's description, its unit, its commonest values) and proposes which mean the
same thing. Open standards are laid beside it. The vocabulary is worked out from the data, not written first and forced on it.

*Measured:* comparing names alone was right for 98 of the 168 columns it proposed. That is why the values and the units are shown too.
[How it works](unify.md#vocabulary)

## Identity

**Two registers list what may be the same place.** They share no number, the points are 40 m apart, and the names are not quite the same.

<!-- figure: matching -->

Distance and name are weighed by rules that give the same answer every time and can be read. A pair that was considered and rejected is
kept with its reason, so nobody has to wonder why two points were not joined.

*Measured:* 163,682 real records from 14 lists became 145,234 sites, none wider than 1 km. [How it works](unify.md#matching)

## Conflict

**The register says 45 m. The survey says 36.6 m. The map can show one.**

<!-- figure: choice -->

One stated order decides, the same for every kind of thing. What a publisher states comes before what a model reads, however sure the model is.
Nothing is averaged and nothing is thrown away: the other answers stay beside the one that is shown. [How it works](unify.md#values)

## Gaps

**No register has the depth, but it may be in a scanned report from 1931.** Reading every report to find out would cost far more than it is worth.

<!-- figure: polyfill -->

A rule says which records are worth the effort. Each step is tried only when the cheaper one before it found nothing, and the value says how it was found.
[How it works](loading.md#polyfill)

## Trust

**A model's answer sounds as sure when it is wrong.** So no answer goes live because a model gave it.

<!-- figure: adaptation -->

Two looks have to agree, and the second is not shown the first. The change is then built to one side and measured against what is live. Inside
the bounds it is applied without a person; outside them it waits. A person is asked about three things only: money, safety, and anything
someone has pinned.

A proposer's changes are used only while it is right 95 times in 100 on a held-out evaluation set: mappings that people wrote and it
was not shown.
[How it works](unify.md#adaptation)

## Change

**One row of 40,000 changed. Doing everything again would hide that, and load a public server for nothing.**

<!-- figure: sync -->

Each step is remembered by a hash of what went into it, and runs again only when that differs. The publisher is polled with one small
request; nothing is pushed to us, so this is incremental processing and not change data capture. A run that is killed goes on from where it was,
because what is left to do is always worked out from what is there. [CocoIndex](https://cocoindex.io) does the remembering.
[How it works](loading.md#deduplication)

## Cost

**"Read the reports" can mean cents, or thousands of dollars.** It should be known which before it starts.

<!-- figure: cost -->

Most of a bill goes on work that was already done, or that something cheaper could do. Both are taken off first. What is left is priced, and each
paid call is set aside against the limit before it is made. [How it works](loading.md#preflight)

## Silence

**The worst failure looks like success.** The server answers "OK", and rows are missing.

<!-- figure: silence -->

The count is compared with what was asked for, and a short page is asked for in halves until the rows that do not come are cornered. A fetch that
is still short, or far smaller than the last, never replaces good data. This was built after a live server did it.
[How it works](fetching.md#recovery)

## Lineage

**"Where does this number come from?" should take seconds, for any number on the map.**

<!-- figure: trace -->

The bytes are kept as they were served, under their own hash, and everything else is made from them. So any table can be made again, and any
value can be followed back to the agency that said it. [How it works](concepts.md#trace)

## Stack

| Need | Used | Why it fits |
|---|---|---|
| Remember what was done | [CocoIndex](https://cocoindex.io) | a change redoes only what depends on it |
| Tables, and questions of them | Parquet, GeoParquet, DuckDB | open, and read over the web with no server |
| Storage that anyone can read | Hugging Face datasets | a commit is a version, and reading is free |
| AI | Claude, behind one small interface | the model is a setting; every answer is stored, so none is paid for twice (being built) |
| Requirements before code | [OpenSpec](https://openspec.dev) | each promise has a scenario that says when it is kept |

Next: [concepts](concepts.md) for why it is built this way, or [architecture](architecture.md) for the parts.
