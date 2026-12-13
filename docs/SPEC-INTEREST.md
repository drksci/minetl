# Interest: ordering sites from most to least notable

**Status:** design, plus a data profile and an uncalibrated prototype
([research/interest-profile.md](research/interest-profile.md)). Nothing here drives the
product yet.

Sites should come most interesting first: large production, significant fields,
extensive underground workings, rich documentation, heritage; and last the trenches,
costeans, single pits and bare occurrence points. This is a statement about notability.
It is **not** prospectivity and not value, and is labelled so wherever it appears.

## 1. What the data supports today

Four states carry a size or significance class; Western Australia and New South Wales,
the two largest sources, carry none, and no source has heritage, artefact or document
links. So a national interest order is only partly possible now, and the first work is
data, not scoring.

## 2. Model: `interest_v0`

Deterministic, versioned and carded like the prospectivity model. Parameters in
`catalog/models/interest_v0.yaml`, each with a status of `hypothesis` until calibrated.

**New silver columns** (a sanctioned schema change, task I1): `size_class` (1 to 5),
`size_class_raw`, `size_basis` (`significance | deposit | mine`, because the sources
grade different things), `production_raw`, `depth_m`, `extent_raw`, and `site_kind`
(`mine | deposit | prospect | occurrence | infrastructure | other`).

| Component | Evidence | Note |
|---|---|---|
| `size` | `size_class`, on a five-step ladder mapped per source | the mapping between scales is a reviewed judgement |
| `production` | recorded production, tonnage where a source gives it | |
| `workings` | underground, depth and extent over open cut, over pits and trenches | parsed from free text where needed, with the raw kept |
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
