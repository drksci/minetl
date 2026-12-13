# Interest profile: what the data can say about how notable a site is

Profiled on 2026-12-13 from the committed data (117,232 source rows, 115,997 gold
sites). The prototype script is [prototypes/interest_tiers.py](prototypes/interest_tiers.py);
it is an analysis, not part of the pipeline, and its tiers are not calibrated.

## 1. Which signals exist, per source

Share of rows where the field is present (silver), and the source's own size field
where it has one (bronze, not yet mapped to silver).

| Source | Rows | Name | Status | Working type | Commodity | Production flag | Description | Alternate names | Own size or significance field |
|---|---|---|---|---|---|---|---|---|---|
| SA | 8,801 | 100% | 99% | 63% | yes | known for all; yes for 26% | 99% | 65% | `size_type_value`: World-wide 3, Significant to Australia 10, Significant to SA 59, Locally significant 813, Low 7,871 |
| QLD | 21,380 | 100% | 100% | raw only | yes | none | 6% | none | `deposit_size`: Giant 8, Large 171, Medium 330, Small 722, Very small 19,896; `work_extent` is free text (present for 55%) |
| NT | 3,461 | 100% | 100% | 34% | yes | none (a production comment field exists) | 18% | none | `OCCUR_SIZE`: Large 23, Medium 174, Small 268, Occurrence only 2,884 |
| VIC | 18,794 | 100% | none | raw 57% | not mapped | `prod` and `depth` fields exist, not mapped | none | none | `size_cat`: Major 50, Intermediate 351, Minor 3,828, Unknown 14,565 |
| WA | 48,589 | 100% | 100% | raw only | yes | none | none | none | **none**. `site_type_`: Mine 24,020, Prospect 6,745, Infrastructure 6,109, Occurrence 4,787, Deposit 3,646, Other 1,849, Target 1,427 |
| NSW | 13,811 | 85% | 77% | none | not mapped | none | none | none | **none** (the layer has nine fields) |
| Federal | 2,553 | 100% | 100% | none | raw only | none | none | none | none, but being listed nationally is itself a signal |

Findings:

- **Size exists for four states and is missing for the two largest.** Western Australia
  and New South Wales have no size, production or documentation field in the layers
  ingested, so within those states almost nothing separates a major mine from a
  costean. Better sources exist and are not yet ingested (WA production and resource
  tables in the bulk download; the NSW mineral occurrence layer).
- **The scales are not the same thing.** SA grades significance, QLD and NT grade
  deposit size, VIC grades the mine. They can be put on one five-step ladder, but that
  is a judgement to be reviewed, not a fact.
- **About 14,100 Western Australian rows are not mine sites at all**: infrastructure,
  dumps, tailings facilities, processing plants, drillholes, targets. They belong in the
  features layer or out of the default view.
- **Corroboration is sparse**: 1,235 sites have a second source (the federal layer).
- **No heritage listing, no artefact record and no document link** is in any ingested
  layer. Those signals need new sources.
- Site type detail is richest in QLD free text (`work_extent`: "15 DEEP", "100 LONG")
  and VIC (`depth`), neither parsed yet.

## 2. A first attempt, and what it showed

The prototype puts the four size fields on one ladder and adds national listing,
recorded production, underground working and documentation, averaging over the
components that are known for a site.

| Region | Sites | Tier 1 | Tier 2 | Tier 3 | Tier 4 | Tier 5 | Share of the score's weight that was known |
|---|---|---|---|---|---|---|---|
| SA | 8,801 | 33 | 205 | 2,153 | 109 | 6,301 | 0.96 |
| QLD | 21,380 | 40 | 329 | 406 | 0 | 20,605 | 0.74 |
| NT | 3,461 | 13 | 53 | 221 | 0 | 3,174 | 0.77 |
| VIC | 18,794 | 28 | 67 | 334 | 3,798 | 14,567 | 0.40 |
| NSW | 13,654 | 75 | 0 | 0 | 0 | 13,579 | 0.30 |
| WA | 48,589 | 599 | 0 | 0 | 0 | 47,990 | 0.30 |
| Federal only, no region | 1,227 | 1,227 | 0 | 0 | 0 | 0 | 0.30 |
| Outside Australia | 91 | 91 | 0 | 0 | 0 | 0 | 0.30 |
| **All** | **115,997** | **2,106** | **654** | **3,114** | **3,907** | **106,216** | |

Where size is known the ranking looks right: the top of the list is Olympic Dam,
Cannington, Century, George Fisher, Mount Morgan, Ernest Henry. Where it is not, the
result is an artefact: averaging over known components makes every nationally listed
site in WA, NSW and the federal-only rows tier 1 on a single signal, and leaves
everything else in tier 5. **These tiers must not drive anything yet.** The lesson for
the model: unknown must lower confidence, not be averaged away, and a tier needs a
minimum amount of evidence.

Not done: the hand-labelled sample of about 100 sites and the agreement measure. A
sample labelled from names by a language model would not be evidence; it needs a person,
or at least documented sources per label.
