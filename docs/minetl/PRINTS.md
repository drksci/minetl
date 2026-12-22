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

## Where it is made (PLATFORM.md section 3.4: three facets, no new port)

| Facet | Kind | Per | Writes | Spends |
|---|---|---|---|---|
| `dossier/print_candidates` | `rule` | figure | `dossier_print_candidates`: pre-score and eligibility | nothing |
| `dossier/print_tuning` | `infer` (`work_item`, adapter `session` now, `batch` later: D145, D161) | eligible sheet | `dossier_print_tuning` (dossier-section shape): one answer covering every variant of the recipe | one cheap model call a sheet |
| `dossier/plan_prints` | `library` (`plan_prints`) | eligible sheet | `dossier_prints`: one row a sheet and variant; blobs | nothing |

`dossier/site_dossier` reads `dossier_prints` and writes the `posters` section.

**Poster-worthiness.** `plan_digitise` (prompt version bump, no extra call) adds `poster` to each plan:
`{score: 0..1, pretty: 0..1, detailed: 0..1, reasons: [string]}`. Before any model sees a sheet,
`print_candidates` scores it by rule from the figure's own measures (`dossier_figures`: ink and midtone
density, OCR characters, plan features such as level labels, title block and scale; the source's pixel
size) and marks `eligible` only when the pre-score passes `min_prescore` and, where the digitise tag
exists, `poster.score >= min_poster`. A sheet the rule rejects is never sent to a model.

**Memoisation (COCOINDEX-REVIEW.md).** Each unit is keyed by what it reads:
vectorising by (source sha256, vectoriser version); tuning by (sheet sha256, prompt version, recipe
`style_version`); rendering by (vector sha256, tuning answer hash, recipe `style_version`, renderer
version). The same key is the same blob: nothing is vectorised, paid for or rendered twice.

## Storage

Blobs go to `drksci/minetl-documents` at `publish/layout.py::blob_path(sha256, ext)`
(`blobs/<2 hex>/<sha256>.<ext>`) and are served at `/dossier/minetl/data/v1/blobs/<sha256>.<ext>`:
`svg` (`image/svg+xml`), `png` (the print, `image/png`, 300 dpi at
`print_size`, the largest ISO size offered: A2 is 7016 x 4961 px landscape; pixel sizes in `print_w`, `print_h`),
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
| `vector_sha256` | string | the cleaned layered SVG (layers `grid`, `fine`, `heavy`, `lettering`) |
| `variant` | string | variant key: `original`, `cyanotype`, `sepia-survey`, or a style id of the recipe |
| `label` | string | display name of the variant |
| `heat` | int | how far the style departs from the drawing as the recipe counts it; null where it does not apply |
| `palette` | string | the colours used, as JSON text `{paper, line, line2, accent, text}` (`#RRGGBB`), so a result can be reproduced |
| `variant_kind` | string | `colour` or `style` |
| `order` | int | display order within the sheet (0 first) |
| `poster_score` | float | 0..1, the digitise tag's score where present, else the pre-score |
| `prescore` | float | 0..1, the rule's score |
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
| `tuning_basis` | string | `model:<model id>` of the tuning answer, or `rule:defaults` |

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
   "licence": "CC-BY-4.0", "poster_score": 0.86, "style_version": "1",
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
