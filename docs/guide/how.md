# How

Nine problems that turn up wherever data from many publishers meets maps and AI, and how minetl answers each.

The subject here is old mines. It could be tree cover, land parcels, bridges or air quality: many agencies, each with its own words, its own map
and its own gaps. Mary Kathleen and Coolum Reef, the mines in the examples, are real, and so are their records. Results are marked as
*measured*; other figures are illustrations.

| Case | Also known as | State |
|---|---|---|
| [Vocabulary](#vocabulary) | schema matching, controlled vocabulary | designed, being built |
| [Identity](#identity) | entity resolution, record linkage, conflation | a first version; the new one is designed |
| [Conflict](#conflict) | data fusion, survivorship | a first version; the new one is designed |
| [Gaps](#gaps) | enrichment, structured extraction, OCR | designed |
| [Trust](#trust) | evaluation, guardrails, human in the loop | designed |

| [Budget](#budget) | quotas, model cascade | designed |
| [Change](#change) | incremental processing, memoisation | built |
| [Silence](#silence) | completeness checks, silent data loss | built |
| [Lineage](#lineage) | data lineage, provenance, reproducibility | built |

## Vocabulary

**Five agencies record the depth of a mine, in five columns and four languages.** A sixth column has the same word in its name and means something
else.

<!-- figure: vocabulary -->

An AI model reads a profile of every column (its name, the publisher's description, its unit, its commonest values) and proposes which mean the
same thing. Open standards are laid beside it. The vocabulary is worked out from the data, not written first and forced on it.

*Measured:* comparing names alone was right for 98 of the 168 columns it proposed. That is why the values and the units are shown too.
[How it works](ontology.md#vocabulary)

## Identity

**Two registers list what may be the same place.** They share no number, and the points are 144 m apart.

<!-- figure: matching -->

Distance and name are weighed by rules that give the same answer every time and can be read. A pair that was considered and rejected is
kept with its reason, so nobody has to wonder why two points were not joined.

*Measured* in a trial of the new design: 163,682 records from 14 Australian sources became 145,234 sites, none wider than 1 km. The version published
today has 142,061. [How it works](match.md)

## Conflict

**A department's map service says rare earths. Its own database says uranium. The map can show one.**

<!-- figure: choice -->

One stated order decides, the same for every kind of thing. What a publisher states comes before what a model reads, however sure the model is.
Nothing is averaged and nothing is thrown away: the other answers stay beside the one that is shown.
The version published today goes by a fixed order of sources instead, and shows rare earths. [How it works](match.md#values)

## Gaps

**No register gives the depth of Coolum Reef, a gold mine. A report of 2003 does, in a table on page 5.** Reading every report to find such a line would cost far more than
it is worth.

<!-- figure: polyfill -->

A rule says which records are worth the effort. Each step is tried only when the cheaper one before it found nothing, and the value says how it was found.
[How it works](polyfill.md#evidence)

## Trust

**A model's answer sounds as sure when it is wrong.** So no answer goes live because a model gave it.

<!-- figure: adaptation -->

Two looks have to agree, and the second is not shown the first. The change is then built to one side and measured against what is live. If it stays inside set
bounds (nothing lost, and few shown values changed) it is applied without a person. Otherwise it waits. A person is asked about three things only: money, safety, and anything
someone has pinned.

A proposer's changes are used only while it is right 95 times in 100 on a held-out evaluation set: mappings that people wrote and it
was not shown.
[How it works](ontology.md#adaptation)

## Budget

**"Read the reports" can mean a minute's work or a month's.** It should be known which before it starts.

<!-- figure: budget -->

Most of the work was already done, or is the same file twice. Both are taken off first. Each file that is left has a
budget, so the whole is a sum and not a guess. [How it works](polyfill.md#budget)

## Change

**One row of 40,000 changed. Doing everything again would hide that, and load a public server for nothing.**

<!-- figure: pages -->

Each step is remembered by a hash of what went into it, and runs again only when that differs. Where a publisher gives a date or a
marker that can be trusted, a small request or two is enough to know that nothing changed. A run that is killed goes on from where it was,
because what is left to do is always worked out from what is there. [CocoIndex](https://cocoindex.io) remembers the steps
after the download; minetl keeps the publishers' markers.
[How it works](pull.md#deduplication)

## Silence

**The worst failure looks like success.** The server answers "OK", and rows are missing.

<!-- figure: silence -->

The count is compared with what was asked for, and a short page of an ArcGIS server
is asked for in halves until the rows that do not come are cornered. A fetch that
is still short does not replace good data. This was built after a live server did it: 1,281 rows came of the 2,802 it counted. A plain file
has no count to compare with, so there only a loss of more than half its bytes is noticed.
[How it works](read.md#recovery)

## Lineage

**"Where does this number come from?" should have an answer, for any number on the map.**

<!-- figure: trace -->

The bytes are kept as they were served, under their own hash, and everything else is made from them. So any table can be made again, and any
value can be followed back to the agency that said it. [How it works](concepts.md#layers)

Next: [concepts](concepts.md) for why it is built this way, or [architecture](architecture.md) for the parts.
