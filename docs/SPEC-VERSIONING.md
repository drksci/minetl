# Versioning of analysis: stamps, runs, re-analysis

**Status:** design only. Today the pipeline has one hand-bumped `PIPELINE_VERSION`
and a manifest per source; this replaces that with a version identity per component.

Every analysis output says which version of which component produced it, from which
inputs, so it can be reproduced, re-run and compared. This covers harmonisation,
resolution, interest and prospectivity scores, terrain, hydrology and imagery products,
3D inference levels, document extractions, embeddings, cards, maps and books.

## 1. Identity

**Component registry**, `catalog/components.yaml`, one entry per analysis component:

```yaml
interest:
  version: 0.1.0              # semantic version, bumped by a person
  code: [src/ama/interest/]   # paths whose content defines the behaviour
  config: [catalog/models/interest_v0.yaml, catalog/ontology/]
  models: []                  # ML or language model ids and weights versions, prompts by file
  inputs: [gold.sites, silver]  # upstream components or layers
```

From it, computed, never typed:

| Value | Definition |
|---|---|
| `code_hash`, `config_hash` | sha256 over the listed files, in sorted order |
| `env_hash` | sha256 of `uv.lock` |
| `analysis_id` | `<component>@<version>+<first 8 of sha256(code_hash, config_hash, model ids)>` e.g. `interest@0.1.0+3fa9c2d1` |
| `inputs_id` | sha256 over the `analysis_id` and content hashes of everything the component read |

`catalog/components.lock.json` records the hashes for each component at its current
version. **CI fails if a component's code or config hash differs from the lock while
its version is unchanged**: behaviour cannot change without a version bump. Bumping the
version rewrites the lock entry. This replaces the hand-maintained `PIPELINE_VERSION`
rule; the CocoIndex memo `version=` is the component's version plus its config hash, so
a bump recomputes exactly that component's outputs and an unchanged version is a no-op.

## 2. Stamps

Every output row carries `analysis_id` and `inputs_id` (dictionary-encoded, so nearly
free in Parquet). Every file carries them in its metadata: Parquet key-value metadata,
GeoTIFF and tile-pack tags, PDF and EPUB metadata, and the `method` block of its card
(SPEC-CARDS). CI fails if a published row, layer or file lacks a stamp.

**Run identity stays out of the data.** A run id and timestamps in every row would
make every rebuild differ byte for byte and defeat the no-diff property the pipeline
depends on. So rows carry only the deterministic `analysis_id` and `inputs_id`, and each
run writes a separate **run record**:

```json
{"run_id": "2026-12-13T09-14-55Z-49091537718", "started": "...", "ended": "...",
 "trigger": "schedule", "commit": "a716b65",
 "components": [{"analysis_id": "interest@0.1.0+3fa9c2d1", "inputs_id": "...",
                 "outcome": "unchanged | produced | failed", "counts": {"rows": 0, "changed": 0}}],
 "failures": []}
```

Run records live under `ama://runs/<yyyy>/<run_id>.json`. "Produced in run X" is
answered by the first run record that lists an `analysis_id` with a given `inputs_id`
as `produced`. The interface shows "interest v0.1.0, first produced 2026-12-13" from
that.

## 3. Keeping old versions and re-analysis

- Analysis layers are partitioned by component and version:
  `ama://analysis/<component>/<major.minor>/...`. A patch version overwrites within its
  minor (it must not change results beyond bug fixes); a minor or major version writes
  beside the old one.
- Kept in the working tree: the current version and the one before it. Older versions
  stay addressable through editions (a Hugging Face revision or a git tag), not in the
  tree. A version is deprecated when nothing published pins it.
- **Pinning.** A map or book manifest lists the `analysis_id` of every input, so an
  edition always names exactly what it was built from and can be rebuilt.
- **Re-analysis.** `python -m ama.run <component> [--version X] [--where "admin1='AU-SA'" | --tier 1 | --sites file]`
  runs a component over all sites or a subset, writing under its version partition.
- **Compare.** `python -m ama.compare <component> <version A> <version B>` reports which
  sites changed tier or score, by how much, and which components of the score moved,
  as a table and a short Markdown report. The diff feeds the card changelogs
  (`kind: method`) and edition notes.

## 4. Interface

Cards and pages show the version of each analysis ("interest v0.1.0, first produced
2026-12-13"), linked to the component's model card and changelog, with "compare with
previous version" where two versions exist.

## 5. Checks

1. Every published row, layer and file has `analysis_id` and `inputs_id`.
2. Code or config changed without a version bump: fail.
3. Rebuilding with unchanged versions and inputs changes no data bytes.
4. Every edition's manifest pins `analysis_id`s that exist.

## 6. Tasks

In DELEGATION.md as V1 and V2 (Sonnet, design reviewed by the lead or Opus).
