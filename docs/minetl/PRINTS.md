# Prints: plan sheets as wall posters

**Status:** contract, 2026-12-22. The data a consumer reads (the `posters` dossier section and the
`dossier_prints` table) is fixed here so the consumer can be built before the first edition carries it.
The styling recipe (which renderer and parameters make each variant) is a catalogue file and may change
without changing this contract; a change of recipe is a new `style_version`, never a new shape.

## What it is

Every poster-worthy plan sheet of a dossier site (a level plan, long section, cross section, mine plan,
composite or surface plan found among its figures) is vectorised once from its highest-resolution
original scan, cleaned of the scan's own furniture, and rendered as nine variants: three colour
variants (`original`, `cyanotype`, `sepia-survey`) and six styles. Each variant is an SVG, a print PNG
and a web preview. Each carries the mine name, plan type and date in a drafting title block, the source
credit line, and the drksci mark.

## Where it is made (PLATFORM.md section 3.4: one facet and one stage)

| Step | What | Per | Writes | Spends |
|---|---|---|---|---|
| stage `prints`: facet `dossier/plan_prints` (`infer`, custom executor) | picks the sheets, then styles each picked one | site, then picked sheet | `dossier_print_specs`, key `[site_id, sheet_id]` | one `models.select` call a site with plan pages; one `models.style` call a picked sheet |
| stage `prints_render` (stage kind `prints` of `dossier.build`) | traces each sheet, renders the nine variants | picked sheet and variant | `dossier_prints`; public blobs | CPU only |

**Why the render step is a stage and not a facet.** A `library` facet reads the object store and cannot write to it.
Blobs are written only by a request handler, through `ctx.artifacts.put`, which also applies the publication gate.

**Candidates** are every page the survey marks as a plan, in the files the dossier fetched. The figures index is not
used: it covers only some sites. A page whose stored original is missing is skipped and counted in the run's log.

**Select.** The pages are tiled as numbered thumbnails (480 px long side) on contact sheets of at most 12, and one
question a site answers with at most six, best first (`rank`; `poster_score` is 1.0 for the first, stepping down 0.05;
`poster_reason`). **Style.** One question a picked sheet, with the scan (1568 px long side), the sheet's facts, each
style variant's card and each colour variant's scheme. The answer is stored whole as `spec`. The models are
`models.select` and `models.style` of `catalog/minetl/prints/recipe.yaml`; the port takes a model per request.

**Rendering.** The scan is traced to five layers (`grid`, `fine`, `heavy`, `dash`, `text`) and each variant is the
plan itself drawn in the style of its card (`catalog/minetl/prints/styles/`): colours, line weight, type, where the plan
sits and one piece of flat geometry. The renderer clamps everything in the style answer and falls back to the card's
own scheme. A colour variant has `heat` 1. Measured on one 6142 x 4785 scan on the iMac: tracing 75 to 90 s with 1.8 GB
peak memory, nine SVGs 23 to 46 s, one A2 300 dpi PNG 4 to 14 s and 0.7 to 0.9 MB.

**Memoisation.** Each model answer is keyed by what was asked: the subject, the question's hash (which includes
`style_version`), the prompt version, the picture hashes and the model. A vector is keyed by (source sha256, page,
vectoriser version); a rendered variant by (vector sha256, spec and sheet facts, `style_version`, renderer version,
variant). A rerun with nothing changed asks, traces and renders nothing.

`dossier/site_dossier` reads `dossier_prints` and writes the `posters` section.

## Storage

Blobs go to `drksci/minetl-documents` at `publish/layout.py::blob_path(sha256, ext)`
(`blobs/<2 hex>/<sha256>.<ext>`) and are served at `/dossier/minetl/data/v1/blobs/<sha256>.<ext>`:
`svg` (`image/svg+xml`), `png` (the print, `image/png`, 300 dpi at
`print_size`, the largest ISO size offered: A2 is 7016 x 4962 px landscape, from the 1414:1000 canvas; pixel sizes in `print_w`, `print_h`),
`webp` (the preview, `image/webp`, 1200 px wide, sizes in `preview_w`, `preview_h`). The cleaned layered vector of a sheet is a blob
too (`vector_sha256`, `svg`).

## Table `dossier_prints` (one row a sheet and variant)

Key `[site_id, sheet_id, variant]`. Published through the normal path like the other dossier tables.

| Column | Type | Meaning |
|---|---|---|
| `site_id` | string | the dossier site |
| `sheet_id` | string | the figure URN of the sheet (`urn:minetl:original:sha256/<sha>`), the same as the `figures` section's `figure_urn` |
| `file_urn` | string | the source file the original scan came from |
| `source_sha256` | string | the original scan the vector was made from (highest resolution held) |
| `vector_sha256` | string | the cleaned layered SVG (layers `grid`, `fine`, `heavy`, `dash`, `text`) |
| `variant` | string | variant key: `original`, `cyanotype`, `sepia-survey`, or a style id of the recipe |
| `label` | string | display name of the variant |
| `heat` | int | how far the style departs from the drawing as the recipe counts it (colour variants: 1) |
| `palette` | string | the colours used, as JSON text `{paper, line, line2, accent, text}` (`#RRGGBB`), so a result can be reproduced |
| `variant_kind` | string | `colour` or `style` |
| `order` | int | display order within the sheet (0 first) |
| `poster_score` | float | 0..1 by the selection's order: 1.0 first, stepping down 0.05 |
| `prescore` | float | the same value as `poster_score` |
| `poster_reason` | string | why the sheet was picked |
| `svg_sha256` | string | the variant as SVG |
| `print_sha256`, `print_w`, `print_h` | string, int, int | the print PNG and its pixel size |
| `preview_sha256`, `preview_w`, `preview_h` | string, int, int | the web preview (WebP) and its pixel size |
| `print_size` | string | the largest ISO size offered, e.g. `A2` |
| `print_dpi` | int | the resolution of the print PNG at that size: 300 |
| `orientation` | string | `landscape` or `portrait` |
| `title` | string | the mine name as set in the title block |
| `plan` | string | the plan type and name (e.g. "Longitudinal projection to section 00N, looking north") |
| `date` | string | the plan's date as drawn, or null |
| `credit` | string | the source credit line: `Source: <report>, Geological Survey of Queensland` (+ licence) |
| `licence` | string | the source's licence id (e.g. `CC-BY-4.0`) |
| `style_version` | string | the recipe version that made it |
| `renderer_version` | string | the renderer version |
| `tuning_basis` | string | `model:<model id>` of the style answer where the renderer used it, else `rule:defaults` |

## Dossier section `posters`

Written by `dossier/site_dossier` when a site has prints; placed before `figures`. Consumers render it by
type and skip types they do not know (site_dossier.schema.json). Shape (`catalog/minetl/schemas/plan_prints.schema.json`,
`$defs/posters_section`):

```json
{"type": "posters", "title": "Posters", "basis": "rule:plan_prints", "rules": ["rule:plan_prints"],
 "items": [
  {"sheet_id": "urn:minetl:original:sha256/…", "title": "Great Southern Tin Mine",
   "plan": "Longitudinal projection to section 00N, looking north", "date": "August 1966",
   "credit": "Source: CR 19584, Great Southern Tin Mine Report, Geological Survey of Queensland · CC BY 4.0",
   "licence": "CC-BY-4.0", "poster_score": 0.86, "poster_reason": "…", "style_version": "1",
   "print_size": "A2", "print_dpi": 300, "orientation": "landscape",
   "variants": [
     {"key": "original", "label": "Original", "kind": "colour", "order": 0, "heat": null,
      "palette": {"paper": "#F4EFE2", "line": "#1E1B16", "line2": "#5A5348", "accent": "#8C2F1B", "text": "#1E1B16"},
      "preview": {"sha256": "…", "path": "blobs/ab/….webp", "media_type": "image/webp", "w": 1200, "h": 849},
      "print":   {"sha256": "…", "path": "blobs/cd/….png",  "media_type": "image/png",  "w": 7016, "h": 4961},
      "svg":     {"sha256": "…", "path": "blobs/ef/….svg",  "media_type": "image/svg+xml"}}
   ]}
 ]}
```

Items are ordered by `poster_score`, highest first; variants by `order`. A variant's `palette` is the row's JSON text
as an object. The six style keys are `swiss-international`, `bauhaus-weimar`, `constructivism-russian`,
`art-deco-jazz-age`, `london-underground-beck-1933` and `memphis-sottsass-1981`. A blob's URL is
`/dossier/minetl/data/v1/blobs/<sha256>.<ext of path>`. The fixture
`tests/fixtures/minetl/prints/posters_section.json` is a realistic example (two sheets, nine variants each)
and is validated against the schema by `tests/minetl/test_prints_contract.py`.
