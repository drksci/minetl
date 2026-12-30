# Proposal

**Status: approved by the owner on 2026-12-28** ("go"), after reading `docs/guide/unify.md`. Built milestone by
milestone, in the order below; the deploy and the cutover stay the owner's.

| Asked | Answer |
|---|---|
| Who works out the vocabulary and the mappings | An AI model, for all of the layer. The owner, the same day: "ai has to be used for mappings / ontolgoy etc -- all of that layer -- do it yourself first but include relevant provider / anthropic sdk settings". So the model is the proposer from the first milestone, and rules only give it evidence and check it. The first answers are made by Claude in a Claude Code session, at no API cost, and recorded like any other. The same questions can be sent through the Anthropic SDK, by settings |
| Money for a model | Nothing for the session. Through the API: a test of about 5 US dollars and one cheap run, up to 25 dollars once. The stronger model needs a new yes, with the test's figures |
| Rows with about 440 lines of our own for mappings: the query writer, the loader and check of the file, the column check and `map_table` | Yes, agreed 2026-12-29 after milestone 0 measured it (first answered at "about 200") |
| A rule without `trigger` | Yes: scope, fields, mode, limit |
| Changes by the loop go live without approval, inside the bounds | Accepted |
| Every site id changes form once, at the cutover, with no table of old ids | Accepted |

## Why

The owner approved the source layer only (2026-12-24). The layer above it was built early, without approval, and is
held. The owner, 2026-12-28: "plan the harmonisation / uod / ontology / auto mapping stuff we've already covered but
come up with an equally robust etc approach", and "can we publish the docs for it first for me to review". Earlier:
the layer is to be "even more egant and buaetifully designed" than what was discussed, and is not built "until that
verbati, / comprehensive side by side review is done, adversarially reviewed". The same day the owner added that the
vocabulary and mappings should adapt by themselves ("'just works' via ai"), and asked "what about blob sources /
stores too i.e. documents etc".

After the review the owner named what the layer is measured against: "true north i.e. automated adaptive / 'golden'
(i.e. ai inferred best use of standards / commonality) for ontology / mappings".

The comparison ([comparison.md](comparison.md), [review.md](review.md)) found that what is built departs from what was
asked in 25 places. [design.md](design.md) answers every one, and every other statement of the owner that bears on
the layer (its section 17).

## What Changes

- **One shape.** A mapping, a statement and a link are each a row that says one thing, who says it and how sure. One
  written order chooses what is shown. Corrections, proposals, documents and disagreements are cases of it.
- **The vocabulary is worked out** (`derive`) from every source's columns, codes and descriptions and from the
  standards, with evidence and published measures of how good it is. Today's lists are one input.
- **It keeps itself up to date.** One loop finds what has no meaning, proposes, tries the proposal to one side, applies
  it whole, and undoes it when a later check fails. It may add, rename, merge, split and restructure, inside bounds.
  A person is asked only for money, for terms of access and safety, and for what is pinned.
- **It explains each change.** Every change is a row of `change`, with its reason, evidence, trial figures and author.
  The changelog and a weekly digest are views of it.
- **Mappings are rows** that say what each column means, with a DuckDB query where a table has to be reshaped first.
  Every column of every table has a row or is read by the query.
- **A new source starts by itself:** what kind of thing its rows are, its key and its language are gaps like any other.
- **Ids are record ids**, in the order sources joined. Adding a source ends no id. `member` replaces aliases.
- **Documents** are things; their files are bytes by SHA-256; what is read out of them is statements with page and box.
- **Rules** decide what is filled; a reconciler with no queue does it.
- **Execution** by table and by area in CocoIndex, whole files.
- This change takes over `mapping-as-built` and `errata-application`, and gives `s4-document-text`, `s5-links`,
  `s6-document-layout` and `s9-app-tables` their shape. They are closed or re-based when this one is approved.

**Out of scope:** any deploy or cutover; paid storage; the inference layer's own questions (D180); consumers.

## Milestones

In the order the review asked for: what could prove the design wrong comes first. Each stands on its own, is shown by
commands on pinned data, and can be the last one built. Nothing starts before approval.

| | Shows | Proved by | Time target | Implementer | Reviewer |
|---|---|---|---|---|---|
| 0 | **Paper and measures.** The 36 real mappings convert to rows and shape queries with nothing left over; LinkML's weight; the ordered join at 10 million; a local embedding model on the iMac; how a large build is published whole | the counts in design section 16; each claim marked verified or replaced; ADRs written | 2 days | Sonnet | Opus |
| 1 | **`derive`, with the model as the proposer.** Profiles of every stored column; the questions and their recorded answers, first from the session; groups; matches to the standards; the golden measures; the comparison with today's list. Publishes `profile`, `property`, `term`, `mapping`, `change`, `check`. No statement yet | the measures are printed and on the schema page; the answers scored against the curated mappings; a second run asks nothing and does nothing; with the network off the result is the same | 6 days, with 1b folded in | Opus | Opus, then Fable for the vocabulary it gives |
| 2 | **One loop, end to end, on four sources that differ:** `au_qld_minocc` (easy), `au_qld_minocc_db` (hard), `cz_cgs_dulni_dila` (Czech), and one stored source with no mapping that no proposer has seen, named before the run. Table facts, rows, trial, `change`, map, pairs, join, choose, check, undo | golden facts and pairs; the unseen source is mapped or says why not; a column changed on purpose is undone by the next run; a rebuild with the network off gives the same tables | 5 days | Sonnet | Opus |
| 3 | **Every mapped source, and parity** with the frozen edition; errata applied; workings, places and links kept | `unexplained differences: 0`, with the written list of wanted ones | 4 days | Sonnet | Opus |
| 4 | **The whole change path:** rename, merge, split, restructure, `choose`; pins; the weekly digest | a fixture for each operation, passing and failing its bound; a pinned property that a proposal cannot touch; the digest generated from `change` | 3 days | Sonnet | Opus |
| 5 | **Documents:** `blob`, `blob_origin`, `document`, `piece`, links, statements with page and box | one file in two reports is read once; a depth read from a page takes part in the choice | 4 days | Sonnet | Opus |
| 6 | **Rules** and the reconciler for the layer's own metered fills | a killed run is made good by the next; a limit is kept | 2 days | Sonnet | Opus |

**Success criteria** (each a command with a time limit, on the pinned store of the iMac):

- `python -m minetl.runner ask` profiles every stored table in under 30 minutes and hands the open questions to the provider of the settings; a second run prints `0 profiles made`, and `0 open` once all are answered.
- `python -m minetl.runner derive` turns the recorded answers into proposed changes with no network and prints each golden measure with its bound; a second run prints `0 changes proposed` in under 60 seconds.
- `python -m minetl.runner derive --leave-out 10%` prints the share of columns that land in the same group, and the share of the left-out sources' columns that find a property.
- `python -m minetl.runner unify --only au_qld_minocc,au_qld_minocc_db,cz_cgs_dulni_dila,<unseen>` ends in under 5 minutes and prints `0 columns without a row`; a second run prints `0 tables mapped, 0 areas chosen` in under 20 seconds.
- `pytest tests/minetl/rebuild/unify -q` passes in under 60 seconds with no network: the golden facts, the golden pairs, a fixture for each operation of a change.
- `python -m minetl.runner unify --compare-edition 13` prints `unexplained differences: 0`.
- Adding one source to a built layer prints `0 ids ended`.
- A killed run (`kill -9` in the choose step), then a run: the published commit is whole, and the second run finishes the work.

## Capabilities

### New Capabilities

- `unify`: the derived vocabulary, mapping, the change loop, matching, values, documents, rules, execution and checks of the layer.

### Modified Capabilities

- `errata`: an erratum may be about a column; errata are applied.
- `naming-and-contracts`: `origin` gains `curated`; `mapping_origin` is new; `missing` gains `unknown` and `not_applicable`.

## Impact

- **Files this change may touch when built:** `catalog/ontology/**`, `catalog/mappings/**`, `catalog/crosswalks/**`,
  `catalog/model/**` (deleted), `catalog/sources/**` (entries for the standards, as sources), `catalog/rules.yaml`, `src/minetl/unify/**` (new), `src/minetl/contracts/**`,
  `src/minetl/producers/**`, `src/minetl/runner/{run,compact,errata,publish_facets,cards}.py`,
  `src/minetl/sources/{harmonise,statements,features,crosswalk}.py` and `src/minetl/registry/**` (deleted at the
  cutover), `tests/minetl/rebuild/unify/**`, `docs/guide/**`, `docs/minetl/rebuild/{GLOSSARY,NAMING,OPERATING}.md`,
  `docs/minetl/rebuild/adr/**`, `docs/COSTS.md`. **Now, as a proposal:** this folder, `docs/guide/{unify,README,roadmap,policies}.md`,
  `site/scripts/pages.mjs`, `.agents/skills/minetl-docs/SKILL.md`.
- **Owner decisions touched:** "the current ontology is the facet schema" (overtaken by the owner's words of
  2026-12-28: it becomes an input); the scope of 2026-12-24 and D180 (this is the gate); D73 (kept: adding a source
  ends no id); D118 (superseded by D174, to be marked); D163, D174, D176, D177 (kept); the rules of 2026-12-22 (one
  part dropped: question 3); the inference design's C4 and C6 (used).
- **PLAN.md section 17:** the rows on the mapping layer, the Parquet target and entity resolution are answered by
  design sections 4, 10 and 6; they are edited when this change is approved.
- **Questions for the owner:** three, in design section 18. Money is one of them: nothing is spent before the answer.
