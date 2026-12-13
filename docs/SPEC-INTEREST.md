# Interest: ordering sites from most to least notable

**Status:** design, plus a data profile and an uncalibrated prototype
([research/interest-profile.md](research/interest-profile.md)). Nothing here drives the
product yet.

Sites should come most interesting first: large production, significant fields,
extensive underground workings, rich documentation, heritage; and last the trenches,
costeans, single pits and bare occurrence points. This is a statement about notability.
It is **not** value and not a prediction, and is labelled so wherever it appears.
Since D74 this notability order is one of several scales (section 0); sections 1 to 4
describe the `notable` scale.

## 0. Scales (owner direction, 2026-12-13, DECISIONS D74)

There is not one "interest". There are a few **scales**, each answering a different
question, each with its own tiers 1 to 5 plus `unranked`, its own confidence, and a plain
description of every tier that is shown wherever the tier is shown. A site has one tier per
scale; a reader picks the scale to sort, filter and colour by. Scales are config
(`catalog/models/scales.yaml`: id, label, question, tier descriptions, model file), so one
can be added without code.

| Scale | Question it answers | Evidence | Model |
|---|---|---|---|
| `workings` ("Workings") | Is there something substantial to see: underground workings such as shafts, adits and declines, of reasonable depth and extent? The scale for choosing sites for, say, a film about Queensland's abandoned mines | the features layer (A1.3: type, depth, count, remediation), site `working_type`, depth and extent parsed from text | `workings_v0` |
| `prospect` ("Prospective") | How strong is the recorded evidence of mineralisation worth a prospector's attention? | deposit size class, recorded production and resources, commodity, status; later the prospectivity model (SPEC-PROSPECTING) where it covers the site | `prospect_v0` |
| `notable` ("Notable") | How significant is the site as a matter of record and history? | sections 2 to 4 below, unchanged: size, production, era, documentation, corroboration, significance | `interest_v0` (to be renamed `notable_v0`) |

**Tier descriptions.** These are the texts shown to readers. Thresholds in square brackets
are hypotheses until calibrated (A2), Queensland first. The scale names and tier texts
below were approved by the owner on 2026-12-13.

`workings`
| Tier | Name | Description |
|---|---|---|
| 1 | Extensive underground | Several recorded underground openings (shafts, adits or declines) with real depth or extent [3 or more openings, or any opening of 30 m or more], not recorded as filled or capped |
| 2 | Substantial underground | At least one adit or decline, or a shaft of moderate depth [10 m or more], or several openings of unrecorded depth |
| 3 | Minor underground | A single shaft or adit, shallow or of unrecorded depth; or underground workings recorded only in words |
| 4 | Surface workings | Open cuts, pits, dumps, tailings, costeans and alluvial workings; nothing underground recorded |
| 5 | Nothing recorded to see | A prospect or occurrence point with no workings recorded, or workings recorded as fully remediated |
| unranked | Not enough information | The sources say nothing about workings here |

`prospect`
| Tier | Name | Description |
|---|---|---|
| 1 | Major recorded mineralisation | A large deposit class, a stated resource, or significant recorded production |
| 2 | Proven producer | Recorded production or a medium deposit class |
| 3 | Worked, unquantified | A mine that was worked, with no production or size recorded |
| 4 | Prospect | Mineralisation recorded and tested, never mined |
| 5 | Occurrence | A bare record that a mineral occurs |
| unranked | Not enough information | No class, production or status to judge from |

`notable`
| Tier | Name | Description |
|---|---|---|
| 1 | Landmark | Among the largest or most documented sites of its field: large production, long working life, several independent sources |
| 2 | Significant | A substantial mine with recorded production or size and good documentation |
| 3 | Established | A named, worked mine with some record |
| 4 | Minor | A small working with little record |
| 5 | Trace | A trench, costean, single pit or occurrence point |
| unranked | Not enough information | Too little is known to place it |

**Tier rules are expressions, and they are shown** (owner, 2026-12-13). Each tier of each
scale is defined by a declarative expression over the harmonised site record and its
linked features, written in CEL (Common Expression Language) or an equivalent small, safe
expression language, in `catalog/models/scales.yaml` beside the tier's name and
description. First matching tier wins, top down; a scale also declares which fields must
be known for a site to be ranked at all. For example, `workings` tier 1:

```
(workings.underground_openings >= 3 || workings.max_depth_m >= 30.0)
  && !workings.all_remediated
```

The expression is the single definition: the build evaluates it for every site, the tests
evaluate it on fixtures, and the site prints it. The A2 design chooses the evaluator after
a measured check (a CEL library in the build, or CEL compiled to DuckDB SQL for the bulk
pass), and fixes the variables an expression may use to named ontology terms and derived
inputs, so a rule can never reach a raw source field.

**Inferred inputs** (owner, 2026-12-13). A clause in a tier expression, combined with
`&&` or `||` like any other, may test an input produced by inference instead of a source
field: an embedding similarity (for example a site's text against a description of
"extensive underground workings", from Interlaken or an open embedding model), or an
answer extracted from the site's documents by the Claude API with retrieval. Such an
input is a named, stored value like the rest (`inferred.underground_extent`, with its
model, version, date, evidence reference and confidence), computed ahead of time and
cached per site, so evaluating a tier stays deterministic and repeatable. The routing
rules hold (D49, D53): cheap deterministic clauses narrow the candidates first, only the
remainder reaches a model, the cheapest capable model is used, the Claude API is limited
to tier-1 candidates under a spend cap, and each run records its funnel. The scale page
marks inferred clauses as inferred and shows how many sites each one decided.

**Analysis inputs** (owner, 2026-12-13). Results of per-site analysis are projected into
the same record as ontology-typed fields and can be used in a clause the same way:
from terrain and lidar (SPEC-ANALYSIS, task T9), for example `terrain.collapse_features`,
`terrain.dump_volume_m3`, `terrain.disturbed_area_m2`, `terrain.adit_candidates`; from
satellite and aerial imagery (SPEC-IMAGERY), for example `imagery.bare_ground_share`,
`imagery.structures_visible`, `imagery.last_clear_date`; and from the plans dataset
(SPEC-MAPS-DATASET), for example `plans.levels_mapped`. Each field is a term in the
ontology with a unit, a definition, the product and version it came from and a
confidence, so the scale page can show it beside source-recorded fields, and a site card
can show the image, hillshade or plan that a clause rested on. An input that has not been
computed for a site is unknown, never zero, and the analysis itself still runs in
interest order within the compute budget (section 3), so these inputs arrive for the
likeliest sites first and a tier can be refined as they do.

**An embedding for every site** (owner, 2026-12-13). So that any of these questions can
be asked by inference without a new pipeline each time, every site gets an embedding of a
canonical text rendering of its whole record: name and alternate names, kind, commodities,
status, working types, the features summary (openings by type, depths, remediation),
description, and, as they arrive, document extracts and analysis fields in words. This is
the `site_text_embeddings` table already specified (SPEC-HF section on derived tables,
task H5: one permissively licensed small model on the Actions runner's CPU, stamped with
model and version, the same input giving the same vector), brought forward to A2; image
and page embeddings follow with their layers. It is used three ways: (1) a **concept**
in `catalog/models/scales.yaml` is a short description ("extensive underground workings
with open adits or declines") embedded with the same model, and its similarity to a site
is an input a clause can test (`concept.extensive_underground >= 0.6`), with thresholds
calibrated like any other; (2) retrieval, to pick the candidates and the passages that go
to a model when a clause needs an extracted answer; (3) similar sites on the site card.
All of it is computed at build and shipped as files: there is no query service (D61). A
new question is a new concept line in config and a rebuild.

**Scale pages.** Each scale has a static page in the data section
(`/dossier-ama-data-scale-workings`, generated at build like the ontology pages) that
shows the rules against the data, in the drksci figure style (D68): the tiers as a ladder
with name, description, the expression and the count of sites in each; for each input the
expression uses, its distribution across sites with the thresholds marked; which ontology
terms and which sources feed each input, with coverage per source and region; how many
sites are `unranked` and which missing input caused it; and example sites per tier. A
site card shows the tier, its description and the clause that placed it there.

**Values come with provenance and confidence** (SPEC-UOD, D77). An expression may read an
attribute's value, its provenance and its confidence (`depth_m.confidence >= 0.5`,
`depth_m.provenance == "source"`), and an unknown input is never treated as zero.

**What every scale shares.** Deterministic rules over harmonised terms (SPEC-ONTOLOGY once
A1.4 lands), parameters versioned, unknown is never zero (section 2), each component's
contribution on the site card, calibration on a labelled sample per scale. Gold gains, per
scale, `<scale>_tier`, `<scale>_score`, `<scale>_confidence` (additive columns).

**What the `workings` scale is not.** It describes what the records say exists. It says
nothing about whether a place is safe, stable, legal to enter or open to the public, and
the interface says so beside the tier. Abandoned workings are dangerous. The
responsible-indexing rules stand: individual shafts and openings get no page or permalink
and the scale never publishes more about an opening's position than the rules allow; it
is a property of the site. A working recorded as filled or capped lowers the tier.

**Which scale drives what** (replaces "tier" in section 3): default list order and map
priority follow the scale the reader chose, `notable` when none is chosen; the order of
expensive per-site work and page indexing follow the best tier across scales.

## 1. What the data supports today

Four states carry a size or significance class; Western Australia and New South Wales,
the two largest sources, carry none, and no source has heritage, artefact or document
links. So a national interest order is only partly possible now, and the first work is
data, not scoring.

## 2. Model: `interest_v0`

Deterministic, versioned and carded like the prospectivity model. Parameters in
`catalog/models/interest_v0.yaml`, each with a status of `hypothesis` until calibrated.

**Vocabulary.** Every category the rules refer to is a term in the universe of
discourse (`catalog/ontology/`, SPEC section 6.3), carried over from Quinten's
harmonised ontology: `site_kind`, `size_class` with its basis, `working_type` in its
seven groups, `mining_era`, `commodity`. The rules are written against those terms, so
a source is ranked as soon as its values are harmonised, with no per-source rule.

**New silver columns** (a sanctioned schema change, task I1): `size_class` (1 to 5),
`size_class_raw`, `size_basis` (`significance | deposit | mine`, because the sources
grade different things), `production_raw`, `depth_m`, `extent_raw`, and `site_kind`
(`mine | deposit | prospect | occurrence | infrastructure | other`).

| Component | Evidence | Note |
|---|---|---|
| `size` | `size_class`, on a five-step ladder mapped per source | the mapping between scales is a reviewed judgement |
| `production` | recorded production, tonnage where a source gives it | |
| `workings` | by `working_type` group: underground extraction and access rank above surface workings; within surface workings, open pits above trenches, costeans, pits and fossicking; depth and extent add to it | parsed from free text where needed, with the raw kept |
| `era` | `mining_era` from the years worked | older and longer-worked fields rank higher; a hypothesis until calibrated |
| `documentation` | description length, alternate names, references, later documents | |
| `corroboration` | number of independent sources; national listing | |
| `significance` | heritage listing, named field, famous finds | no data yet: weight 0 until a source exists |
| penalties | `site_kind` of occurrence, prospect, infrastructure or other; unnamed | infrastructure is excluded from the ranking altogether |

**Unknown is not zero and is not averaged away.** The score is the sum of the
components that are known; `interest_confidence` is the share of weight that was known.
A site gets a tier only if its confidence passes a floor; otherwise its tier is
`unranked` and it sorts after the ranked sites, by name. This is the correction the
prototype showed to be necessary.

**Tiers** 1 to 5 plus `unranked`, with thresholds set in calibration.

**Calibration** (task I2): a sample of about 100 sites across states, labelled into
tiers by a person or with a cited source per label, committed as
`catalog/models/interest_v0_sample.csv`; report agreement; adjust weights on half and
report on the other half.

Each component's contribution is on the site card.

## 3. What it drives

| Behaviour | Rule |
|---|---|
| Default list order and search ranking | tier, then score, then name; `unranked` last |
| Map | symbol size and label priority by tier; which points survive clustering and thinning at low zoom |
| Order of expensive per-site work | terrain, hydrology, imagery, 3D ladder and document extraction run tier 1 first, within the compute budget |
| Pages and sitemaps | tiers 1 to 3 are indexable first; tier 5 and `unranked` pages exist but are `noindex` and out of the sitemap until they have something to say |
| Maps and books | which sites are named and described |

## 4. Limits

- Interest never overrides the responsible-indexing rules (SPEC-PERMALINKS section 4):
  a hidden or coarsened place stays hidden however interesting; individual shafts and
  openings still get no page.
- It is shown as "interest" with its confidence, never as a rating of value or of the
  chance of finding anything.
- Until Western Australia and New South Wales have a size or production source, their
  sites are mostly `unranked`, and the interface says why.

## 5. Tasks

In DELEGATION.md as I1 to I4.
