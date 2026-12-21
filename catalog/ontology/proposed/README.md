# Proposed vocabularies (not loaded)

Proposals from the pipeline design (docs/SPEC-PIPELINE.md section 12), first drafts. Nothing reads this folder: `config.ontology()` loads `catalog/ontology/*.yaml` only, so these
files change no build and no test. By the owner's direction of
2026-12-21 (D112) a file goes live when it passes the automated acceptance checks of SPEC-PIPELINE section
12.4 (task ES3), and is reviewed afterwards; terms are then never renamed or reused (the rule of the
existing vocabularies).

| File | Classifies | Status |
|---|---|---|
| `artifact_kind.yaml` | what an item in any repository is | new |
| `artifact_subject.yaml` | what kind of thing an item is about | new |
| `figure_type.yaml` | a map, plan or section (the `map_type` list of SPEC-MAPS-DATASET section 2) | new, terms taken from that spec |
| `quality_tier.yaml` | legibility and usability tier A to D (SPEC-MAPS-DATASET section 2) | new, terms taken from that spec |
| `licence_class.yaml` | what may be done with an item, as the gate reads it | new |
| `link_method.yaml` | how an item was tied to a site | new |
| `link_relation.yaml` | what the tie means | new |
| `text_origin.yaml` | where a page's text came from | new |
| `document_type.additions.yaml` | terms to add to the existing `document_type` (version 1 to 2) | addition to an existing vocabulary |
| `global-sources.yaml` | terms, vocabularies and attributes the US and Czech sources need (D165; `legal_category` is already live) | additions; moved live by S3 and S4 |

Already covered by existing vocabularies, so nothing is proposed: commodity (`commodity`,
`commodity_group`), period (`mining_era`, `period_type`), place (`place_kind`, with `admin1` from the
catalogue), working and feature types (`working_type`, `working_category`, `working_realm`), tenure
(`tenure_type`), parties (`party_kind`, `party_role`), text passages (`text_kind`).
