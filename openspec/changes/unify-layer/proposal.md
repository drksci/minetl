# Proposal

**Status: proposed. Not approved. Nothing here may be built.** The design is to be attacked by a review, then read by
the owner on its public page, [`docs/guide/unify.md`](../../../docs/guide/unify.md). Approval is recorded here.

## Why

The owner approved the source layer only (2026-12-24). The layer above it was built early, without approval, and is
held. The owner, 2026-12-28: "plan the harmonisation / uod / ontology / auto mapping stuff we've already covered but
come up with an equally robust etc approach", and "can we publish the docs for it first for me to review". Earlier:
the layer is to be "even more egant and buaetifully designed" than what was discussed, and is not built "until that
verbati, / comprehensive side by side review is done, adversarially reviewed". The same day the owner added that the
vocabulary and mappings should adapt by themselves ("'just works' via ai"), and asked "what about blob sources /
stores too i.e. documents etc".

The comparison ([comparison.md](comparison.md), [review.md](review.md)) found that what is built departs from what was
asked in 25 places. [design.md](design.md) answers every one, and every other statement of the owner that bears on
the layer (its section 17).

## What Changes

- **One shape.** A mapping, a statement and a link are each a row that says one thing, who says it and how sure. One
  written order chooses what is shown. Corrections, proposals, documents and disagreements are cases of it.
- **One vocabulary file** in LinkML replaces three attribute lists and 32 vocabulary files.
- **Mappings are rows**, run as DuckDB queries. Every column of every table has a row.
- **Mappings and vocabulary grow by themselves:** rules and a model propose, a trial decides, additions only.
- **Ids are record ids.** `member` replaces aliases and the carrying forward of old ids.
- **Documents** are things; their files are bytes by SHA-256; what is read out of them is statements with page and box.
- **Rules** decide what is filled; a reconciler with no queue does it.
- **Execution** by table and by area in CocoIndex, whole files, one commit a run.
- This change takes over `mapping-as-built` and `errata-application`, and gives `s4-document-text`, `s5-links` and
  `s6-document-layout` their shape. They are closed or re-based when this one is approved (tasks, milestone 0).

**Out of scope:** any deploy or cutover; paid storage; the inference layer's own questions (D180); consumers.

## Milestones

Each stands on its own and is shown by commands on pinned data. Nothing starts before approval.

| | Shows | Time target | Implementer | Reviewer |
|---|---|---|---|---|
| 0 | the experiments E1 to E6 settle what is unsure; ADRs written | 2 days | Sonnet | Opus |
| 1 | the vocabulary in one file; names generated; schema page from it | 2 days | Sonnet | Opus |
| 2 | two sources (`au_qld_minocc`, `cz_cgs_dulni_dila`) mapped by rows; golden records; coverage total | 3 days | Sonnet | Opus |
| 3 | records joined into sites; `member`, `link`; golden pairs measured | 3 days | Sonnet | Opus |
| 4 | the choice; kinds' tables and `cell`; errata applied; all 38 mappings; parity with the frozen edition | 4 days | Sonnet | Opus |
| 5 | adaptation with the free proposers; the trial; measured precision | 3 days | Sonnet | Opus |
| 6 | adaptation by a model, under a rule and a cap (needs question 2) | 2 days | Sonnet | Opus |
| 7 | documents: `blob`, `document`, `piece`, links, statements with page and box | 4 days | Sonnet | Opus |
| 8 | rules and the reconciler for unify's own fills | 2 days | Sonnet | Opus |

**Success criteria** (each a command with a time limit, on the pinned store of the iMac):

- `python -m minetl.runner unify --only au_qld_minocc,cz_cgs_dulni_dila` ends in under 2 minutes and prints `not understood: 0 columns without a row`; a second run prints `0 tables mapped, 0 areas chosen` in under 20 seconds.
- `pytest tests/minetl/rebuild/unify -q` passes in under 60 seconds with no network: a golden record for each mapping, the golden pairs.
- `python -m minetl.runner unify --compare-edition 13` prints `unexplained differences: 0`.
- A killed run (`kill -9` in the choose step), then a run: the published commit is whole, and the second run finishes the work.
- Changing one code row redoes only the tables whose mapping names that column (shown by the run row's counts).

## Capabilities

### New Capabilities

- `unify`: vocabulary, mapping, adaptation, matching, values, documents, rules, execution and checks of the layer.

### Modified Capabilities

- `errata`: an erratum may be about a column; errata are applied.
- `naming-and-contracts`: `origin` gains `curated`; `missing` gains `unknown`.

## Impact

- **Files this change may touch when built:** `catalog/ontology/**`, `catalog/mappings/**`, `catalog/crosswalks/**`,
  `catalog/model/**` (deleted), `catalog/rules.yaml`, `src/minetl/unify/**` (new), `src/minetl/contracts/**`,
  `src/minetl/producers/**`, `src/minetl/runner/{run,compact,errata,publish_facets,cards}.py`,
  `src/minetl/sources/{harmonise,statements,features,crosswalk}.py` and `src/minetl/registry/**` (deleted at the
  cutover), `tests/minetl/rebuild/unify/**`, `docs/guide/**`, `docs/minetl/rebuild/{GLOSSARY,NAMING,OPERATING}.md`,
  `docs/minetl/rebuild/adr/**`, `docs/COSTS.md`. **Now, as a proposal:** this folder, `docs/guide/{unify,README,roadmap,policies}.md`,
  `site/scripts/pages.mjs`, `.agents/skills/minetl-docs/SKILL.md`.
- **Owner decisions touched:** "the current ontology is the facet schema" (kept in content); the scope of 2026-12-24
  and D180 (this is the gate); D118 (superseded by D174, to be marked); D163, D174, D176, D177 (kept); the rules of
  2026-12-22 (one part dropped: question 3); the inference design's C4 and C6 (used).
- **PLAN.md section 17:** the rows on the mapping layer, the Parquet target and entity resolution are answered by
  design sections 4, 10 and 6; they are edited when this change is approved.
- **Questions for the owner:** four, in design section 18. Money is one of them: nothing is spent before the answer.
