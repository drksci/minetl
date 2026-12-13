# Cards: one description for every published thing

**Status:** design only. Mockups (site, map and book cards):
[cartergraph/mockups/books-and-cards.html](cartergraph/mockups/books-and-cards.html).
Vocabulary checks and what was tested: [research/publishing-cards.md](research/publishing-cards.md).

Every published entity has a card, in the spirit of model cards and datasheets for
datasets: sites (AMA gold records), maps (Cartergraph editions), books, scoring models
and source datasets. Cards are generated from manifests and the licence bibliography.
Nobody writes one by hand.

## 1. Shape

One JSON document per entity version, validated by one JSON Schema (draft 2020-12),
with exactly one per-type section selected by `type`.

```json
{
  "@context": "context.jsonld",
  "id": "ama:map:CG-AU-001:1",
  "url": "https://.../dossier-cartergraph/#/map/CG-AU-001",
  "type": "map",
  "name": "Palmer River",
  "summary": "...",
  "version": "1",
  "status": "draft",
  "published": null,
  "licence": "CC-BY-4.0",
  "intended_use": ["..."],
  "out_of_scope": ["navigation", "safety decisions", "deciding access", "valuation"],
  "inputs": [{"card": "ama:dataset:au_qld_minocc", "version": "4dddeffd37a9", "retrieved": "2026-12-13", "licence": "CC-BY-4.0"}],
  "method": {"pipeline_commit": "...", "models": ["ama:model:alluvial_gold_v0"]},
  "confidence": {"grade": "...", "validation": "not run", "limitations": ["..."]},
  "notices": ["not advice", "access", "hazards"],
  "authorship": [{"role": "generated", "by": "pipeline"}, {"role": "reviewed", "by": null}],
  "review": {"status": "pending"},
  "files": [{"path": "...", "media_type": "...", "bytes": 0, "sha256": "..."}],
  "citation": "...",
  "changelog": [{"version": "1", "date": "...", "kind": "first", "summary": "...", "inputs_changed": [], "stats": {}}],
  "map": {"recipe": "catalog/sheets/cg-au-001.yaml", "aoi": [143.7, -16.6, 144.4, -15.9], "template": "sheet-a3-landscape", "layers": ["..."], "coverage_gaps": ["..."]}
}
```

`status` is one of `draft, workprint, published, superseded, withdrawn`. `authorship`
records what a person did and what a model did, including the model tier that produced
or reviewed a part. Dates are those of inputs, never of the build.

Per-type sections:

| Type | Section holds |
|---|---|
| `site` | identifiers in each source and the resolution decision (members, rule, score, survivorship); status with its raw values; commodities; coordinates and accuracy; terrain, hydrology and imagery availability; 3D model level reached and the documented, measured, inferred breakdown; document references; hazards |
| `map` | recipe (area, layers, model version, template); validation metrics; coverage gaps; edition lineage |
| `book` | constituent map editions and site counts; text sources; drafted sections with their review status; formats with checksums; edition lineage |
| `model` | components and weights; parameters with status and citations; validation design and results; failure modes; intended and out-of-scope use |
| `dataset` | publisher; licence and how it was confirmed; coverage; cadence; schema-drift history; quality notes and floors |

**Changelog.** An entry is added only when the card's content hash changes. `kind` is
one of `first, data, method, fix, editorial`; `inputs_changed` names the inputs or
model that changed; `stats` holds the diff (sites added and removed, rank shifts).
Sites use a simple version counter; maps and books use editions.

## 2. Linked data

The same card is also valid JSON-LD through a small context we host with the app:
common fields map to schema.org (`name`, `description`, `version`, `datePublished`,
`license`, `creator`, `citation`, `spatialCoverage`, `encoding` with `sha256`), lineage
to PROV-O (`wasDerivedFrom`, `wasGeneratedBy`, `used`) and the previous version to
DCAT. Types: map as `schema:Map`, book as `schema:Book`, dataset as `schema:Dataset`,
model as `schema:SoftwareSourceCode`, site as `schema:Place`. Two looseness points are
accepted: `creativeWorkStatus` is still a pending schema.org term, and a Place is not a
creative work, so version and licence on a site card are our own terms. Citation is
also emitted as CFF and BibTeX.

## 3. Where cards live

- `ama://cards/<type>/<id>/<version>.json`, plus `latest.json`; site cards are stored
  as Parquet rows per region (one JSON file per site would be over a hundred thousand
  files) and rendered to JSON on request in the browser.
- Embedded in every download: attached to each PDF with its id in the PDF metadata;
  in the EPUB package; `card.json` and a README in export bundles; in Parquet key-value
  metadata and GeoTIFF tags. All five embeddings were exercised in the evaluation.

## 4. Interface

One card component in both dossier apps, from drksci components: a compact header
with badges (id, version, status, confidence or validation, licence) that opens to the
full detail and the changelog; a version switcher; and "compare editions", which shows
the changelog entries and diff stats between two versions.

## 5. Pipeline and checks

Cards and changelogs are built by CocoIndex components from manifests on every run.
CI fails if any published entity has no valid card, if a card fails the schema, or if
any input lacks a source id and licence.

## 6. Tasks

In DELEGATION.md as C1 to C3: schema design is reviewed by the lead or Opus;
generation and interface are Sonnet.
